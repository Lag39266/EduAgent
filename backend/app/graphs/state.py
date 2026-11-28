from __future__ import annotations

from typing import Dict, List, Optional, TypedDict, Any


class ChallengeState(TypedDict, total=False):
    repo_url: str
    owner: str
    repo: str
    ref: str
    language: str
    task_type: str
    requested_paths: List[str]

    # Only set by the Daily Challenge (see services/daily.py). When
    # pick_index is set, file selection picks ONE file by position instead of
    # the first one found, so everyone gets the same file on the same day.
    # candidate_filter is a regex that narrows which files are allowed
    # (e.g. only files inside the "01_Day_..." to "30_Day_..." folders).
    pick_index: Optional[int]
    candidate_filter: Optional[str]

    # Backup files to try, in order, if the first one picked has no usable
    # code (e.g. a markdown lesson with no code examples in it).
    fallback_paths: List[str]

    # from github
    target_paths: List[str]
    files: Dict[str, str]  # path -> content

    # llm output
    challenge: Dict[str, Any]

    error: Optional[str]


class EvalState(TypedDict, total=False):
    session: Dict[str, Any]          # ChallengeSession as dict
    challenge: Dict[str, Any]        # challenge artifact json
    filled_files: Dict[str, str]
    explanation_md: str

    # computed
    diffs: Dict[str, Any]
    evaluation: Dict[str, Any]

    error: Optional[str]
