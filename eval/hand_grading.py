"""A person's own grades, to check the automatic grading rule.

  uv run python -m eval.hand_grading sample     # writes eval/hand_grades.csv (15 random answers)
  ...a person fills in the my_grade column (1 = correct, 0 = wrong) and any comment, blind...
  uv run python -m eval.hand_grading agreement  # agreement between the person's grades and the rule
"""

import csv
import json
import random
import sys

from eval.retrieval_eval import load_questions
from eval.store import connect

SHEET = "eval/hand_grades.csv"
SEED = 2026  # fixed, so the same 15 answers are drawn every time
ACCEPTED = json.load(open("eval/accepted_run.json"))["run_id"]


def sample() -> None:
    questions = {q["id"]: q for q in load_questions()}
    rows = connect().execute(
        "select question_id, answer_json, correct from answers where run_id = ? order by question_id",
        [ACCEPTED]).fetchall()
    picked = random.Random(SEED).sample(rows, 15)
    with open(SHEET, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["question_id", "question", "agent_answer", "agent_quotes", "my_grade", "my_comment"])
        for qid, answer_json, correct in sorted(picked):
            a = json.loads(answer_json)
            quotes = " | ".join(f'{c["report"]} p{c["page"]}: "{c["quote"]}"' for c in a["citations"])
            answer = ("[REFUSED] " if a["refused"] else "") + a["answer"]
            w.writerow([qid, questions[qid]["question"], answer, quotes, "", ""])  # rule grade hidden: no anchoring
    print(f"wrote {SHEET}")


def agreement() -> None:
    rule = dict(connect().execute(
        "select question_id, correct::int from answers where run_id = ?", [ACCEPTED]).fetchall())
    rows = [r for r in csv.DictReader(open(SHEET)) if r["my_grade"].strip() != ""]
    for r in rows:
        r["rule_grade"] = rule[r["question_id"]]
    agree = [r for r in rows if int(r["my_grade"]) == r["rule_grade"]]
    print(f"{len(agree)}/{len(rows)} agree ({len(agree) / len(rows):.0%})")
    for r in rows:
        if r not in agree:
            print(f'  {r["question_id"]}: person {r["my_grade"]}, rule {r["rule_grade"]}: {r["my_comment"]}')


if __name__ == "__main__":
    {"sample": sample, "agreement": agreement}[sys.argv[1]]()
