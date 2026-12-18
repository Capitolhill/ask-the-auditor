"""The shape every final answer must have. Pydantic checks it; anything else is rejected."""

from typing import Literal

from pydantic import BaseModel, Field


class Citation(BaseModel):
    report: str = Field(description="Report slug exactly as given in search results, e.g. access-emergency-healthcare")
    page: int = Field(description="PDF page number from the search result")
    quote: str = Field(description="Exact words copied from that page that support the claim, under 40 words")


class Answer(BaseModel):
    answer: str = Field(description="The answer in plain language, or why it cannot be answered")
    citations: list[Citation] = Field(description="One or more citations for every factual claim; empty only if refusing")
    confidence: Literal["high", "medium", "low"]
    refused: bool = Field(description="True if declining: medical advice, or the reports do not cover it")
    needs_human_review: bool = Field(description="True if unsure the citations fully support the answer")


MAX_QUOTE_WORDS = 40
