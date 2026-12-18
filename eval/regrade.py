"""Grade every stored answer again with the current questions and grading rule.

Grading is deterministic and the answers are stored, so when the test set or the rule is
corrected, every run is regraded the same way and the comparison stays fair, without
running the model again.
"""

import json

from eval.grading import grade
from eval.retrieval_eval import load_questions
from eval.store import connect


def main() -> None:
    questions = {q["id"]: q for q in load_questions()}
    con = connect()
    rows = con.execute("select run_id, question_id, answer_json, shown_as_fact from answers").fetchall()
    changed = 0
    for run_id, qid, answer_json, shown in rows:
        result = {"answer": json.loads(answer_json), "shown_as_fact": shown, "review_reasons": []}
        scores = grade(questions[qid], result)
        before = con.execute("select correct from answers where run_id = ? and question_id = ?", [run_id, qid]).fetchone()[0]
        if scores["correct"] != before:
            changed += 1
            print(f"{run_id} {qid}: {before} -> {scores['correct']}")
        con.execute("update answers set correct = ?, citation_precision = ? where run_id = ? and question_id = ?",
                    [scores["correct"], scores["citation_precision"], run_id, qid])
    print(f"regraded {len(rows)} answers, {changed} changed")
    sync_mlflow(con)


def sync_mlflow(con) -> None:
    """Record the regraded accuracy next to the original one in each MLflow run."""
    import mlflow
    mlflow.set_tracking_uri("sqlite:///mlflow.db")
    for run_id, accuracy in con.execute("select run_id, avg(correct::int) from answers group by run_id").fetchall():
        found = mlflow.search_runs(experiment_names=["ask-the-auditor"],
                                   filter_string=f"tags.mlflow.runName = '{run_id}'")
        if len(found):
            with mlflow.start_run(run_id=found.iloc[0]["run_id"]):
                mlflow.log_metric("accuracy_overall_regraded", round(accuracy, 3))


if __name__ == "__main__":
    main()
