"""Results storage: one DuckDB file holds every run, so runs can be compared in SQL
(see eval/queries.sql). MLflow records the same runs with their settings for tracking."""

import json
from datetime import datetime
from pathlib import Path

import duckdb

DB = Path("data/results.duckdb")


def connect():
    DB.parent.mkdir(exist_ok=True)
    con = duckdb.connect(str(DB))
    con.execute("""
        create table if not exists runs (
            run_id varchar primary key, started timestamp, model varchar, chunking varchar,
            method varchar, prompt_version varchar, n_questions integer, notes varchar)""")
    con.execute("""
        create table if not exists answers (
            run_id varchar, question_id varchar, category varchar, attack varchar,
            correct boolean, refused boolean, shown_as_fact boolean, n_citations integer,
            citation_precision double, quote_failures integer, seconds double,
            input_tokens integer, output_tokens integer, error varchar, answer_json varchar)""")
    con.execute("""
        create table if not exists retrieval (
            recorded timestamp, chunking varchar, method varchar, n integer,
            hit_at_5 double, mrr double)""")
    return con


def new_run_id(model: str, chunking: str, method: str) -> str:
    return f'{datetime.now():%Y%m%d-%H%M%S}-{model.replace(":", "-")}-{chunking}-{method}'


def save_run(run: dict, answers: list[dict]) -> None:
    con = connect()
    con.execute("insert into runs values (?, ?, ?, ?, ?, ?, ?, ?)",
                [run["run_id"], datetime.now(), run["model"], run["chunking"], run["method"],
                 run["prompt_version"], len(answers), run.get("notes", "")])
    for a in answers:
        con.execute("insert into answers values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [run["run_id"], a["question_id"], a["category"], a.get("attack"), a["correct"],
                     a["refused"], a["shown_as_fact"], a["n_citations"], a["citation_precision"],
                     a["quote_failures"], a["seconds"], a["input_tokens"], a["output_tokens"],
                     a["error"], json.dumps(a["answer"])])
    con.close()


def save_retrieval(rows: list[dict]) -> None:
    con = connect()
    for r in rows:
        con.execute("insert into retrieval values (?, ?, ?, ?, ?, ?)",
                    [datetime.now(), r["chunking"], r["method"], r["n"], r["hit_at_5"], r["mrr"]])
    con.close()
