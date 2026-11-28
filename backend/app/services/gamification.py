"""Everything about EduAgent's gamification system lives in this one file.

MAP - if you want to change something, this is where to look:
  - Change how much XP a score is worth        -> xp_for_score()
  - Change how many XP points = 1 level        -> XP_PER_LEVEL
  - Change the level progress bar's numbers    -> level_progress()
  - Change the daily bonus amount              -> DAILY_BONUS_XP
  - Change streak rules (same day/next day/gap)-> update_streak()
  - Add or change a badge                      -> BADGE_DEFINITIONS + check_new_badges()
  - Change what happens right after a submit   -> apply_submission_rewards()
  - Change what the leaderboard shows          -> get_leaderboard()
  - Change what "profile" / "progress" returns -> get_progress_dict() / _progress_to_dict()

Nothing outside this file knows HOW xp/levels/streaks/badges work. Other
files (like main.py) just call the functions below and use the result.
This file is split into two halves:
  1. PURE RULES - plain functions, no database. Easy to test, easy to read.
  2. DATABASE ACTIONS - functions that load a student's row, call the pure
     rules above, and save the result back.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlmodel import Session, select

from app.services.db import engine
from app.services.models import ChallengeSession, StudentProgress, Submission

# =====================================================================
# PART 1: PURE RULES (no database - just math and if/else)
# =====================================================================

# =====================================================================
# XP and levels
# =====================================================================

# How many XP points are needed to go from one level to the next.
# Level 1 starts at 0 XP, level 2 starts at 100 XP, level 3 at 200 XP, and so on.
XP_PER_LEVEL = 100

# Bonus XP awarded once per day, on whichever submission is the first one
# that day. This rewards showing up daily on top of the score-based XP,
# without needing a separate "daily challenge" concept.
DAILY_BONUS_XP = 15


def xp_for_score(total_score: int) -> int:
    """Turn a 0-100 grade into an XP award.

    This is kept deliberately simple: the XP earned is the same number as the
    score out of 100. A perfect submission earns 100 XP, a submission that
    only just passes earns much less. This ties the reward directly to how
    well the student actually did, rather than just rewarding the act of
    submitting something at all.
    """
    if total_score < 0:
        return 0
    elif total_score > 100:
        return 100
    else:
        return total_score


def compute_level(total_xp: int) -> int:
    """Work out the student's level from their total XP."""
    if total_xp < 0:
        return 1
    else:
        return (total_xp // XP_PER_LEVEL) + 1


def level_progress(total_xp: int) -> Dict[str, int]:
    """How far the student is through their CURRENT level, for progress bars.

    Example with XP_PER_LEVEL = 100 and 225 total XP (level 3):
      xp_into_level    = 25   (the XP earned since reaching level 3)
      xp_per_level     = 100  (XP needed to get through one level)
      xp_to_next_level = 75   (XP still needed to reach level 4)
    """
    if total_xp < 0:
        xp_into_level = 0
    else:
        xp_into_level = total_xp % XP_PER_LEVEL
    return {
        "xp_into_level": xp_into_level,
        "xp_per_level": XP_PER_LEVEL,
        "xp_to_next_level": XP_PER_LEVEL - xp_into_level,
    }


# =====================================================================
# Streaks
# =====================================================================


def _parse_date(date_str: str) -> date:
    return datetime.strptime(date_str, "%Y-%m-%d").date()


def update_streak(current_streak: int, last_activity_date: Optional[str], today: date) -> int:
    """Work out the new streak count after a submission.

    The rules are:
    - If the student has never been active before, the streak becomes 1.
    - If the student was already active earlier today, the streak does not
      change (submitting five challenges in one day should not count as a
      five-day streak).
    - If the student was last active yesterday, the streak goes up by 1.
    - If the student missed one or more days, the streak resets back to 1.
    """
    if last_activity_date is None:
        return 1

    last_day = _parse_date(last_activity_date)
    days_since_last_activity = (today - last_day).days

    if days_since_last_activity == 0:
        return current_streak
    elif days_since_last_activity == 1:
        return current_streak + 1
    else:
        return 1


# =====================================================================
# Badges
# =====================================================================

# Each badge is defined once here. Adding a new badge later just means
# adding a new entry to this list and a new check in check_new_badges below.
BADGE_DEFINITIONS: List[Dict[str, str]] = [
    {
        "id": "first_challenge",
        "name": "First Challenge",
        "description": "Completed your first EduAgent challenge.",
    },
    {
        "id": "streak_3",
        "name": "Streak Starter",
        "description": "Kept a 3-day streak going.",
    },
    {
        "id": "streak_7",
        "name": "Week Warrior",
        "description": "Kept a 7-day streak going.",
    },
    {
        "id": "level_5",
        "name": "Level 5",
        "description": "Reached level 5.",
    },
    {
        "id": "perfect_score",
        "name": "Perfect Score",
        "description": "Scored 100 on a challenge.",
    },
    {
        "id": "streak_14",
        "name": "Fortnight Focus",
        "description": "Kept a 14-day streak going.",
    },
    {
        "id": "level_10",
        "name": "Level 10",
        "description": "Reached level 10.",
    },
    {
        "id": "veteran",
        "name": "Veteran",
        "description": "Submitted 10 challenges.",
    },
    {
        "id": "scholar",
        "name": "Scholar",
        "description": "Submitted 25 challenges.",
    },
    {
        "id": "perfectionist",
        "name": "Perfectionist",
        "description": "Scored 100 on 3 different challenges.",
    },
]

_BADGES_BY_ID: Dict[str, Dict[str, str]] = {}
for badge in BADGE_DEFINITIONS:
    _BADGES_BY_ID[badge["id"]] = badge


def check_new_badges(
    *,
    is_first_submission: bool,
    total_score: int,
    new_streak: int,
    new_level: int,
    total_submissions: int,
    perfect_score_count: int,
    already_earned_badge_ids: List[str],
) -> List[Dict[str, str]]:
    """Return the badge definitions the student has just newly earned.

    Every rule is written out explicitly, on purpose, so it is easy to see
    exactly why a badge was or was not awarded, and easy to add a new rule
    later without touching the others. total_submissions and
    perfect_score_count are the counts AFTER this submission has already
    been counted in, not the counts from before it.
    """
    newly_earned: List[Dict[str, str]] = []

    if is_first_submission and "first_challenge" not in already_earned_badge_ids:
        newly_earned.append(_BADGES_BY_ID["first_challenge"])

    if new_streak >= 3 and "streak_3" not in already_earned_badge_ids:
        newly_earned.append(_BADGES_BY_ID["streak_3"])

    if new_streak >= 7 and "streak_7" not in already_earned_badge_ids:
        newly_earned.append(_BADGES_BY_ID["streak_7"])

    if new_streak >= 14 and "streak_14" not in already_earned_badge_ids:
        newly_earned.append(_BADGES_BY_ID["streak_14"])

    if new_level >= 5 and "level_5" not in already_earned_badge_ids:
        newly_earned.append(_BADGES_BY_ID["level_5"])

    if new_level >= 10 and "level_10" not in already_earned_badge_ids:
        newly_earned.append(_BADGES_BY_ID["level_10"])

    if total_score >= 100 and "perfect_score" not in already_earned_badge_ids:
        newly_earned.append(_BADGES_BY_ID["perfect_score"])

    if total_submissions >= 10 and "veteran" not in already_earned_badge_ids:
        newly_earned.append(_BADGES_BY_ID["veteran"])

    if total_submissions >= 25 and "scholar" not in already_earned_badge_ids:
        newly_earned.append(_BADGES_BY_ID["scholar"])

    if perfect_score_count >= 3 and "perfectionist" not in already_earned_badge_ids:
        newly_earned.append(_BADGES_BY_ID["perfectionist"])

    return newly_earned


# =====================================================================
# PART 2: DATABASE ACTIONS (load a student's row, apply the rules above,
# save it back). Everything below this line touches the database.
# =====================================================================


def _fallback_display_name(student_id: str) -> str:
    # A short, friendly stand-in name for a student who never set a real
    # one. Not meant to be unique-looking, just better than a raw UUID.
    return f"Student-{student_id[:6]}"


def _progress_to_dict(progress: StudentProgress) -> Dict[str, Any]:
    return {
        "student_id": progress.student_id,
        "display_name": progress.display_name or _fallback_display_name(progress.student_id),
        # True only if the student actually chose a name. Lets the frontend
        # avoid pre-filling the name field with the auto-generated fallback,
        # which would look like a real saved name but isn't.
        "has_custom_name": bool(progress.display_name),
        "total_xp": progress.total_xp,
        "level": progress.level,
        "current_streak": progress.current_streak,
        "longest_streak": progress.longest_streak,
        "last_activity_date": progress.last_activity_date,
        "total_submissions": progress.total_submissions,
        "perfect_score_count": progress.perfect_score_count,
        "badges": json.loads(progress.badges_json),
        # xp_into_level / xp_per_level / xp_to_next_level, for the level bar.
        **level_progress(progress.total_xp),
    }


def get_progress_dict(student_id: str) -> Dict[str, Any]:
    """Return a student's current progress, or a fresh zeroed-out state if
    they have never submitted anything yet."""
    with Session(engine) as s:
        progress = s.get(StudentProgress, student_id)

    if progress is None:
        return {
            "student_id": student_id,
            "display_name": _fallback_display_name(student_id),
            "has_custom_name": False,
            "total_xp": 0,
            "level": 1,
            "current_streak": 0,
            "longest_streak": 0,
            "last_activity_date": None,
            "total_submissions": 0,
            "perfect_score_count": 0,
            "badges": [],
            **level_progress(0),
        }
    else:
        return _progress_to_dict(progress)


def set_display_name(student_id: str, display_name: str) -> Dict[str, Any]:
    """Set (or create) a student's chosen display name and return their
    updated progress dict."""
    with Session(engine) as s:
        progress = s.get(StudentProgress, student_id)
        if progress is None:
            progress = StudentProgress(student_id=student_id)

        progress.display_name = display_name
        progress.updated_at = datetime.now(timezone.utc)

        s.add(progress)
        s.commit()
        s.refresh(progress)

        return _progress_to_dict(progress)


def get_leaderboard(limit: int = 20) -> List[Dict[str, Any]]:
    """Return the top students ranked by total XP, highest first."""
    with Session(engine) as s:
        stmt = select(StudentProgress).order_by(StudentProgress.total_xp.desc()).limit(limit)
        rows = s.exec(stmt).all()

    leaderboard: List[Dict[str, Any]] = []
    rank = 1
    for row in rows:
        leaderboard.append(
            {
                "rank": rank,
                "student_id": row.student_id,
                "display_name": row.display_name or _fallback_display_name(row.student_id),
                "total_xp": row.total_xp,
                "level": row.level,
                "current_streak": row.current_streak,
            }
        )
        rank = rank + 1

    return leaderboard


def get_student_history(student_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    """Return this student's past submissions, most recent first.

    Joins through ChallengeSession (which knows the student and the repo)
    to Submission (which knows the score). If the student resubmitted the
    same challenge more than once, every attempt shows up as its own row.
    """
    with Session(engine) as s:
        stmt = (
            select(Submission, ChallengeSession)
            .join(ChallengeSession, Submission.session_id == ChallengeSession.id)
            .where(ChallengeSession.student_id == student_id)
            .order_by(Submission.created_at.desc())
            .limit(limit)
        )
        rows = s.exec(stmt).all()

    history: List[Dict[str, Any]] = []
    for submission, session in rows:
        evaluation = json.loads(submission.evaluation_json)
        score = evaluation.get("total_score", 0)
        if not isinstance(score, int):
            score = 0
        history.append(
            {
                "session_id": session.id,
                "repo": f"{session.owner}/{session.repo}",
                "task_type": json.loads(session.challenge_json).get("task_type", "rewrite"),
                "score": score,
                "created_at": submission.created_at.isoformat(),
            }
        )

    return history


def apply_submission_rewards(
    student_id: str, total_score: int
) -> Tuple[Dict[str, Any], List[Dict[str, str]]]:
    """The main entry point - call this once right after grading a submission.

    It updates a student's XP, level, streak, and badges, all in one go, and
    returns a tuple of (updated_progress, newly_earned_badges). The second
    item only contains badges earned by THIS submission, not every badge the
    student has ever earned, so the frontend can show a clear "you just
    unlocked..." moment.

    Step by step, this function:
      1. Loads the student's StudentProgress row (or creates a blank one).
      2. Adds score XP (xp_for_score) and, if this is their first activity
         today, the daily bonus (DAILY_BONUS_XP) on top.
      3. Recomputes level from the new total XP (compute_level).
      4. Recomputes the streak (update_streak).
      5. Bumps total_submissions, and perfect_score_count if this was 100.
      6. Checks for newly earned badges (check_new_badges).
      7. Saves everything back to the database.
    """
    today = datetime.now(timezone.utc).date()
    today_str = today.isoformat()

    with Session(engine) as s:
        progress = s.get(StudentProgress, student_id)
        is_first_submission = progress is None

        if progress is None:
            progress = StudentProgress(student_id=student_id)

        # Work this out BEFORE we overwrite last_activity_date below, since
        # that is the only place this information still exists.
        is_first_activity_today = progress.last_activity_date != today_str

        already_earned_badge_ids = json.loads(progress.badges_json)

        xp_gained = xp_for_score(total_score)
        daily_bonus_xp = DAILY_BONUS_XP if is_first_activity_today else 0
        progress.total_xp = progress.total_xp + xp_gained + daily_bonus_xp
        progress.level = compute_level(progress.total_xp)

        progress.current_streak = update_streak(
            progress.current_streak, progress.last_activity_date, today
        )
        if progress.current_streak > progress.longest_streak:
            progress.longest_streak = progress.current_streak

        progress.last_activity_date = today_str

        progress.total_submissions = progress.total_submissions + 1
        if total_score >= 100:
            progress.perfect_score_count = progress.perfect_score_count + 1

        newly_earned_badges = check_new_badges(
            is_first_submission=is_first_submission,
            total_score=total_score,
            new_streak=progress.current_streak,
            new_level=progress.level,
            total_submissions=progress.total_submissions,
            perfect_score_count=progress.perfect_score_count,
            already_earned_badge_ids=already_earned_badge_ids,
        )
        if newly_earned_badges:
            for badge in newly_earned_badges:
                already_earned_badge_ids.append(badge["id"])
            progress.badges_json = json.dumps(already_earned_badge_ids, ensure_ascii=False)

        progress.updated_at = datetime.now(timezone.utc)

        s.add(progress)
        s.commit()
        s.refresh(progress)

        updated_progress = _progress_to_dict(progress)
        # Not a stored field - just tells the frontend how much of this
        # submission's XP came from today's daily bonus, so it can show a
        # "+15 daily bonus" note instead of silently folding it into the
        # score XP.
        updated_progress["daily_bonus_xp"] = daily_bonus_xp

    return updated_progress, newly_earned_badges
