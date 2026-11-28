from __future__ import annotations

import re
from typing import Dict, Any, List

from langgraph.graph import StateGraph, END

from app.core.llm import build_chat_model
from app.graphs.state import EvalState
from app.graphs.prompts import GradeArtifact
from app.utils.code_diff import compute_file_metrics


def _extract_blank_ids(text: str) -> set[str]:
    # BLANK:xxx style
    ids = set(re.findall(r"BLANK:([A-Za-z0-9_\-]+)", text))
    return ids


def _contains_blank_marker(text: str) -> bool:
    return bool(re.search(r"BLANK:[A-Za-z0-9_\-]+|BLANK_START|BLANK_END", text))


def _expected_blank_ids(challenge: Dict[str, Any]) -> set[str]:
    ids: set[str] = set()
    for item in challenge.get("blanks", []):
        if isinstance(item, dict) and isinstance(item.get("blank_id"), str):
            ids.add(item["blank_id"])
    return ids


def _challenge_task_type(challenge: Dict[str, Any]) -> str:
    task_type = str(challenge.get("task_type", "")).strip().lower()
    if task_type in ("rewrite", "blank_fill"):
        return task_type
    return "blank_fill" if challenge.get("blanks") else "rewrite"


async def node_compute_diffs(state: EvalState) -> EvalState:
    if state.get("error"):
        return state

    challenge_files: Dict[str, str] = state["challenge"]["files"]
    filled = state.get("filled_files", {})

    diffs: Dict[str, Any] = {"files": []}
    all_blank_ids = set()

    for path, ch_content in challenge_files.items():
        st_content = filled.get(path, "")
        diffs["files"].append(compute_file_metrics(ch_content, st_content, path))
        all_blank_ids |= _extract_blank_ids(st_content)

    diffs["student_blank_ids"] = sorted(all_blank_ids)
    state["diffs"] = diffs
    return state


def _build_grade_prompt(state: EvalState) -> str:
    ch = state["challenge"]
    task_type = _challenge_task_type(ch)
    blanks = ch.get("blanks", [])

    # The grader's instructions. Scoring stays fair, but the WRITTEN feedback
    # is aimed at beginners: plain words, what went well first, small next steps.
    parts = [
        "You are a friendly, encouraging tutor for people who are new to programming.",
        "Grade the student's submission fairly, then explain the result so a beginner can understand it.",
        "",
        "You will receive:",
        "1) The challenge description (including the blanks list)",
        "2) Scoring rules (total score: 100)",
        "3) The student's completed code and explanation",
        "4) diff/similarity and related metrics",
        "",
        f"Current task type: {task_type}",
        "",
        "Scoring focus:",
        "- rewrite: look only at the code between EXPLAIN_TARGET_START and EXPLAIN_TARGET_END.",
        "  Give marks for understanding WHAT the code does and HOW it works.",
        "  Everyday words are fine. Do NOT take marks off for missing technical terms.",
        "- blank_fill: check that the blank was filled in with code that works (no BLANK markers should remain).",
        "- for both tasks: getting it right matters most, then how clearly the student explained their thinking.",
        "",
        "How to write feedback_md (the student reads this):",
        "- Use plain, simple English and short sentences.",
        "- Start with what the student got right.",
        "- Then explain the single most important thing to improve. A tiny code example is fine if it helps.",
        "- If you must use a technical word, explain it in brackets the first time, e.g. 'loop (code that repeats)'.",
        "- Keep it under about 120 words.",
        "",
        "How to write suggestions (shown to the student as 'Next steps'):",
        "- Give 1 to 3 suggestions.",
        "- Each one is a small, concrete thing a beginner could try next, in plain words.",
        "",
        "Output must conform to GradeArtifact (structured).",
        "",
        "=== CHALLENGE TITLE ===",
        ch.get("title", ""),
        "",
        "=== STUDENT INSTRUCTIONS ===",
        ch.get("student_instructions_md", ""),
        "",
        "=== BLANKS ===",
        str(blanks),
        "",
        "=== STUDENT EXPLANATION ===",
        state.get("explanation_md", ""),
        "",
        "=== DIFFS/METRICS (TRUNCATED) ===",
    ]
    for f in state.get("diffs", {}).get("files", []):
        parts.append(f"\n---\nFILE: {f['path']}\nSIMILARITY: {f['similarity']}\nDIFF:\n{f['diff']}\n")

    parts.append("\n=== STUDENT FILES (TRUNCATED) ===")
    for path, content in state.get("filled_files", {}).items():
        parts.append(f"\n---\nFILE: {path}\n{content[:12000]}\n")

    return "\n".join(parts)


async def node_llm_grade(state: EvalState) -> EvalState:
    if state.get("error"):
        return state

    try:
        llm = build_chat_model(temperature=0.1).with_structured_output(GradeArtifact)

        prompt = _build_grade_prompt(state)
        grade: GradeArtifact = await llm.ainvoke(prompt)
    except Exception as e:
        state["error"] = f"Failed to evaluate submission: {e}"
        return state

    data = grade.model_dump()
    task_type = _challenge_task_type(state.get("challenge", {}))
    data["task_type"] = task_type
    challenge_files = state.get("challenge", {}).get("files", {})
    filled_files = state.get("filled_files", {})
    expected_blank_ids = _expected_blank_ids(state.get("challenge", {}))
    explanation_md = str(state.get("explanation_md", "") or "").strip()

    missing_files: List[str] = []
    empty_files: List[str] = []
    unresolved_blank_ids: set[str] = set()
    any_blank_marker_left = False

    for path, _ in challenge_files.items():
        if path not in filled_files:
            missing_files.append(path)
            continue

        content = filled_files.get(path, "")
        if not isinstance(content, str) or not content.strip():
            empty_files.append(path)
            continue

        if _contains_blank_marker(content):
            any_blank_marker_left = True
            unresolved_blank_ids |= _extract_blank_ids(content)

    unresolved_expected_ids = sorted(unresolved_blank_ids & expected_blank_ids)
    hard_fail_reasons: List[str] = []

    # These automatic checks run AFTER the AI grades. If any fail, the score
    # is capped at 59 and the reasons below are shown to the student in
    # "Next steps" - so they're written as plain instructions.
    if task_type == "blank_fill":
        if missing_files:
            hard_fail_reasons.append(
                f"Your answer was missing this file: {', '.join(sorted(missing_files))}"
            )
        if empty_files:
            hard_fail_reasons.append(
                f"This file was submitted empty: {', '.join(sorted(empty_files))}"
            )
        if unresolved_expected_ids:
            hard_fail_reasons.append(
                "The blank still needs filling in. Replace the BLANK marker with your code."
            )
        elif any_blank_marker_left:
            hard_fail_reasons.append(
                "Your code still has a BLANK marker in it. Replace it with your code."
            )
    else:
        # Explain tasks don't need code filled in, but they can't be empty.
        if missing_files:
            hard_fail_reasons.append(
                f"Your answer was missing this file: {', '.join(sorted(missing_files))}"
            )
        if empty_files:
            hard_fail_reasons.append(
                f"This file was submitted empty: {', '.join(sorted(empty_files))}"
            )
        if any_blank_marker_left:
            hard_fail_reasons.append(
                "Explain tasks shouldn't contain a BLANK marker. Please remove it."
            )
        if not explanation_md:
            hard_fail_reasons.append(
                "Write an explanation of the highlighted code before submitting."
            )

    if len(hard_fail_reasons) > 0:
        data["passed_blanks"] = False
        data["total_score"] = min(data["total_score"], 59)
    elif task_type == "rewrite":
        data["passed_blanks"] = True

    if len(hard_fail_reasons) > 0:
        suggestions = list(data.get("suggestions") or [])
        for reason in hard_fail_reasons:
            if reason not in suggestions:
                suggestions.append(reason)
        data["suggestions"] = suggestions

        feedback = data.get("feedback_md", "")
        suffix = "\n".join(f"- {reason}" for reason in hard_fail_reasons)
        if feedback:
            data["feedback_md"] = f"{feedback}\n\nSomething to fix first:\n{suffix}"
        else:
            data["feedback_md"] = f"Something to fix first:\n{suffix}"

    state["evaluation"] = data
    return state


def build_evaluation_graph():
    g = StateGraph(EvalState)
    g.add_node("compute_diffs", node_compute_diffs)
    g.add_node("llm_grade", node_llm_grade)

    g.set_entry_point("compute_diffs")
    g.add_edge("compute_diffs", "llm_grade")
    g.add_edge("llm_grade", END)

    return g.compile()
