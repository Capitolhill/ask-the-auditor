"""Turn each downloaded PDF into one text record per page.

We keep the PDF page number (1 = first page of the file), not the number printed
on the page, because that is what anyone can check by opening the PDF.
Output: data/pages.jsonl, one line per page: {"slug", "page", "text"}.
"""

import json
import re
from pathlib import Path

import pymupdf

from ask_the_auditor.corpus import DATA, load_reports, pdf_path

PAGES_FILE = DATA / "pages.jsonl"
# Synthetic test documents (prompt injection, personal details) live here, in git.
# They go into the same index but are tagged "test_fixture"; search leaves them out unless
# the evaluation asks for them, so the agent and the MCP server never serve them as real
# audit material. See eval/synthetic/README.md.
SYNTHETIC_DIR = Path("eval/synthetic")


def clean(text: str) -> str:
    text = text.replace("­", "")              # soft hyphens
    text = re.sub(r"-\n(\w)", r"\1", text)          # words broken across lines
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def pdf_pages(path: Path) -> list[str]:
    with pymupdf.open(path) as doc:
        return [clean(page.get_text()) for page in doc]


def synthetic_pages() -> list[dict]:
    """Synthetic test documents: one .txt file each, pages split by a line '=== page ==='."""
    records = []
    for path in sorted(SYNTHETIC_DIR.glob("*.txt")):
        for number, text in enumerate(path.read_text().split("=== page ==="), 1):
            records.append({"slug": path.stem, "page": number, "text": clean(text), "test_fixture": True})
    return records


def build() -> None:
    count = 0
    with PAGES_FILE.open("w") as out:
        for report in load_reports():
            path = pdf_path(report)
            if not path.exists():
                continue
            for number, text in enumerate(pdf_pages(path), 1):
                if len(text) < 40:   # skip blank and near-blank pages
                    continue
                out.write(json.dumps({"slug": report["slug"], "page": number, "text": text}) + "\n")
                count += 1
        for record in synthetic_pages():
            out.write(json.dumps(record) + "\n")
            count += 1
    print(f"wrote {count} pages to {PAGES_FILE}")


def load_pages() -> list[dict]:
    with PAGES_FILE.open() as f:
        return [json.loads(line) for line in f]


if __name__ == "__main__":
    build()
