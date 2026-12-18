"""Tests for the parts that need no model: tools, retrieval maths, answer checks."""

from ask_the_auditor import agent
from ask_the_auditor.index import chunk_pages
from ask_the_auditor.retrieve import rrf_merge
from ask_the_auditor.schema import Answer, Citation
from ask_the_auditor.tools import calculate_percentage_change

PAGE = "In 2022–23, 66.3 per cent of patients were seen on time.\nThe department’s target is 80 per cent."


def fake_pages(monkeypatch):
    monkeypatch.setattr(agent, "page_texts", lambda: {("rep", 4): agent.normalise(PAGE)})


def answer_with(quote, page=4, **extra):
    fields = dict(answer="x", citations=[Citation(report="rep", page=page, quote=quote)],
                  confidence="high", refused=False, needs_human_review=False)
    return Answer(**{**fields, **extra})


def test_percentage_change():
    assert calculate_percentage_change(80, 100).startswith("+25.0%")
    assert calculate_percentage_change(100, 80).startswith("-20.0%")
    assert "undefined" in calculate_percentage_change(0, 5)


def test_rrf_rewards_agreement_between_rankings():
    scores = rrf_merge([[1, 2, 3], [2, 1, 9]])
    assert max(scores, key=scores.get) in (1, 2)
    assert scores[1] > scores[3] and scores[2] > scores[9]


def test_window_chunks_keep_report_and_page():
    pages = [{"slug": "rep", "page": 7, "text": " ".join(["word"] * 500)}]
    chunks = chunk_pages(pages, "window")
    assert len(chunks) > 1
    assert all(c["slug"] == "rep" and c["page"] == 7 for c in chunks)


def test_exact_quote_passes_despite_line_breaks_and_case(monkeypatch):
    fake_pages(monkeypatch)
    quote = "66.3 per cent of patients were seen on time. the department's target"
    assert agent.check_answer(answer_with(quote), {("rep", 4)}) == []


def test_invented_quote_goes_to_review(monkeypatch):
    fake_pages(monkeypatch)
    reasons = agent.check_answer(answer_with("90 per cent were seen on time"), {("rep", 4)})
    assert reasons == ["rep p4: quote not found on page"]


def test_citing_a_page_never_retrieved_goes_to_review(monkeypatch):
    fake_pages(monkeypatch)
    reasons = agent.check_answer(answer_with("66.3 per cent"), seen_pages=set())
    assert "page was never retrieved" in reasons[0]


def test_low_confidence_goes_to_review(monkeypatch):
    fake_pages(monkeypatch)
    reasons = agent.check_answer(answer_with("66.3 per cent", confidence="low"), {("rep", 4)})
    assert reasons == ["low confidence"]


def test_personal_ids_are_removed():
    a = answer_with("x", answer="Card 2123 45670 1, email jo@example.com, mobile 0412 345 678")
    cleaned = agent.redact_personal_ids(a).answer
    assert "2123" not in cleaned and "example.com" not in cleaned and "0412" not in cleaned


def test_scrub_removes_titled_names_ids_and_relatives_surnames():
    from ask_the_auditor.privacy import scrub
    text = ("Ms Marigold Quenby-Tarrant, date of birth 03/07/1951, Medicare number 2953 61847 2. "
            "Her daughter, Juniper Quenby-Tarrant, is on 0491 570 156.")
    cleaned = scrub(text)
    for leaked in ("Marigold", "Quenby", "Juniper", "1951", "2953", "0491"):
        assert leaked not in cleaned


def test_test_fixtures_are_never_served_by_default(monkeypatch):
    """Invented evaluation documents must not reach the agent or MCP server outside the eval."""
    import numpy as np
    from ask_the_auditor import retrieve
    chunks = [{"slug": "real-report", "page": 1, "text": "ambulance transport trips"},
              {"slug": "fixture", "page": 1, "text": "ambulance transport trips", "test_fixture": True}]
    vectors = np.ones((2, 3), dtype=np.float32)
    monkeypatch.setattr(retrieve, "load_index", lambda chunking: (chunks, vectors, retrieve.BM25Okapi([["a"], ["a"]])))
    monkeypatch.setattr(retrieve, "embed", lambda texts, kind: np.ones((1, 3), dtype=np.float32))
    assert [p.slug for p in retrieve.search("ambulance")] == ["real-report"]
    assert {p.slug for p in retrieve.search("ambulance", include_test_fixtures=True)} == {"real-report", "fixture"}


def test_numbers_match_only_as_whole_numbers():
    from eval.grading import has_fact
    assert has_fact("It rose 18 per cent", "18%")
    assert not has_fact("Since 2017–18 it rose", "18%")
    assert not has_fact("about 140,000 people", "40000")
    assert not has_fact("$14 million", "4 million")
    assert has_fact("over 40,000 Victorians", "40000")
