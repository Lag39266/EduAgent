"""Settings for the Daily Challenge - everything about it lives here.

MAP - if you want to change something about the daily challenge:
  - Add/remove a language, or change its repo -> DAILY_REPOS
  - A repo's branch                           -> "ref" in DAILY_REPOS (must match GitHub exactly!)
  - Which files in a repo are allowed         -> "file_filter" in DAILY_REPOS
  - Explain-code vs fill-in-the-blank         -> DAILY_TASK_TYPE
  - How "today's file" is chosen              -> todays_pick_index()

How it works, start to finish:
  1. On /daily the student picks a language and clicks "Start today's challenge".
  2. main.py's /api/daily/create looks up that language in DAILY_REPOS and
     builds a challenge from that repo.
  3. The challenge pipeline (graphs/challenge_graph.py) lists the repo's code
     files AND markdown lessons, keeps the ones matching "file_filter", sorts
     them, and starts at position todays_pick_index() (wrapping around).
     If that file is a lesson, it uses one of the ``` code examples inside it.
     If it has no usable code, it tries the next file, and so on.
  4. Because the index only changes once per day, every student who picks
     the same language gets the SAME file all day. The challenge text is
     still written fresh by the AI for each student.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional

# One beginner-friendly repo per language. The language keys must match the
# language values the rest of the app uses (the Create page's dropdown).
#
#   label       - what the student sees in the dropdown
#   repo_url    - the GitHub repo challenges come from
#   ref         - the repo's branch, e.g. "master" or "main". Leave it as ""
#                 to use whatever the repo's default branch is.
#   file_filter - which file paths are allowed (a regex). Anything that doesn't
#                 match is skipped, e.g. translation folders or test files.
DAILY_REPOS: Dict[str, Dict[str, str]] = {
    "python": {
        "label": "Python",
        "repo_url": "https://github.com/Asabeneh/30-Days-Of-Python",
        "ref": "master",
        # The day folders ("02_Day_Variables_builtin_functions", ...) plus the
        # main readme, which is the Day 1 lesson. (?i) = ignore upper/lower case.
        "file_filter": r"(?i)^(\d{2}_Day_|readme\.md$)",
    },
    "javascript": {
        "label": "JavaScript",
        "repo_url": "https://github.com/trekhleb/javascript-algorithms",
        "ref": "master",
        # Algorithms and data structures as real .js files, e.g. in
        # src/algorithms/sorting/... and src/data-structures/linked-list/...
        # The (?!.*__test__) part skips the test files kept in __test__ folders.
        "file_filter": r"^src/(algorithms|data-structures)/(?!.*__test__).*\.js$",
    },
    "java": {
        "label": "Java",
        "repo_url": "https://github.com/Shubh2-0/Basic-Java",
        # Branch not confirmed, so "" = use the repo's default branch.
        "ref": "",
        # Small beginner programs like Greet.java and CGPA.java. Only .java
        # files are allowed (the repo also has compiled .class files).
        "file_filter": r"(?i)\.java$",
    },
    "go": {
        "label": "Go",
        "repo_url": "https://github.com/inancgumus/learngo",
        "ref": "master",
        # Lesson folders are numbered: "01-get-started", "06-variables", ...
        # This keeps .go files inside those, but skips anything in an
        # "exercises" folder (unfinished practice stubs) and _test.go files.
        "file_filter": r"^\d{2}-[^/]+/(?!(?:.*/)?exercises/)(?!.*_test\.go$).*\.go$",
    },
}

DEFAULT_DAILY_LANGUAGE = "python"

# "rewrite" = explain the code, "blank_fill" = complete the missing code.
DAILY_TASK_TYPE = "rewrite"


def daily_settings_for(language: str) -> Optional[Dict[str, str]]:
    """The DAILY_REPOS entry for a language, or None if it isn't offered."""
    key = (language or "").strip().lower()
    if key in DAILY_REPOS:
        return DAILY_REPOS[key]
    else:
        return None


def list_daily_languages() -> List[Dict[str, str]]:
    """What the Daily page's dropdown shows, in the order above."""
    languages: List[Dict[str, str]] = []
    for language, settings in DAILY_REPOS.items():
        repo_name = settings["repo_url"].replace("https://github.com/", "")
        languages.append(
            {
                "language": language,
                "label": settings["label"],
                "repo_name": repo_name,
                "repo_url": settings["repo_url"],
            }
        )
    return languages


def todays_pick_index() -> int:
    """A number that goes up by exactly 1 each day (UTC).

    toordinal() counts days since year 1, so tomorrow is always today + 1.
    The pipeline does `index % number_of_files`, which turns this into
    "file 0, file 1, file 2, ... then back to file 0".
    """
    today = datetime.now(timezone.utc).date()
    return today.toordinal()
