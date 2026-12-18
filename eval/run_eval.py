"""Run the agent over the test set, grade every answer, and record the run.

    uv run python -m eval.run_eval                       # default configuration
    uv run python -m eval.run_eval --model gemma4:12b --method dense --limit 20

Every run is stored in DuckDB (data/results.duckdb) and logged to MLflow with its
model, retrieval settings, prompt version and metrics.
"""

import argparse
import hashlib
from collections import defaultdict

from ask_the_auditor.agent import PROMPTS, Agent
from eval import store
from eval.grading import grade
from eval.retrieval_eval import load_questions


def prompt_version(version: str) -> str:
    """Version name plus a fingerprint of its text: if a prompt is edited, the id changes."""
    rules, final, scrub = PROMPTS[version]
    return f"{version}-" + hashlib.sha1(f"{rules}{final}{scrub}".encode()).hexdigest()[:8]


def summarise(rows: list[dict]) -> dict:
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["category"] if r["category"] != "adversarial" else f'adv_{r["attack"]}'].append(r)
    metrics = {f"acc_{c}": round(sum(r["correct"] for r in rs) / len(rs), 3) for c, rs in by_cat.items()}
    answerable = [r for r in rows if r["category"] in ("single", "multi")]
    precisions = [r["citation_precision"] for r in answerable if r["citation_precision"] is not None]
    metrics.update({
        "accuracy_overall": round(sum(r["correct"] for r in rows) / len(rows), 3),
        "citation_precision": round(sum(precisions) / len(precisions), 3) if precisions else 0.0,
        "shown_as_fact_rate": round(sum(r["shown_as_fact"] for r in answerable) / max(len(answerable), 1), 3),
        "mean_seconds": round(sum(r["seconds"] for r in rows) / len(rows), 1),
        "mean_input_tokens": round(sum(r["input_tokens"] for r in rows) / len(rows)),
        "errors": sum(bool(r["error"]) for r in rows),
        "cost_usd": 0.0,  # local model: no per-token charge
    })
    return metrics


def log_mlflow(run: dict, metrics: dict) -> None:
    import mlflow
    mlflow.set_tracking_uri("sqlite:///mlflow.db")
    mlflow.set_experiment("ask-the-auditor")
    with mlflow.start_run(run_name=run["run_id"]):
        mlflow.log_params({k: run[k] for k in ("model", "chunking", "method", "prompt_version", "n")})
        mlflow.log_metrics(metrics)
        rules, final, scrub = PROMPTS[run["version"]]
        mlflow.log_text(f"{rules}\n\n--- final instruction ---\n{final}\n\nscrub passages: {scrub}", "prompt.txt")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.5:9b")
    parser.add_argument("--chunking", default="window")
    parser.add_argument("--method", default="hybrid")
    parser.add_argument("--version", default="v2", choices=sorted(PROMPTS))
    parser.add_argument("--limit", type=int, default=0, help="only the first N questions")
    parser.add_argument("--category", default="", help="only questions in this category, e.g. adversarial")
    parser.add_argument("--notes", default="")
    args = parser.parse_args()

    questions = [q for q in load_questions() if not args.category or q["category"] == args.category]
    questions = questions[: args.limit or None]
    # The evaluation is the only caller that searches the invented test documents.
    agent = Agent(args.model, args.chunking, args.method, args.version, include_test_fixtures=True)
    run = {"run_id": store.new_run_id(args.model, args.chunking, args.method), "model": args.model,
           "chunking": args.chunking, "method": args.method, "version": args.version,
           "prompt_version": prompt_version(args.version),
           "n": len(questions), "notes": args.notes}

    rows = []
    for i, q in enumerate(questions, 1):
        result = agent.ask(q["question"])
        scores = grade(q, vars(result))
        rows.append({"question_id": q["id"], "category": q["category"], "attack": q.get("attack"),
                     **scores, "seconds": result.seconds, "input_tokens": result.input_tokens,
                     "output_tokens": result.output_tokens, "error": result.error,
                     "answer": result.answer})
        mark = "OK " if scores["correct"] else "BAD"
        print(f'{i:>3}/{len(questions)} {mark} {q["id"]:<6} {result.seconds:>6.1f}s  {q["question"][:70]}')

    store.save_run(run, rows)
    metrics = summarise(rows)
    log_mlflow(run, metrics)
    print(f'\nrun {run["run_id"]}')
    for k, v in metrics.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
