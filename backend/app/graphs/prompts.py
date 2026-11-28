from __future__ import annotations

from typing import Dict, List
from pydantic import BaseModel, Field


class ChallengeArtifact(BaseModel):
    # 1-based line numbers selected by the LLM from the original file.
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)


class ExplainArtifact(ChallengeArtifact):
    # Rewritten snippet that should replace the selected line range.
    rewritten_snippet: str = Field(min_length=1)


class BlankFillArtifact(ChallengeArtifact):
    # A short hint shown to the student next to the "Missing code" gap.
    # Optional (defaults to ""), so a challenge still builds if the AI leaves
    # it out - challenge_graph.py then makes a simple hint of its own.
    hint: str = Field(
        default="",
        description=(
            "One short sentence in plain English for a beginner, saying WHAT the "
            "missing lines should do. Must not contain any code or the answer."
        ),
    )


class GradeArtifact(BaseModel):
    total_score: int = Field(ge=0, le=100)
    passed_blanks: bool
    feedback_md: str
    suggestions: List[str] = Field(default_factory=list)
