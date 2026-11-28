"""Database access for challenges and submissions ONLY.

This file does NOT know anything about XP, levels, streaks, or badges -
that is all in gamification.py now. If you're looking for gamification
logic, you're in the wrong file; go to gamification.py instead.

This file only handles:
  - Saving/loading a ChallengeSession (a challenge a student is working on)
  - Saving/loading a Submission (a student's answer + its grade)
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from sqlmodel import Session, select

from app.services.db import engine
from app.services.models import ChallengeSession, Submission


def create_challenge_session(
    *,
    repo_url: str,
    owner: str,
    repo: str,
    ref: str,
    language: str,
    target_paths: List[str],
    challenge: Dict[str, Any],
    student_id: Optional[str] = None,
) -> ChallengeSession:
    row = ChallengeSession(
        repo_url=repo_url,
        owner=owner,
        repo=repo,
        ref=ref,
        language=language,
        student_id=student_id,
        target_paths_json=json.dumps(target_paths, ensure_ascii=False),
        challenge_json=json.dumps(challenge, ensure_ascii=False),
    )
    with Session(engine) as s:
        s.add(row)
        s.commit()
        s.refresh(row)
    return row


def get_challenge_session(session_id: str) -> Optional[ChallengeSession]:
    with Session(engine) as s:
        stmt = select(ChallengeSession).where(ChallengeSession.id == session_id)
        return s.exec(stmt).first()


def create_submission(
    *,
    session_id: str,
    explanation_md: str,
    filled_files: Dict[str, str],
    evaluation: Dict[str, Any],
    progress_after: Dict[str, Any],
    new_badges: List[Dict[str, str]],
) -> Submission:
    row = Submission(
        session_id=session_id,
        explanation_md=explanation_md,
        filled_files_json=json.dumps(filled_files, ensure_ascii=False),
        evaluation_json=json.dumps(evaluation, ensure_ascii=False),
        progress_after_json=json.dumps(progress_after, ensure_ascii=False),
        new_badges_json=json.dumps(new_badges, ensure_ascii=False),
    )
    with Session(engine) as s:
        s.add(row)
        s.commit()
        s.refresh(row)
    return row


def get_latest_submission(session_id: str) -> Optional[Submission]:
    """Return the most recent review for a challenge session."""
    with Session(engine) as s:
        stmt = (
            select(Submission)
            .where(Submission.session_id == session_id)
            .order_by(Submission.created_at.desc())
            .limit(1)
        )
        return s.exec(stmt).first()
