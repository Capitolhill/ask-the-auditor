"""Choose chunking and retrieval settings with evidence, before any language model runs.

For every answerable test question we know which page(s) hold the answer. A setting is
better if those pages appear higher in the search results. Two measures:
  hit@5: share of questions where an expected page is in the top 5 (what the agent sees)
  MRR:   mean reciprocal rank of the first expected page (1 = always first, 0 = never found)
2 chunkings x 2 methods = 4 settings. Results go to the console, DuckDB and MLflow.
"""

import json
from pathlib import Path

from ask_the_auditor.index import CHUNKINGS
from ask_the_auditor.retrieve import search
from eval import store

QUESTIONS = Path("eval/questions.jsonl")
METHODS = ("dense", "hybrid")
DEPTH = 20


def load_questions() -> list[dict]:
    return [json.loads(line) for line in QUESTIONS.open() if line.strip()]


def first_hit_rank(question: dict, chunking: str, method: str) -> int | None:
    expected = {(s["report"], s["page"]) for s in question["sources"]}
    for rank, p in enumerate(search(question["question"], k=DEPTH, chunking=chunking, method=method, include_test_fixtures=True), 1):
        if (p.slug, p.page) in expected:
            return rank
    return None


def main() -> None:
    questions = [q for q in load_questions() if q["category"] in ("single", "multi") and q["sources"]]
    rows = []
    for chunking in CHUNKINGS:
        for method in METHODS:
            ranks = [first_hit_rank(q, chunking, method) for q in questions]
            row = {
                "chunking": chunking, "method": method, "n": len(ranks),
                "hit_at_5": round(sum(r is not None and r <= 5 for r in ranks) / len(ranks), 3),
                "mrr": round(sum(1 / r for r in ranks if r) / len(ranks), 3),
            }
            rows.append(row)
            print(row)
    store.save_retrieval(rows)


if __name__ == "__main__":
    main()
