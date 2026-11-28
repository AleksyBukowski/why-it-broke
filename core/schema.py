"""Data schema for model responses and final reports.

The model must answer with exactly one of two shapes, selected by `status`:
  * NeedsContext - the log alone is not enough; ask the user a few questions.
  * Analysis     - the final diagnosis.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, TypeAdapter

HEADLINE_PREFIX = "Here's why it broke:"

ErrorCategory = Literal[
    "dependency",
    "configuration",
    "network",
    "permissions",
    "resources",
    "code_bug",
    "data",
    "external_service",
    "unknown",
]


class RelevantLine(BaseModel):
    line_number: int = Field(description="Number of the line as given in the L<n>: prefix.")
    text: str = Field(description="The line's content, copied from the log (without the L<n>: prefix).")
    why: str = Field(description="One short sentence: why this line matters.")


class NeedsContext(BaseModel):
    status: Literal["needs_context"]
    missing: str = Field(description="What information is missing and why it matters for the diagnosis.")
    questions: list[str] = Field(min_length=1, max_length=3)


class Analysis(BaseModel):
    status: Literal["analysis"]
    summary: str = Field(description="One sentence describing what went wrong.")
    relevant_lines: list[RelevantLine] = Field(min_length=1)
    probable_cause: str
    confidence: Literal["low", "medium", "high"]
    is_hypothesis: bool = Field(description="True if the cause is a guess that could not be confirmed from the log.")
    diagnostic_steps: list[str] = Field(min_length=1)
    assumptions: list[str] = Field(default_factory=list)
    error_category: ErrorCategory


ModelResponse = Annotated[Union[NeedsContext, Analysis], Field(discriminator="status")]

ANY_RESPONSE = TypeAdapter(ModelResponse)
ANALYSIS_ONLY = TypeAdapter(Analysis)


@dataclass
class RejectedLine:
    """A line the model cited that could not be matched to the real log."""

    line_number: int
    text: str
    reason: str


@dataclass
class Report:
    """Final result handed to the UI: verified analysis plus run metadata."""

    analysis: Analysis
    rejected_lines: list[RejectedLine] = field(default_factory=list)
    question_rounds: int = 0
    forced_answer: bool = False  # True when the question limit was hit

    @property
    def headline(self) -> str:
        return f"{HEADLINE_PREFIX} {self.analysis.summary}"

    def to_dict(self) -> dict:
        return {
            "headline": self.headline,
            "analysis": self.analysis.model_dump(),
            "rejected_lines": [vars(r) for r in self.rejected_lines],
            "question_rounds": self.question_rounds,
            "forced_answer": self.forced_answer,
        }
