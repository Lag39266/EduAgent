"""The three database tables EduAgent uses. SQLModel turns each class below
into one SQL table - the field names become column names.

  - ChallengeSession: one row per challenge a student has started.
  - Submission: one row per answer a student submitted for a challenge
    (a student can submit more than once for the same session).
  - StudentProgress: one row per student, holding their XP/level/streak/
    badges. See gamification.py for the RULES that update these fields -
    this file only defines the shape of the data.

If you add a new field here, remember: SQLModel.metadata.create_all()
(called in db.py) only creates brand NEW tables, it will not add a new
column to a table that already exists. So after adding a field, delete
backend/data/app.db and restart the server to get a fresh database with
the new column.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from sqlmodel import SQLModel, Field


class ChallengeSession(SQLModel, table=True):
    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    repo_url: str
    owner: str
    repo: str
    ref: str = "main"
    language: str = "python"
    # Which student created this challenge. Optional for now so nothing breaks
    # if a request ever comes in without one, but the frontend always sends it.
    student_id: Optional[str] = Field(default=None, index=True)

    # Stored as JSON strings instead of separate tables/columns. Keeps the
    # schema simple for now - good enough for a first version, even though
    # it means we can't query inside these fields with SQL.
    target_paths_json: str
    challenge_json: str

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Submission(SQLModel, table=True):
    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    session_id: str = Field(index=True)

    explanation_md: str
    filled_files_json: str
    evaluation_json: str
    # A snapshot of the student's gamification progress right after this
    # submission, plus any badges newly unlocked by it. Stored here (not just
    # computed live) so the review page shows the same thing whether it is
    # opened right after submitting or re-opened later.
    progress_after_json: str = Field(default="{}")
    new_badges_json: str = Field(default="[]")

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class StudentProgress(SQLModel, table=True):
    """Tracks one student's gamification progress across every challenge they attempt.

    This is intentionally simple for a first draft: there is no login and no
    password. The student_id is just a random id the browser generates once
    and stores in localStorage, so the same student_id keeps reappearing as
    long as the student keeps using the same browser.
    """

    student_id: str = Field(primary_key=True)
    # An optional name the student picks for themselves, shown on the
    # leaderboard instead of their raw id. Nothing stops two students from
    # picking the same name; this is a nickname, not an account system.
    display_name: Optional[str] = Field(default=None)
    total_xp: int = Field(default=0)
    level: int = Field(default=1)
    current_streak: int = Field(default=0)
    longest_streak: int = Field(default=0)
    # Stored as "YYYY-MM-DD" rather than a full datetime, since streaks are
    # measured in whole days, not hours or minutes.
    last_activity_date: Optional[str] = Field(default=None)
    # How many submissions this student has ever made, and how many of those
    # scored a perfect 100. Tracked as running counters (rather than counted
    # on demand from the Submission table) so badge checks stay cheap.
    total_submissions: int = Field(default=0)
    perfect_score_count: int = Field(default=0)
    # JSON list of badge id strings, e.g. ["first_challenge", "streak_3"].
    badges_json: str = Field(default="[]")
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
