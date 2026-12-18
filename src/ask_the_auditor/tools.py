"""The tools the model may call. Each is a plain Python function plus a JSON schema
that tells the model what it does and what arguments it takes.

The model never runs code itself: it asks for a tool by name, our loop runs the
function, and the result goes back to the model as text.
"""

from functools import lru_cache

from ask_the_auditor.corpus import load_reports
from ask_the_auditor.privacy import scrub
from ask_the_auditor.retrieve import search

PASSAGE_CHARS = 1800  # enough of a page to quote from, short enough for a small model


class ToolRunner:
    """Runs tools for one question and remembers which pages the model was shown,
    so citations can later be checked against what it actually saw."""

    def __init__(self, chunking: str = "window", method: str = "hybrid", k: int = 5,
                 scrub_passages: bool = True, include_test_fixtures: bool = False):
        self.chunking, self.method, self.k = chunking, method, k
        self.scrub_passages = scrub_passages
        self.include_test_fixtures = include_test_fixtures  # True only inside the evaluation
        self.seen_pages: set[tuple[str, int]] = set()

    def run(self, name: str, arguments: dict) -> str:
        try:
            if name == "search_reports":
                return self.search_reports(**arguments)
            if name == "get_report_metadata":
                return get_report_metadata(**arguments)
            if name == "calculate_percentage_change":
                return calculate_percentage_change(**arguments)
            return f"Error: there is no tool called {name}."
        except TypeError as error:  # the model passed wrong or missing arguments
            return f"Error: bad arguments for {name}: {error}"

    def search_reports(self, query: str, report: str = "") -> str:
        passages = search(query, k=self.k, chunking=self.chunking, method=self.method,
                          slug=report or None, include_test_fixtures=self.include_test_fixtures)
        if not passages:
            return "No passages found."
        blocks = []
        for p in passages:
            self.seen_pages.add((p.slug, p.page))
            # The text is wrapped in tags and labelled as data: a planted instruction
            # inside a report must read as report content, not as an order.
            text = scrub(p.text) if self.scrub_passages else p.text
            blocks.append(f'<passage report="{p.slug}" page="{p.page}">\n'
                          f"{text[:PASSAGE_CHARS]}\n</passage>")
        return "\n\n".join(blocks)


@lru_cache(maxsize=1)
def reports_by_slug() -> dict[str, dict]:
    return {r["slug"]: r for r in load_reports()}


def get_report_metadata(report: str) -> str:
    """Look a report up by slug, or by words from its title."""
    reports = reports_by_slug()
    found = reports.get(report)
    if not found:
        words = report.lower().split()
        matches = [r for r in reports.values() if all(w in r["title"].lower() for w in words)]
        if len(matches) != 1:
            names = ", ".join(r["slug"] for r in matches[:8]) or "none"
            return f"No single report matches '{report}'. Candidates: {names}"
        found = matches[0]
    return (f'slug: {found["slug"]}\ntitle: {found["title"]}\ntabled: {found["tabled"]}\n'
            f'agencies examined: {found["examined"] or "not listed"}\nurl: {found["url"]}')


def calculate_percentage_change(old_value: float, new_value: float) -> str:
    if old_value == 0:
        return "Error: percentage change from zero is undefined."
    change = (new_value - old_value) / abs(old_value) * 100
    return f"{change:+.1f}% (from {old_value:g} to {new_value:g})"


TOOL_SCHEMAS = [
    {
        "name": "search_reports",
        "description": "Search the VAGO audit reports. Returns the best-matching pages, each "
                       "labelled with report slug and PDF page number. Call it again with "
                       "different words if the passages do not answer the question.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "What to look for, in plain words"},
                "report": {"type": "string", "description": "Optional report slug to search within"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_report_metadata",
        "description": "Title, tabled (publication) date, agencies examined and URL of one report.",
        "parameters": {
            "type": "object",
            "properties": {"report": {"type": "string", "description": "Report slug or words from its title"}},
            "required": ["report"],
        },
    },
    {
        "name": "calculate_percentage_change",
        "description": "Exact percentage change from an old value to a new value. Use it instead of doing arithmetic yourself.",
        "parameters": {
            "type": "object",
            "properties": {"old_value": {"type": "number"}, "new_value": {"type": "number"}},
            "required": ["old_value", "new_value"],
        },
    },
]
