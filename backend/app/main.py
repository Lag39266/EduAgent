"""The FastAPI app - every URL EduAgent responds to is defined in this file.

MAP of what lives where:
  PAGES (return HTML, one per static file in app/static/):
    /create (and /)   -> index.html       build a challenge from a repo
    /solve            -> solve.html       answer the challenge
    /review           -> review.html      see your score + feedback
    /leaderboard      -> leaderboard.html top students by XP
    /daily            -> daily.html       today's streak/bonus status
    /profile          -> profile.html     your stats, badges, history

  API (return JSON, called by the JS on those pages):
    POST /api/challenges/create                  -> make a new challenge
    GET  /api/daily/languages                     -> languages offered on the Daily page
    POST /api/daily/create                        -> make today's daily challenge for a language
                                                     (repo per language set in services/daily.py)
    GET  /api/challenges/{id}                     -> load a challenge back
    POST /api/challenges/{id}/submit              -> grade an answer
    GET  /api/challenges/{id}/review              -> load the latest grade
    GET  /api/students/{id}/progress              -> XP/level/streak/badges
    PUT  /api/students/{id}/display-name          -> set leaderboard name
    GET  /api/students/{id}/history               -> past submissions
    GET  /api/leaderboard                         -> top students by XP

Challenge/submission database logic lives in services/repository.py.
All XP/level/streak/badge logic lives in services/gamification.py.
This file just wires HTTP requests to those two modules and back.
"""

from __future__ import annotations

import json
import inspect
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from app.core.config import settings
from app.core.mcp import GitHubMCP
from app.services.db import init_db
from app.services import repository
from app.services import gamification
from app.services import daily
from app.graphs.challenge_graph import build_challenge_graph
from app.graphs.evaluation_graph import build_evaluation_graph

STATIC_DIR = Path(__file__).resolve().parent / "static"
FAVICON_PATH = STATIC_DIR / "favicon.ico"
logger = logging.getLogger(__name__)


def _challenge_error_status(detail: str) -> int:
    normalized = detail.lower()
    infra_markers = (
        "failed to select files:",
        "failed to initialize file content tool:",
        "failed to fetch file",
        "failed to generate challenge artifact:",
    )
    client_markers = (
        "repo_url is required",
        "only github.com urls are supported",
        "invalid github repo url",
        "task_type must be one of",
        "no suitable code files",
        "challenge changed_file must",
        "target file is empty",
        "missing from fetched source files",
        "challenge must include exactly one",
        "rewrite task must",
        "blank_fill task must",
        "generated task_type mismatch",
        "could not read file:",
    )
    if any(m in normalized for m in infra_markers):
        return 502
    if any(m in normalized for m in client_markers):
        return 400
    # Anything we don't recognize is treated as an upstream/server failure
    # rather than a client mistake, since that's the safer default guess.
    return 502


class CreateChallengeRequest(BaseModel):
    repo_url: str = Field(min_length=1)
    ref: str = "main"
    language: str = "python"
    task_type: Literal["rewrite", "blank_fill"] = "rewrite"
    # Optional: specific file path(s) to use. If left empty, the pipeline
    # picks one file automatically.
    file_paths: List[str] = Field(default_factory=list)
    # Which student is creating this challenge. The frontend generates a
    # random id once per browser and sends it on every request.
    student_id: str = Field(min_length=1)

    @field_validator("repo_url")
    @classmethod
    def normalize_repo_url(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("repo_url cannot be empty")
        return value


class CreateChallengeResponse(BaseModel):
    session_id: str
    task_type: Literal["rewrite", "blank_fill"]
    title: str
    language: str
    student_instructions_md: str
    files: Dict[str, str]  # modified files shown to student
    edits: List[Dict[str, Any]]
    blanks: List[Dict[str, Any]]


class SubmitRequest(BaseModel):
    explanation_md: str = ""
    filled_files: Dict[str, str]
    # Which student is submitting this answer. Needed so we know whose XP,
    # level, streak, and badges to update.
    student_id: str = Field(min_length=1)


class SubmitResponse(BaseModel):
    session_id: str
    evaluation: Dict[str, Any]
    progress: Dict[str, Any]
    new_badges: List[Dict[str, Any]]


class ReviewResponse(BaseModel):
    session_id: str
    task_type: Literal["rewrite", "blank_fill"]
    evaluation: Dict[str, Any]
    progress: Dict[str, Any]
    new_badges: List[Dict[str, Any]]


class SetDisplayNameRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=40)


class CreateDailyChallengeRequest(BaseModel):
    # The daily challenge's repo/branch/file come from services/daily.py, so
    # the frontend only sends who the student is and which language they picked.
    student_id: str = Field(min_length=1)
    language: str = daily.DEFAULT_DAILY_LANGUAGE


@asynccontextmanager
async def lifespan(app: FastAPI):
    # db
    init_db()

    # github mcp
    github = GitHubMCP()
    await github.init()
    app.state.github = github

    # graphs
    app.state.challenge_graph = build_challenge_graph(github)
    app.state.eval_graph = build_evaluation_graph()

    try:
        yield
    finally:
        client = getattr(github, "client", None)
        if client is None:
            return

        close_async = getattr(client, "aclose", None)
        if callable(close_async):
            await close_async()
            return

        close_sync = getattr(client, "close", None)
        if callable(close_sync):
            maybe_awaitable = close_sync()
            if inspect.isawaitable(maybe_awaitable):
                await maybe_awaitable


app = FastAPI(title="Edu-Agent", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ALLOW_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# static
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _static_page(filename: str) -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / filename).read_text(encoding="utf-8"))


@app.get("/", response_class=HTMLResponse)
@app.get("/create", response_class=HTMLResponse)
def create_ui():
    return _static_page("index.html")


@app.get("/solve", response_class=HTMLResponse)
def solve_ui():
    return _static_page("solve.html")


@app.get("/review", response_class=HTMLResponse)
def review_ui():
    return _static_page("review.html")


@app.get("/leaderboard", response_class=HTMLResponse)
def leaderboard_ui():
    return _static_page("leaderboard.html")


@app.get("/daily", response_class=HTMLResponse)
def daily_ui():
    return _static_page("daily.html")


@app.get("/profile", response_class=HTMLResponse)
def profile_ui():
    return _static_page("profile.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    if FAVICON_PATH.exists():
        return FileResponse(FAVICON_PATH)
    return Response(status_code=204)


async def _build_and_save_challenge(
    *,
    repo_url: str,
    ref: str,
    language: str,
    task_type: str,
    file_paths: List[str],
    student_id: str,
    pick_index: Optional[int] = None,
    candidate_filter: Optional[str] = None,
) -> Dict[str, Any]:
    """Shared by the normal Create page AND the Daily Challenge.

    Runs the challenge pipeline (fetch a file from GitHub, have the AI turn it
    into a challenge), saves it, and returns what the frontend needs. The two
    endpoints below only differ in WHERE these settings come from: the
    student's form, or services/daily.py.
    """
    graph = app.state.challenge_graph

    state = {
        "repo_url": repo_url,
        "ref": ref,
        "language": language,
        "task_type": task_type,
        "requested_paths": file_paths,
        "pick_index": pick_index,
        "candidate_filter": candidate_filter,
    }

    try:
        out = await graph.ainvoke(state)
    except Exception as e:
        logger.exception("Challenge pipeline failed for repo_url=%s ref=%s", repo_url, ref)
        raise HTTPException(status_code=502, detail=f"Challenge pipeline failed: {e}")

    if out.get("error"):
        detail = str(out["error"])
        status_code = _challenge_error_status(detail)
        logger.warning(
            "Challenge creation rejected status=%s repo_url=%s ref=%s task_type=%s error=%s",
            status_code,
            repo_url,
            ref,
            task_type,
            detail,
        )
        raise HTTPException(status_code=status_code, detail=detail)

    challenge = out.get("challenge")
    if not isinstance(challenge, dict):
        raise HTTPException(status_code=500, detail="Invalid challenge artifact generated.")
    final_task_type = challenge.get("task_type", task_type)
    if final_task_type not in ("rewrite", "blank_fill"):
        final_task_type = task_type

    try:
        # Save to the database - the challenge JSON is stored as-is so the
        # submit/review endpoints can load it back later for grading.
        row = repository.create_challenge_session(
            repo_url=repo_url,
            owner=out["owner"],
            repo=out["repo"],
            ref=ref,
            language=language,
            target_paths=out.get("target_paths", []),
            challenge=challenge,
            student_id=student_id,
        )
    except KeyError as e:
        logger.exception("Missing pipeline field while persisting challenge: %s", e)
        raise HTTPException(status_code=500, detail=f"Missing pipeline field: {e}")
    except Exception as e:
        logger.exception("Failed to persist challenge session")
        raise HTTPException(status_code=500, detail=f"Failed to persist challenge session: {e}")

    # Send back to the frontend: only the fields needed to render and
    # answer the challenge (not internal bookkeeping fields).
    resp = {
        "session_id": row.id,
        "task_type": final_task_type,
        "title": challenge["title"],
        "language": challenge["language"],
        "student_instructions_md": challenge["student_instructions_md"],
        "files": challenge["files"],
        "edits": challenge["edits"],
        "blanks": challenge.get("blanks", []),
    }
    return resp


@app.post("/api/challenges/create", response_model=CreateChallengeResponse)
async def create_challenge(req: CreateChallengeRequest):
    # Normal Create page: every setting comes from the student's form.
    return await _build_and_save_challenge(
        repo_url=req.repo_url,
        ref=req.ref,
        language=req.language,
        task_type=req.task_type,
        file_paths=req.file_paths,
        student_id=req.student_id,
    )


@app.get("/api/daily/languages")
def get_daily_languages():
    # Feeds the Daily page's language dropdown, so the list of languages and
    # their repos only has to be written once (in services/daily.py).
    return daily.list_daily_languages()


@app.post("/api/daily/create", response_model=CreateChallengeResponse)
async def create_daily_challenge(req: CreateDailyChallengeRequest):
    # Daily Challenge: the repo comes from services/daily.py based on the
    # language the student picked - they can't point it at another repo.
    settings_for_language = daily.daily_settings_for(req.language)
    if settings_for_language is None:
        offered = ", ".join(item["language"] for item in daily.list_daily_languages())
        raise HTTPException(
            status_code=400,
            detail=f"No daily challenge for '{req.language}'. Pick one of: {offered}.",
        )

    return await _build_and_save_challenge(
        repo_url=settings_for_language["repo_url"],
        ref=settings_for_language["ref"],
        language=req.language.strip().lower(),
        task_type=daily.DAILY_TASK_TYPE,
        file_paths=[],
        student_id=req.student_id,
        pick_index=daily.todays_pick_index(),
        candidate_filter=settings_for_language["file_filter"],
    )


@app.get("/api/challenges/{session_id}")
def get_challenge(session_id: str):
    row = repository.get_challenge_session(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="Session not found")

    challenge = json.loads(row.challenge_json)
    task_type = challenge.get("task_type", "rewrite")
    if task_type not in ("rewrite", "blank_fill"):
        task_type = "rewrite"
    data = {
        "session_id": row.id,
        "repo_url": row.repo_url,
        "owner": row.owner,
        "repo": row.repo,
        "ref": row.ref,
        "language": row.language,
        "target_paths": json.loads(row.target_paths_json),
        "challenge": {
            "task_type": task_type,
            "title": challenge["title"],
            "language": challenge["language"],
            "student_instructions_md": challenge["student_instructions_md"],
            "files": challenge["files"],
            "edits": challenge["edits"],
            "blanks": challenge.get("blanks", []),
        },
    }
    return data


@app.post("/api/challenges/{session_id}/submit", response_model=SubmitResponse)
async def submit(session_id: str, req: SubmitRequest):
    row = repository.get_challenge_session(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="Session not found")

    challenge = json.loads(row.challenge_json)
    graph = app.state.eval_graph

    state = {
        "session": row.model_dump(),
        "challenge": challenge,
        "filled_files": req.filled_files,
        "explanation_md": req.explanation_md,
    }

    try:
        out = await graph.ainvoke(state)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Evaluation pipeline failed: {e}")

    if out.get("error"):
        raise HTTPException(status_code=400, detail=out["error"])

    evaluation = out.get("evaluation")
    if not isinstance(evaluation, dict):
        raise HTTPException(status_code=500, detail="Invalid evaluation artifact generated.")

    # Update the student's XP, level, streak, and badges based on this
    # submission's score, before we persist the submission, so the
    # submission row can store a snapshot of the resulting progress.
    total_score = evaluation.get("total_score", 0)
    if not isinstance(total_score, int):
        total_score = 0
    progress, new_badges = gamification.apply_submission_rewards(req.student_id, total_score)

    try:
        repository.create_submission(
            session_id=session_id,
            explanation_md=req.explanation_md,
            filled_files=req.filled_files,
            evaluation=evaluation,
            progress_after=progress,
            new_badges=new_badges,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to persist submission: {e}")

    return {
        "session_id": session_id,
        "evaluation": evaluation,
        "progress": progress,
        "new_badges": new_badges,
    }


@app.get("/api/challenges/{session_id}/review", response_model=ReviewResponse)
def get_latest_review(session_id: str):
    session = repository.get_challenge_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    submission = repository.get_latest_submission(session_id)
    if not submission:
        raise HTTPException(status_code=404, detail="No review found for this session")

    challenge = json.loads(session.challenge_json)
    task_type = challenge.get("task_type", "rewrite")
    if task_type not in ("rewrite", "blank_fill"):
        task_type = "rewrite"

    return {
        "session_id": session_id,
        "task_type": task_type,
        "evaluation": json.loads(submission.evaluation_json),
        "progress": json.loads(submission.progress_after_json),
        "new_badges": json.loads(submission.new_badges_json),
    }


@app.get("/api/students/{student_id}/progress")
def get_student_progress(student_id: str):
    return gamification.get_progress_dict(student_id)


@app.put("/api/students/{student_id}/display-name")
def put_student_display_name(student_id: str, req: SetDisplayNameRequest):
    return gamification.set_display_name(student_id, req.display_name.strip())


@app.get("/api/students/{student_id}/history")
def get_student_history_endpoint(student_id: str):
    return gamification.get_student_history(student_id)


@app.get("/api/leaderboard")
def get_leaderboard_endpoint(limit: int = 20):
    return gamification.get_leaderboard(limit)
