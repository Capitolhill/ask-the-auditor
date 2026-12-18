"""Build the search index: split pages into chunks, then embed each chunk.

Two chunking settings, chosen between with evidence (see eval/retrieval_eval.py):
  - "page":   one chunk per PDF page.
  - "window": each page cut into overlapping windows of about 200 words.
Either way every chunk keeps its report slug and page number, so any passage
the agent reads can be cited back to an exact page.

Embeddings come from a local model (nomic-embed-text through Ollama): free, and
the text never leaves this machine.
"""

import json
import sys
from pathlib import Path

import numpy as np

from ask_the_auditor.ollama_api import post
from ask_the_auditor.pages import load_pages

EMBED_MODEL = "nomic-embed-text"
INDEX_DIR = Path("data/index")
CHUNKINGS = ("page", "window")
WINDOW_WORDS, WINDOW_OVERLAP = 200, 50


def chunk_pages(pages: list[dict], chunking: str) -> list[dict]:
    if chunking == "page":
        return [dict(p) for p in pages]
    chunks = []
    step = WINDOW_WORDS - WINDOW_OVERLAP
    for p in pages:
        words = p["text"].split()
        for start in range(0, max(len(words) - WINDOW_OVERLAP, 1), step):
            chunks.append({**p, "text": " ".join(words[start:start + WINDOW_WORDS])})
    return chunks


def embed(texts: list[str], kind: str) -> np.ndarray:
    """Embed texts; kind is "document" or "query" (nomic-embed-text wants a prefix for each)."""
    prefixed = [f"search_{kind}: {t}" for t in texts]
    vectors = []
    for start in range(0, len(prefixed), 64):
        # nomic-embed-text has a ~2k-token context; truncate keeps long pages from failing.
        body = {"model": EMBED_MODEL, "input": prefixed[start:start + 64], "truncate": True}
        vectors += post("/api/embed", body)["embeddings"]
    matrix = np.array(vectors, dtype=np.float32)
    # Normalise so that a dot product is cosine similarity.
    return matrix / np.linalg.norm(matrix, axis=1, keepdims=True)


def build(chunking: str) -> None:
    chunks = chunk_pages(load_pages(), chunking)
    print(f"{chunking}: embedding {len(chunks)} chunks...")
    vectors = embed([c["text"] for c in chunks], "document")
    out = INDEX_DIR / chunking
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "vectors.npy", vectors)
    with (out / "chunks.jsonl").open("w") as f:
        for c in chunks:
            f.write(json.dumps(c) + "\n")
    print(f"{chunking}: saved to {out}")


if __name__ == "__main__":
    for setting in sys.argv[1:] or CHUNKINGS:
        build(setting)
