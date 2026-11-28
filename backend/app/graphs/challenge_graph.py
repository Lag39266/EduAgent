from __future__ import annotations

import base64
import json
import re
import traceback
from typing import List, Dict, Any
from urllib.parse import urlparse

from langgraph.graph import StateGraph, END

from app.core.llm import build_chat_model
from app.core.mcp import GitHubMCP
from app.graphs.state import ChallengeState
from app.graphs.prompts import BlankFillArtifact, ChallengeArtifact, ExplainArtifact


def _parse_github_url(repo_url: str) -> tuple[str, str]:
    """
    支持：
    - https://github.com/OWNER/REPO
    - https://github.com/OWNER/REPO.git
    - github.com/OWNER/REPO
    - git@github.com:OWNER/REPO.git
    - OWNER/REPO
    """
    raw = (repo_url or "").strip()
    if not raw:
        raise ValueError("repo_url is required.")

    # 支持简写：OWNER/REPO
    shorthand = re.fullmatch(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)(?:\.git)?/?", raw)
    if shorthand:
        owner, repo = shorthand.group(1), shorthand.group(2)
        return owner, repo.removesuffix(".git")

    # 支持无 schema 的 github.com 链接
    if raw.startswith("github.com/") or raw.startswith("www.github.com/"):
        raw = f"https://{raw}"

    # 支持 SSH clone 格式：git@github.com:OWNER/REPO(.git)
    if raw.startswith("git@github.com:"):
        raw = "ssh://" + raw.replace(":", "/", 1)

    u = urlparse(raw)
    host = u.netloc.lower()
    if host == "git@github.com":
        host = "github.com"
    if host not in ("github.com", "www.github.com"):
        raise ValueError("Only github.com URLs are supported in this MVP.")

    parts = [p for p in u.path.split("/") if p]
    if len(parts) < 2:
        raise ValueError("Invalid GitHub repo URL.")
    owner, repo = parts[0], parts[1]
    repo = repo.removesuffix(".git")
    if not owner or not repo:
        raise ValueError("Invalid GitHub repo URL.")
    return owner, repo


async def node_parse_repo(state: ChallengeState) -> ChallengeState:
    try:
        owner, repo = _parse_github_url(state["repo_url"])
        state["owner"] = owner
        state["repo"] = repo
        state.setdefault("ref", "main")
        state.setdefault("language", "python")
        task_type = (state.get("task_type") or "rewrite").strip().lower()
        if task_type not in ("rewrite", "blank_fill"):
            raise ValueError("task_type must be one of: rewrite, blank_fill")
        state["task_type"] = task_type
        return state
    except Exception as e:
        state["error"] = str(e)
        return state


def _language_extensions(language: str) -> List[str]:
    return {
        "python": [".py"],
        "javascript": [".js", ".ts", ".jsx", ".tsx"],
        "java": [".java"],
        "cpp": [".cpp", ".cc", ".cxx", ".h", ".hpp"],
        "go": [".go"],
    }.get(language.lower(), [".py"])


# =====================================================================
# Code inside markdown lessons
#
# Many learning repos (e.g. 30-Days-Of-Python, the in28minutes Java course)
# keep most of their code INSIDE markdown lessons, in ``` fenced blocks,
# rather than in .py/.java files. These helpers let a challenge be built
# from one of those code examples when that's where the code lives.
# =====================================================================

MARKDOWN_EXTENSIONS = [".md", ".markdown"]

# The words a markdown fence can use for each language, e.g. ```py or ```python.
_FENCE_TAGS: Dict[str, List[str]] = {
    "python": ["python", "py", "python3"],
    "javascript": ["javascript", "js", "jsx", "node"],
    "java": ["java"],
    "go": ["go", "golang"],
    "cpp": ["cpp", "c++", "cc"],
}

# Matches one fenced block: the opening ``` (or ~~~) plus its language word,
# the code, and a closing fence of the same kind.
_FENCED_BLOCK = re.compile(
    r"^[ \t]*(`{3,}|~{3,})[ \t]*([^\s`]*)[^\n]*\n(.*?)^[ \t]*\1[ \t]*$",
    re.MULTILINE | re.DOTALL,
)

# A code example must have at least this many non-blank lines to be worth a
# challenge, and at most this many lines so it stays one bite-sized exercise.
_MIN_EXAMPLE_LINES = 3
_MAX_EXAMPLE_LINES = 40

# How many files to try, in order, before giving up (e.g. if the first
# markdown file picked turns out to have no code examples in it).
_MAX_FILE_ATTEMPTS = 6


def _ref_argument(state: ChallengeState, key: str) -> Dict[str, str]:
    """The branch to send to GitHub, as {key: branch}.

    If no branch was given (an empty "ref"), this returns {} so the branch is
    left out of the request entirely - GitHub then uses the repo's own
    default branch, whatever it's called ("main", "master", ...).
    """
    ref = str(state.get("ref") or "").strip()
    if ref:
        return {key: ref}
    else:
        return {}


def _is_markdown_path(path: str) -> bool:
    lowered = path.lower()
    for ext in MARKDOWN_EXTENSIONS:
        if lowered.endswith(ext):
            return True
    return False


def _clean_shell_transcript(lines: List[str]) -> tuple[List[str], bool]:
    """Turn an interactive-shell transcript into plain code.

    Lessons often show code typed into a shell, like:
        >>> x = 5          (Python)      jshell> int x = 5;   (Java)
        >>> x * 2                        $1 ==> 5
        10
    The prompt lines are kept (minus the prompt) and the output lines are
    dropped. Returns (lines, was_a_transcript).
    """
    has_prompt = False
    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith(">>>") or stripped.startswith("jshell>"):
            has_prompt = True
            break
    if not has_prompt:
        return lines, False

    cleaned: List[str] = []
    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith(">>>"):
            cleaned.append(stripped[3:].removeprefix(" "))
        elif stripped.startswith("jshell>"):
            cleaned.append(stripped[len("jshell>"):].removeprefix(" "))
        elif stripped.startswith("...>"):
            cleaned.append(stripped[4:].removeprefix(" "))
        elif stripped.startswith("..."):
            cleaned.append(stripped[3:].removeprefix(" "))
        # Anything else is the shell's output - not code, so it's skipped.
    return cleaned, True


def _extract_code_blocks(markdown: str, language: str) -> List[str]:
    """Return the usable code examples for `language` in a markdown file.

    Plain code examples come first; cleaned-up shell transcripts come after
    them, so they're only used when a lesson has nothing better.
    """
    tags = _FENCE_TAGS.get(language.lower(), [language.lower()])
    plain_examples: List[str] = []
    transcript_examples: List[str] = []

    text = markdown.replace("\r\n", "\n")
    for match in _FENCED_BLOCK.finditer(text):
        tag = match.group(2).strip().lower()
        if tag not in tags:
            continue

        lines, was_transcript = _clean_shell_transcript(match.group(3).split("\n"))

        # Trim blank lines from the start and end.
        while lines and not lines[0].strip():
            lines.pop(0)
        while lines and not lines[-1].strip():
            lines.pop()

        non_blank_count = len([line for line in lines if line.strip()])
        if non_blank_count < _MIN_EXAMPLE_LINES:
            continue
        if len(lines) > _MAX_EXAMPLE_LINES:
            continue

        code = "\n".join(lines) + "\n"
        if was_transcript:
            transcript_examples.append(code)
        else:
            plain_examples.append(code)

    return plain_examples + transcript_examples


def _pick_code_block_index(blocks: List[str], pick_index: int | None) -> int:
    """Daily challenge: rotate through a file's examples day by day.
    Normal challenge: just use the first (best) example."""
    if pick_index is None:
        return 0
    return pick_index % len(blocks)


def _pick_paths_from_tree(
    tree: Any,
    language: str,
    max_files: int = 1,
    extensions: List[str] | None = None,
) -> List[str]:
    """
    Pull file paths out of a get_repository_tree result. The shape of that
    result varies between MCP versions, so this is deliberately forgiving.

    By default it returns code files for `language`; pass `extensions`
    (e.g. MARKDOWN_EXTENSIONS) to look for other kinds of file instead.
    """
    if extensions is None:
        exts = _language_extensions(language)
    else:
        exts = extensions

    # Usual shape: {"tree": [{"path": "...", "type": "blob"}, ...]}
    candidates: List[str] = []
    if isinstance(tree, dict):
        items = tree.get("tree") or tree.get("items") or tree.get("data") or []
        if isinstance(items, list):
            for it in items:
                if not isinstance(it, dict):
                    continue
                p = it.get("path") or it.get("name")
                t = it.get("type") or it.get("kind")
                if not p:
                    continue
                if t and str(t).lower() not in ("blob", "file"):
                    continue
                if any(p.lower().endswith(ext) for ext in exts):
                    # Skip virtual environments / dependency / build folders.
                    if re.search(r"(^|/)(venv|node_modules|dist|build|\.git)/", p):
                        continue
                    candidates.append(p)

    # No usable tree -> no candidates.
    return candidates[:]


def _extract_json_from_mcp_payload(payload: Any) -> Any | None:
    """Decode JSON embedded in MCP text-content wrapper objects."""
    if isinstance(payload, str):
        try:
            return json.loads(payload)
        except Exception:
            return None

    if isinstance(payload, (list, tuple)):
        for item in payload:
            decoded = _extract_json_from_mcp_payload(item)
            if decoded is not None:
                return decoded
        return None

    if not isinstance(payload, dict):
        return None

    text = payload.get("text")
    if isinstance(text, str):
        decoded = _extract_json_from_mcp_payload(text)
        if decoded is not None:
            return decoded

    for key in ("content", "data", "result", "payload", "output"):
        decoded = _extract_json_from_mcp_payload(payload.get(key))
        if decoded is not None:
            return decoded
    return None


def _directory_entries(payload: Any) -> List[Dict[str, Any]]:
    decoded = _extract_json_from_mcp_payload(payload)
    if isinstance(decoded, dict):
        decoded = decoded.get("items") or decoded.get("entries") or decoded.get("data") or []
    if not isinstance(decoded, list):
        return []
    return [item for item in decoded if isinstance(item, dict)]


async def _pick_paths_from_directory_listing(
    state: ChallengeState,
    github: GitHubMCP,
    *,
    max_files: int = 1,
    max_directories: int = 24,
    max_depth: int = 4,
    extra_exts: List[str] | None = None,
) -> List[str]:
    """Breadth-first fallback for MCP servers without get_repository_tree.

    extra_exts adds more file types to look for, e.g. MARKDOWN_EXTENSIONS.
    """
    tool = github.tool("get_file_contents")
    exts = list(_language_extensions(state.get("language", "python")))
    if extra_exts:
        exts = exts + list(extra_exts)
    queue: List[tuple[str, int]] = [("/", 0)]
    candidates: List[str] = []
    scanned = 0

    while queue and scanned < max_directories and len(candidates) < max_files:
        directory, depth = queue.pop(0)
        scanned += 1
        result = await tool.ainvoke(
            {
                "owner": state["owner"],
                "repo": state["repo"],
                "path": directory,
                **_ref_argument(state, "ref"),
                "fields": ["type", "name", "path", "size"],
            }
        )

        child_directories: List[str] = []
        for item in _directory_entries(result):
            path = str(item.get("path") or item.get("name") or "").strip()
            item_type = str(item.get("type") or "").lower()
            if not path:
                continue
            if item_type in ("file", "blob") and any(path.lower().endswith(ext) for ext in exts):
                if not re.search(r"(^|/)(__pycache__|node_modules|dist|build|venv|\.venv|\.git)(/|$)", path):
                    candidates.append(path)
                    if len(candidates) >= max_files:
                        break
            elif item_type in ("dir", "tree") and depth < max_depth:
                if not re.search(r"(^|/)(\.[^/]+|__pycache__|node_modules|dist|build|venv|\.venv|\.git)(/|$)", path):
                    child_directories.append(path)

        queue.extend((path, depth + 1) for path in child_directories)

    return candidates


def _normalize_requested_paths(paths: List[str], *, max_files: int) -> List[str]:
    normalized: List[str] = []
    seen: set[str] = set()
    for raw in paths:
        path = raw.strip()
        if not path or path in seen:
            continue
        seen.add(path)
        normalized.append(path)
        if len(normalized) >= max_files:
            break
    return normalized


def _extract_text_from_file_payload(res: Any) -> str | None:
    def decode_content(value: Any, encoding: Any) -> str | None:
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        if not isinstance(value, str):
            return None

        if isinstance(encoding, str) and encoding.lower() == "base64":
            try:
                decoded = base64.b64decode(value, validate=False)
                return decoded.decode("utf-8", errors="replace")
            except Exception:
                return None
        return value

    if isinstance(res, bytes):
        return res.decode("utf-8", errors="replace")

    if isinstance(res, str):
        return res

    if isinstance(res, (list, tuple)):
        for item in res:
            decoded = _extract_text_from_file_payload(item)
            if decoded is not None:
                return decoded
        return None

    if not isinstance(res, dict):
        return None

    for key in ("content", "text", "raw"):
        value = res.get(key)
        decoded = decode_content(value, res.get("encoding"))
        if decoded is not None:
            return decoded
        nested = _extract_text_from_file_payload(value)
        if nested is not None:
            return nested

    for key in ("item", "items", "data", "result", "payload", "output"):
        nested = _extract_text_from_file_payload(res.get(key))
        if nested is not None:
            return nested
    return None


def _payload_shape(res: Any) -> str:
    if isinstance(res, dict):
        keys = list(res.keys())[:8]
        suffix = ", ..." if len(res.keys()) > 8 else ""
        return f"dict(keys={keys}{suffix})"
    if isinstance(res, list):
        return f"list(len={len(res)})"
    if isinstance(res, tuple):
        return f"tuple(len={len(res)})"
    return type(res).__name__


def _choose_daily_candidate(candidates: List[str], state: ChallengeState) -> List[str]:
    """Daily Challenge only: put the candidates in "today's" order.

    If state has no pick_index (a normal Create-page challenge), the
    candidates are returned unchanged, so normal behaviour is untouched.

    Otherwise:
      1. Keep only paths matching candidate_filter (e.g. day folders), if
         any match. If none match, fall back to all candidates.
      2. Sort the paths, so the order is the same no matter what order
         GitHub returned them in.
      3. Start the list at position pick_index (wrapping around with %),
         and put the rest after it in order. The first one is today's
         file; the rest are backups if today's file has no usable code.
         pick_index goes up by 1 every day, so this walks through the
         files one per day and loops back to the start when it runs out.
    """
    pick_index = state.get("pick_index")
    if pick_index is None:
        return candidates

    allowed = candidates
    candidate_filter = state.get("candidate_filter")
    if candidate_filter:
        matching = [path for path in candidates if re.search(candidate_filter, path)]
        if matching:
            allowed = matching

    if not allowed:
        return []

    sorted_paths = sorted(allowed)
    start = pick_index % len(sorted_paths)
    return sorted_paths[start:] + sorted_paths[:start]


def _readme_first(markdown_paths: List[str]) -> List[str]:
    """README files usually hold a repo's main examples, so try them first
    (shallowest README first), then the other markdown files."""

    def sort_key(path: str) -> tuple[int, int, str]:
        file_name = path.lower().rsplit("/", 1)[-1]
        if file_name.startswith("readme"):
            is_readme = 0
        else:
            is_readme = 1
        return (is_readme, path.count("/"), path)

    return sorted(markdown_paths, key=sort_key)


def _order_candidates(
    code_paths: List[str],
    markdown_paths: List[str],
    state: ChallengeState,
) -> List[str]:
    """Decide which files may be used, best first.

    - Daily Challenge: code files AND markdown lessons are both allowed, since
      learning repos often keep their code inside the lessons.
    - Normal challenge: code files if the repo has any; markdown lessons only
      if it has no code files at all.
    """
    markdown_paths = _readme_first(markdown_paths)
    if state.get("pick_index") is not None:
        candidates = code_paths + markdown_paths
    elif code_paths:
        candidates = code_paths
    else:
        candidates = markdown_paths
    return _choose_daily_candidate(candidates, state)


def _set_target_and_backups(state: ChallengeState, ordered_paths: List[str]) -> None:
    """First path = the file to use. The next few = backups, tried in order
    by node_fetch_files if the first one turns out to have no usable code."""
    state["target_paths"] = ordered_paths[:1]
    state["fallback_paths"] = ordered_paths[1:_MAX_FILE_ATTEMPTS]


async def node_select_files(state: ChallengeState, github: GitHubMCP) -> ChallengeState:
    if state.get("error"):
        return state

    requested = _normalize_requested_paths(state.get("requested_paths") or [], max_files=1)
    if requested:
        # The student named an exact file, so no backups - use that or fail.
        state["target_paths"] = requested
        state["fallback_paths"] = []
        return state

    is_daily = state.get("pick_index") is not None
    language = state.get("language", "python")

    # 1) get_repository_tree
    try:
        tool = github.tool("get_repository_tree")
        tree = await tool.ainvoke(
            {
                "owner": state["owner"],
                "repo": state["repo"],
                "recursive": True,
                "path_filter": "",
                **_ref_argument(state, "tree_sha"),
            }
        )
        code_paths = _pick_paths_from_tree(tree, language)
        markdown_paths = _pick_paths_from_tree(tree, language, extensions=MARKDOWN_EXTENSIONS)
        ordered = _order_candidates(code_paths, markdown_paths, state)
        if ordered:
            _set_target_and_backups(state, ordered)
            return state
    except Exception:
        pass

    # 2) Some hosted MCP configurations expose directory listing but not tree traversal.
    try:
        # The daily challenge needs to see many files to rotate through them.
        if is_daily:
            listing_limit = 80
        else:
            listing_limit = 20
        listed = await _pick_paths_from_directory_listing(
            state, github, max_files=listing_limit, extra_exts=MARKDOWN_EXTENSIONS
        )
        code_paths = [path for path in listed if not _is_markdown_path(path)]
        markdown_paths = [path for path in listed if _is_markdown_path(path)]
        ordered = _order_candidates(code_paths, markdown_paths, state)
        if ordered:
            _set_target_and_backups(state, ordered)
            return state
    except Exception:
        pass

    # 3) Last resort: GitHub code search.
    try:
        tool = github.tool("search_code")
        lang = state.get("language", "python").lower()
        query = f"repo:{state['owner']}/{state['repo']} language:{lang}"
        res = await tool.ainvoke({"query": query, "perPage": 5, "page": 1})
        # Usual shape: {"items": [{"path": "..."}]}
        paths: List[str] = []
        decoded = _extract_json_from_mcp_payload(res)
        if isinstance(decoded, dict):
            items = decoded.get("items") or decoded.get("results") or []
            if isinstance(items, list):
                for it in items:
                    if isinstance(it, dict) and it.get("path"):
                        paths.append(it["path"])
        paths = _choose_daily_candidate(paths, state)
        if paths:
            _set_target_and_backups(state, paths)
            return state
    except Exception as e:
        state["error"] = f"Failed to select files: {e}"
        return state

    state["error"] = "No suitable code files or code examples found in the repository."
    return state


def _text_blocks(res: Any) -> List[str]:
    """Flatten a get_file_contents result into a list of plain strings.

    The MCP adapter returns a LIST of blocks like {"type": "text", "text": ...}.
    Older/other versions might return a plain string or a dict, so those are
    handled too.
    """
    blocks: List[str] = []
    if isinstance(res, str):
        blocks.append(res)
    elif isinstance(res, (list, tuple)):
        for item in res:
            if isinstance(item, str):
                blocks.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                blocks.append(item["text"])
            else:
                decoded = _extract_text_from_file_payload(item)
                if decoded is not None:
                    blocks.append(decoded)
    else:
        decoded = _extract_text_from_file_payload(res)
        if decoded is not None:
            blocks.append(decoded)
    return blocks


def _file_text_from_mcp_result(res: Any, path: str) -> tuple[str | None, str | None]:
    """Pull the REAL file contents out of GitHub's reply.

    Returns (file_text, None) on success, or (None, friendly_error) on failure.

    Why this exists: GitHub's get_file_contents replies with TWO blocks:
      1. a receipt:  "successfully downloaded text file (SHA: ...)"
      2. the actual file contents
    The old code just took the first block, so challenges were built from
    the receipt instead of the code. GitHub also sometimes replies with an
    error message or a folder listing as normal text instead of failing, and
    the old code turned those into challenges too.
    """
    blocks = _text_blocks(res)

    # 1) GitHub said it couldn't find the file -> stop with a clear message.
    for block in blocks:
        lowered = block.lower()
        if "failed to get file contents" in lowered or "does not exist in the repository" in lowered:
            return None, (
                f"Could not read file: {path}. GitHub couldn't find it. "
                "Check the branch name (some repos use 'master' instead of 'main') "
                "and that the path is a file inside the repo, "
                "e.g. '01_Day_Introduction/helloworld.py' (don't include the repo name)."
            )

    # 2) Drop the receipt line(s) - they're not part of the file.
    real_blocks = [
        block for block in blocks
        if not block.strip().lower().startswith("successfully downloaded")
    ]
    if not real_blocks:
        return None, (
            f"Could not read file: {path}. GitHub replied, but without the file's contents."
        )

    file_text = real_blocks[-1]

    # 3) A folder comes back as a JSON list of its entries, not as code.
    stripped = file_text.strip()
    if stripped.startswith("["):
        try:
            if isinstance(json.loads(stripped), list):
                return None, (
                    f"Could not read file: {path}. That's a folder, not a file. "
                    "Pick a file inside it (e.g. one ending in .py), or leave Target file empty."
                )
        except Exception:
            pass

    return file_text, None


async def node_fetch_files(state: ChallengeState, github: GitHubMCP) -> ChallengeState:
    if state.get("error"):
        return state

    try:
        tool = github.tool("get_file_contents")
    except Exception as e:
        state["error"] = f"Failed to initialize file content tool: {e}"
        return state

    language = _state_language(state)

    # Today's/first file, then the backups picked by node_select_files.
    attempts = list(state.get("target_paths", [])[:1]) + list(state.get("fallback_paths") or [])
    last_problem = "No file was selected from the repository."

    for path in attempts:
        try:
            res = await tool.ainvoke(
                {
                    "owner": state["owner"],
                    "repo": state["repo"],
                    "path": path,
                    **_ref_argument(state, "ref"),
                }
            )
        except Exception as e:
            last_problem = f"Failed to fetch file '{path}': {e}"
            continue

        content, problem = _file_text_from_mcp_result(res, path)
        if problem is not None:
            last_problem = problem
            continue
        if content is None:
            last_problem = (
                f"Could not read file: {path}. "
                f"Unexpected get_file_contents payload: {_payload_shape(res)}"
            )
            continue

        if _is_markdown_path(path):
            # A lesson, not a code file: use one of the code examples inside it.
            examples = _extract_code_blocks(content, language)
            if not examples:
                last_problem = (
                    f"Could not read file: {path}. It has no {language} code examples "
                    f"of {_MIN_EXAMPLE_LINES}-{_MAX_EXAMPLE_LINES} lines to make a challenge from."
                )
                continue
            example_index = _pick_code_block_index(examples, state.get("pick_index"))
            # This label is what the student sees as the file name.
            label = f"{path} (code example {example_index + 1})"
            state["target_paths"] = [label]
            state["files"] = {label: examples[example_index]}
            return state

        state["target_paths"] = [path]
        state["files"] = {path: content}
        return state

    state["error"] = last_problem
    return state


def _single_target_path(state: ChallengeState) -> str:
    paths = state.get("target_paths") or []
    if paths:
        return paths[0]
    return "challenge_file"


def _state_language(state: ChallengeState) -> str:
    language = str(state.get("language", "python")).strip()
    return language or "python"


def _comment_prefix_for_language(language: str) -> str:
    return "#" if language.lower() == "python" else "//"


def _with_line_numbers(content: str) -> str:
    lines = content.splitlines()
    if not lines:
        return "1| "
    width = len(str(len(lines)))
    return "\n".join(f"{idx:>{width}}| {line}" for idx, line in enumerate(lines, start=1))


def _normalize_line_range(
    *,
    total_lines: int,
    start_line: int,
    end_line: int,
    min_span: int,
    max_span: int,
) -> tuple[int, int]:
    if total_lines <= 0:
        raise ValueError("Target file is empty and cannot be annotated.")

    start = int(start_line)
    end = int(end_line)
    if start > end:
        start, end = end, start

    start = max(1, min(start, total_lines))
    end = max(1, min(end, total_lines))

    effective_min = max(1, min(min_span, total_lines))
    effective_max = max(effective_min, min(max_span, total_lines))

    span = end - start + 1
    if span > effective_max:
        end = start + effective_max - 1
        if end > total_lines:
            end = total_lines
            start = max(1, end - effective_max + 1)

    span = end - start + 1
    if span < effective_min:
        end = min(total_lines, start + effective_min - 1)
        span = end - start + 1
        if span < effective_min:
            start = max(1, end - effective_min + 1)

    return start, end


def _split_lines(content: str) -> tuple[List[str], bool]:
    return content.splitlines(), content.endswith("\n")


def _join_lines(lines: List[str], has_trailing_newline: bool) -> str:
    text = "\n".join(lines)
    if has_trailing_newline:
        text += "\n"
    return text


def _leading_indent(line: str) -> str:
    match = re.match(r"\s*", line)
    return match.group(0) if match else ""


def _target_file_content(state: ChallengeState) -> tuple[str, str]:
    path = _single_target_path(state)
    files = state.get("files", {})
    content = files.get(path)
    if not isinstance(content, str):
        raise ValueError(f"Target file '{path}' is missing from fetched source files.")
    return path, content


def _build_transform_prompt(state: ChallengeState) -> str:
    lang = _state_language(state)
    task_type = state.get("task_type", "rewrite")
    files = state.get("files", {})

    # The AI's instructions. Everything here is aimed at BEGINNERS: pick code
    # that does one clear thing, and never make it harder to read.
    parts = [
        "You are a friendly tutor making a short practice exercise for someone who is new to programming.",
        "Pick one small piece of the ORIGINAL source file that a beginner could understand.",
        "Prefer code that does one clear thing: a loop, an if/else, a function call, or a calculation.",
        "Avoid picking blank lines, comment-only lines, import lines, or long text strings.",
        "Use 1-based inclusive line numbers.",
        "Line numbers must reference the original code shown below.",
    ]

    if task_type == "rewrite":
        parts += [
            "",
            "Task type: rewrite (code comprehension)",
            "Goals:",
            "1) Select exactly one key code snippet (3-8 lines).",
            "2) Rewrite only that snippet so it behaves exactly the same.",
            "   Keep it as easy to read as the original, or easier: clear variable names,",
            "   simple steps, no clever tricks, and nothing more advanced than the original uses.",
            "3) Return start_line/end_line for the selected original range and rewritten_snippet.",
            "",
            "Output format:",
            "- Return one JSON object matching ExplainArtifact.",
            '- Keys: {"start_line": int, "end_line": int, "rewritten_snippet": str}',
        ]
    else:
        parts += [
            "",
            "Task type: blank_fill (logic completion)",
            "Goals:",
            "1) Select exactly one key code snippet (1-5 lines) to blank out.",
            "   Choose lines a beginner could work out from the code around them.",
            "2) Return start_line/end_line for that range.",
            "3) Write a hint: ONE short sentence (under 20 words) in plain English",
            "   saying WHAT the missing lines should do, so the student knows what to write.",
            "   Do NOT put any code, function names, or the exact answer in the hint.",
            "   (Example of the STYLE only - write your own for this code:",
            '    good: "Add up all the numbers in the list and show the total."',
            '    bad:  "Use sum(numbers) and print it.")',
            "",
            "Output format:",
            "- Return one JSON object matching BlankFillArtifact.",
            '- Keys: {"start_line": int, "end_line": int, "hint": str}',
        ]

    parts += [
        "",
        f"Language: {lang}",
        f"Repository: {state['owner']}/{state['repo']} @ {state.get('ref') or 'default branch'}",
        "",
        "Original code (with line numbers):",
    ]

    for path, content in files.items():
        numbered = _with_line_numbers(content)
        parts += [f"\n---\nFILE: {path}\n```{lang}\n{numbered}\n```\n"]

    return "\n".join(parts)


def _annotate_rewrite_file(
    *,
    original_content: str,
    start_line: int,
    end_line: int,
    rewritten_snippet: str,
    comment_prefix: str,
    focus_id: str,
) -> str:
    lines, has_trailing_newline = _split_lines(original_content)
    indent = _leading_indent(lines[start_line - 1])

    rewritten = (rewritten_snippet or "").strip("\n")
    

    lines_slice = (
        rewritten.splitlines() if rewritten else lines[start_line - 1 : end_line])
    
    replacement_lines = [f"{indent}{line}" for line in lines_slice]
    block = [
        f"{indent}{comment_prefix} EXPLAIN_TARGET_START:{focus_id}",
        *replacement_lines,
        f"{indent}{comment_prefix} EXPLAIN_TARGET_END:{focus_id}",
    ]


    new_lines = lines[: start_line - 1] + block + lines[end_line:]
    return _join_lines(new_lines, has_trailing_newline)


def _annotate_blank_fill_file(
    *,
    original_content: str,
    start_line: int,
    end_line: int,
    comment_prefix: str,
    blank_id: str,
) -> str:
    lines, has_trailing_newline = _split_lines(original_content)
    indent = _leading_indent(lines[start_line - 1])

    block = [
        f"{indent}{comment_prefix} BLANK_START:{blank_id}",
        f"{indent}{comment_prefix} BLANK:{blank_id}",
        f"{indent}{comment_prefix} BLANK_END:{blank_id}",
    ]

    new_lines = lines[: start_line - 1] + block + lines[end_line:]
    return _join_lines(new_lines, has_trailing_newline)


def _default_student_instructions(task_type: str) -> str:
    """The "Brief" the student sees on the Solve page.

    This is fixed text, NOT written by the AI - edit it here to change what
    every challenge says. It's shown as plain text, so use normal line
    breaks (\\n) rather than markdown like **bold**.
    """
    if task_type == "blank_fill":
        return (
            "Fill in the missing code.\n\n"
            "Some lines were taken out of the code. The gap is marked \"Missing code\". "
            "Write the code that should go there so the program works again.\n\n"
            "Tips:\n"
            "1. Read the code just above and below the blank to see what it needs to do.\n"
            "2. Type only the missing lines in the answer box.\n"
            "3. Keep the same indentation (the spaces at the start of each line) "
            "as the code around it."
        )
    return (
        "Explain this code in your own words.\n\n"
        "The part to explain is highlighted in the code, under the "
        "\"Explain this part\" label.\n\n"
        "Try to answer:\n"
        "1. What does this code do?\n"
        "2. How does it work, step by step?\n"
        "3. Why might someone write it this way?\n\n"
        "Everyday words are fine. You don't need technical terms."
    )


def _build_rewrite_payload(state: ChallengeState, artifact: ExplainArtifact) -> Dict[str, Any]:
    path, original_content = _target_file_content(state)
    start_line, end_line = _normalize_line_range(
        total_lines=len(original_content.splitlines()),
        start_line=artifact.start_line,
        end_line=artifact.end_line,
        min_span=2,
        max_span=8,
    )
    language = _state_language(state)
    comment_prefix = _comment_prefix_for_language(language)
    focus_id = "focus_1"
    changed_file = _annotate_rewrite_file(
        original_content=original_content,
        start_line=start_line,
        end_line=end_line,
        rewritten_snippet=artifact.rewritten_snippet,
        comment_prefix=comment_prefix,
        focus_id=focus_id,
    )
    location_hint = f"{path}:{start_line}-{end_line}"

    return {
        "task_type": "rewrite",
        "title": f"Explain the code: {path}",
        "language": language,
        "student_instructions_md": _default_student_instructions("rewrite"),
        "files": {path: changed_file},
        "edits": [
            {
                "type": "comment_rewrite",
                "description": "Explain what the highlighted code does and how it works.",
                "location_hint": location_hint,
                "start_line": start_line,
                "end_line": end_line,
            }
        ],
        "blanks": [],
        "answer_key": {
            "focus_id": focus_id,
            "start_line": start_line,
            "end_line": end_line,
        },
    }


def _split_code_and_comment(line: str, comment_prefix: str) -> tuple[str, str]:
    """Split 'print(1)  # one' into ('print(1)', 'one'). Simple on purpose:
    it doesn't understand comment signs inside strings, which is fine for hints."""
    index = line.find(comment_prefix)
    if index < 0:
        return line.strip(), ""
    return line[:index].strip(), line[index + len(comment_prefix):].strip()


def _make_blank_hint(
    ai_hint: str,
    removed_lines: List[str],
    lines_before: List[str],
    comment_prefix: str,
) -> str:
    """The hint shown next to the "Missing code" gap.

    Tries, in order:
      1. The AI's hint - unless it gives the answer away (contains one of
         the removed lines of code) or is too long to be a hint.
      2. The comments that were on the removed lines, e.g. "Int, Float".
      3. A comment line just above the gap, e.g. "# Checking data types".
      4. A general nudge.
    """
    hint = " ".join((ai_hint or "").split())  # tidy up extra spaces/newlines

    if hint:
        for line in removed_lines:
            code_part, _ = _split_code_and_comment(line, comment_prefix)
            if len(code_part) >= 4 and code_part in hint:
                hint = ""  # the AI leaked the answer - don't use it
                break
    if len(hint) > 200:
        hint = ""
    if hint:
        return hint

    comments: List[str] = []
    for line in removed_lines:
        _, comment = _split_code_and_comment(line, comment_prefix)
        if comment and comment not in comments:
            comments.append(comment)
    if comments:
        return "The missing lines are about: " + ", ".join(comments[:6]) + "."

    # Look a few lines up for a comment, but stop at the first line of real
    # code - a comment further up probably describes something else.
    for line in reversed(lines_before[-4:]):
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(comment_prefix):
            comment = stripped[len(comment_prefix):].strip()
            if comment:
                return f'Look at the comment just above the gap: "{comment}".'
        else:
            break

    return "Read the code just before the gap. The missing lines carry on from it."


def _build_blank_fill_payload(state: ChallengeState, artifact: BlankFillArtifact) -> Dict[str, Any]:
    path, original_content = _target_file_content(state)
    start_line, end_line = _normalize_line_range(
        total_lines=len(original_content.splitlines()),
        start_line=artifact.start_line,
        end_line=artifact.end_line,
        min_span=1,
        max_span=5,
    )
    language = _state_language(state)
    blank_id = "blank_1"
    comment_prefix = _comment_prefix_for_language(language)

    original_lines = original_content.splitlines()
    hint = _make_blank_hint(
        getattr(artifact, "hint", ""),
        removed_lines=original_lines[start_line - 1 : end_line],
        lines_before=original_lines[: start_line - 1],
        comment_prefix=comment_prefix,
    )
    changed_file = _annotate_blank_fill_file(
        original_content=original_content,
        start_line=start_line,
        end_line=end_line,
        comment_prefix=comment_prefix,
        blank_id=blank_id,
    )
    location_hint = f"{path}:{start_line}-{end_line}"

    return {
        "task_type": "blank_fill",
        "title": f"Fill in the missing code: {path}",
        "language": language,
        "student_instructions_md": _default_student_instructions("blank_fill") + f"\n\nHint: {hint}",
        "files": {path: changed_file},
        "edits": [
            {
                "type": "blank_logic",
                "description": "Write the missing code where the BLANK marker is.",
                "location_hint": location_hint,
                "start_line": start_line,
                "end_line": end_line,
            }
        ],
        "blanks": [
            {
                "blank_id": blank_id,
                "file_path": path,
                # Shown in the "Missing code" gap on the Solve page (code-view.js).
                "hint": hint,
                "expected_behavior": "Once filled in, the program should work the same as the original.",
                "start_line": start_line,
                "end_line": end_line,
            }
        ],
        "answer_key": {
            "blank_id": blank_id,
            "start_line": start_line,
            "end_line": end_line,
        },
    }


async def node_generate_challenge(state: ChallengeState) -> ChallengeState:
    if state.get("error"):
        return state

    try:
        prompt = _build_transform_prompt(state)
        task_type = state.get("task_type", "rewrite")
        if task_type == "rewrite":
            llm = build_chat_model(temperature=0.2).with_structured_output(ExplainArtifact)
            artifact: ExplainArtifact = await llm.ainvoke(prompt)
            state["challenge"] = _build_rewrite_payload(state, artifact)
        elif task_type == "blank_fill":
            llm = build_chat_model(temperature=0.2).with_structured_output(BlankFillArtifact)
            artifact: BlankFillArtifact = await llm.ainvoke(prompt)
            state["challenge"] = _build_blank_fill_payload(state, artifact)
        else:
            state["error"] = "task_type must be one of: rewrite, blank_fill"
            return state
    except ValueError as e:
        state["error"] = str(e)
    except Exception as e:
        err_type = type(e).__name__
        tail = traceback.format_exc(limit=2).strip().replace("\n", " | ")
        state["error"] = f"Failed to generate challenge artifact: [{err_type}] {e}; trace={tail}"
    return state


def build_challenge_graph(github: GitHubMCP):
    g = StateGraph(ChallengeState)

    async def select_files_node(state: ChallengeState) -> ChallengeState:
        return await node_select_files(state, github)

    async def fetch_files_node(state: ChallengeState) -> ChallengeState:
        return await node_fetch_files(state, github)

    g.add_node("parse_repo", node_parse_repo)
    g.add_node("select_files", select_files_node)
    g.add_node("fetch_files", fetch_files_node)
    g.add_node("generate_challenge", node_generate_challenge)

    g.set_entry_point("parse_repo")
    g.add_edge("parse_repo", "select_files")
    g.add_edge("select_files", "fetch_files")
    g.add_edge("fetch_files", "generate_challenge")
    g.add_edge("generate_challenge", END)

    return g.compile()
