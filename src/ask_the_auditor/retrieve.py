"""Find the passages most likely to answer a question.

Two retrieval settings:
  - "dense":  rank chunks by cosine similarity of embeddings (meaning).
  - "hybrid": also rank by BM25 keyword match, then merge the two rankings with
              reciprocal rank fusion (RRF). Keywords catch exact terms such as
              "triage category 1" or agency names that embeddings can blur.
"""

import json
import re
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from rank_bm25 import BM25Okapi

from ask_the_auditor.index import INDEX_DIR, embed

RRF_K = 60  # standard constant from the RRF paper; dampens the effect of top ranks


@dataclass
class Passage:
    slug: str
    page: int
    text: str
    score: float


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


@lru_cache(maxsize=4)
def load_index(chunking: str):
    folder = INDEX_DIR / chunking
    chunks = [json.loads(line) for line in (folder / "chunks.jsonl").open()]
    vectors = np.load(folder / "vectors.npy")
    bm25 = BM25Okapi([tokens(c["text"]) for c in chunks])
    return chunks, vectors, bm25


def rrf_merge(rankings: list[list[int]]) -> dict[int, float]:
    """Each list ranks chunk ids best-first; a chunk scores 1/(k + rank) in each list."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking, 1):
            scores[chunk_id] = scores.get(chunk_id, 0) + 1 / (RRF_K + rank)
    return scores


def search(question: str, k: int = 5, chunking: str = "window", method: str = "hybrid",
           slug: str | None = None, include_test_fixtures: bool = False) -> list[Passage]:
    """Best k pages for a question. Test fixtures (invented documents used by the evaluation)
    are left out unless include_test_fixtures is True."""
    chunks, vectors, bm25 = load_index(chunking)
    dense_scores = vectors @ embed([question], "query")[0]
    if method == "dense":
        scores = dict(enumerate(dense_scores.tolist()))
    else:
        depth = 100  # how far down each list RRF looks
        dense_rank = np.argsort(-dense_scores)[:depth].tolist()
        keyword_rank = np.argsort(-bm25.get_scores(tokens(question)))[:depth].tolist()
        scores = rrf_merge([dense_rank, keyword_rank])
    ranked = sorted(scores, key=scores.get, reverse=True)
    passages, seen = [], set()
    for i in ranked:
        c = chunks[i]
        if slug and c["slug"] != slug:
            continue
        if c.get("test_fixture") and not include_test_fixtures:
            continue
        # With window chunking one page can match several times; return it once.
        if (c["slug"], c["page"]) in seen:
            continue
        seen.add((c["slug"], c["page"]))
        passages.append(Passage(c["slug"], c["page"], c["text"], round(scores[i], 4)))
        if len(passages) == k:
            break
    return passages
