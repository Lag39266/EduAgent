# EduAgent

**Practise coding on real GitHub code, with AI-built challenges and beginner-friendly feedback.**

EduAgent turns code from a GitHub repository into short practice challenges. Students either *explain* a highlighted piece of code in their own words, or *fill in* code that has been taken out. A local AI model builds each challenge and grades the answer, and a gamification layer (XP, levels, streaks, badges and a leaderboard) encourages students to come back every day.

It runs entirely on your own machine: the AI model is served locally by [Ollama](https://ollama.com), and GitHub is read through the GitHub MCP server in read-only mode.

---

## Features

### Learn
- **Build**: paste any GitHub repo and get a challenge from one of its files. If a repo keeps its code inside markdown lessons (in ` ``` ` blocks) instead of code files, EduAgent pulls a code example out of a lesson instead.
- **Practice (Daily Challenge)**: pick a language (Python, JavaScript, Java or Go) and get today's challenge from a beginner repo for that language. Everyone who picks the same language gets the same file that day, and the file changes every day.

### Two kinds of challenge
- **Explain the code**: the part to explain is highlighted, with simple guiding questions ("What does this code do? How does it work, step by step?").
- **Fill in the missing code**: a few lines are removed and shown as a *Missing code* gap, with a hint about what the code should do. The hint is checked so it never gives the answer away.

### Progress
- **XP and levels**: earn XP for every graded answer and level up every 100 XP, with a progress bar on the Practice and Profile pages.
- **Streaks and a daily bonus**: submitting on consecutive days builds a streak, and your first submission each day earns a +15 XP bonus.
- **10 badges**: for example *First Challenge*, *Week Warrior* (7-day streak), *Veteran* (10 submissions) and *Perfectionist* (three perfect scores).
- **Leaderboard**: students ranked by XP, each shown with an optional display name and their level.
- **Profile**: your stats, the full badge collection (locked badges greyed out) and your submission history.

### Beginner-friendly by design
- The AI is told to act as a patient tutor, pick short code that does one clear thing, and explain feedback in plain English.
- The grader doesn't take marks off for missing technical terms.
- On the Solve page, the internal marker lines are hidden and the code is shown with line numbers and highlighting.

---

## How it works

```
Student ──► Build / Practice page
              │
              ▼
   FastAPI backend (backend/app/main.py)
              │
              ├─► Challenge pipeline (LangGraph)
              │     1. pick a file from the repo     ── GitHub MCP (read-only)
              │     2. fetch it (or a code example
              │        from a markdown lesson)
              │     3. AI picks a short section and  ── Ollama (qwen2.5:7b)
              │        builds the challenge
              │
              ├─► Grading pipeline (LangGraph)
              │     AI grades the answer + automatic checks
              │
              └─► Gamification (XP, level, streak, badges) ──► SQLite
```

**Tech stack:** Python, FastAPI, LangGraph / LangChain, `langchain-mcp-adapters`, the GitHub MCP server, Ollama (Qwen2.5 7B Instruct), SQLModel + SQLite, and a plain HTML/CSS/JavaScript frontend with no build step.

---

## Getting started

### Requirements
- **Python 3.11+**
- **[Ollama](https://ollama.com/download)** with the `qwen2.5:7b` model (about 4.5 GB of GPU memory, or it runs more slowly on the CPU)
- **A GitHub personal access token.** Read-only access is enough.

### 1. Get the AI model
```bash
ollama pull qwen2.5:7b
```

### 2. Add your settings
Copy the example settings file and put your GitHub token in it:
```bash
cd backend
cp .env.example .env        # Windows PowerShell: copy .env.example .env
```
Then open `backend/.env` and set `GITHUB_MCP_PAT=` to your token. `.env` is in `.gitignore`, so your token is never committed.

### 3. Install the Python packages
From the `backend` folder, with [uv](https://docs.astral.sh/uv/):
```bash
uv sync
```
Or with plain `pip`:
```bash
python -m venv .venv
# Windows:        .venv\Scripts\activate
# macOS / Linux:  source .venv/bin/activate
pip install fastapi "uvicorn[standard]" pydantic pydantic-settings "httpx[socks]" requests sqlmodel langchain langchain-openai langgraph langchain-mcp-adapters
```

### 4. Run it
Start Ollama in one terminal:
```bash
ollama serve
```
Start EduAgent in another, from the `backend` folder with the virtual environment active:
```bash
uvicorn app.main:app --host 127.0.0.1 --port 8012 --reload
```
Open **http://127.0.0.1:8012/**.

> **Tip:** to give the AI room for longer files, start Ollama with a bigger context window:
> `OLLAMA_CONTEXT_LENGTH=8192 ollama serve`
> (Windows PowerShell: `$env:OLLAMA_CONTEXT_LENGTH=8192; ollama serve`)

### Settings
All settings live in `backend/.env`. Only the token is required; the rest have defaults (see `backend/app/core/config.py`).

| Setting | Default | What it does |
|---|---|---|
| `GITHUB_MCP_PAT` | *(empty)* | Your GitHub token. **Required.** |
| `OPENAI_BASE_URL` | `http://localhost:11434/v1` | Where the AI model is served (Ollama's OpenAI-compatible API) |
| `OPENAI_MODEL` | `qwen2.5:7b` | Which model to use |
| `OPENAI_API_KEY` | `ollama` | Not checked by Ollama; any value works |
| `GITHUB_MCP_URL` | `https://api.githubcopilot.com/mcp/` | The GitHub MCP server |
| `GITHUB_MCP_READONLY` | `true` | Keeps GitHub access read-only |
| `APP_DB_PATH` | `data/app.db` | Where the SQLite database is stored |

---

## How the gamification works

| Rule | Value |
|---|---|
| XP per answer | The score out of 100 (a score of 82 earns 82 XP) |
| Daily bonus | +15 XP on your first submission of the day (UTC) |
| Levels | Every 100 XP (0–99 XP = Level 1, 100–199 = Level 2, ...) |
| Streak | +1 for submitting on the next day; resets to 1 after a missed day; several submissions in one day count once |
| Badges | First Challenge · Streak Starter (3 days) · Week Warrior (7) · Fortnight Focus (14) · Level 5 · Level 10 · Perfect Score · Veteran (10 submissions) · Scholar (25) · Perfectionist (3 perfect scores) |

All of these rules are in one file, `backend/app/services/gamification.py`. The top of the file has a map of which function controls what.

### Practice repos

| Language | Repo |
|---|---|
| Python | [Asabeneh/30-Days-Of-Python](https://github.com/Asabeneh/30-Days-Of-Python) |
| JavaScript | [trekhleb/javascript-algorithms](https://github.com/trekhleb/javascript-algorithms) |
| Java | [Shubh2-0/Basic-Java](https://github.com/Shubh2-0/Basic-Java) |
| Go | [inancgumus/learngo](https://github.com/inancgumus/learngo) |

To add a language or swap a repo, edit `DAILY_REPOS` in `backend/app/services/daily.py`.

---

## Project layout

```
backend/
├── app/
│   ├── main.py                 every page and API route (map at the top of the file)
│   ├── core/
│   │   ├── config.py           settings, read from backend/.env
│   │   ├── llm.py              connection to the AI model
│   │   └── mcp.py              connection to the GitHub MCP server
│   ├── graphs/
│   │   ├── challenge_graph.py  pick a file → fetch it → AI builds the challenge
│   │   ├── evaluation_graph.py AI grades an answer, plus automatic checks
│   │   ├── prompts.py          the shapes of the AI's replies
│   │   └── state.py            data passed between pipeline steps
│   ├── services/
│   │   ├── models.py           database tables
│   │   ├── repository.py       save/load challenges and submissions
│   │   ├── gamification.py     XP, levels, streaks, badges, leaderboard, profile
│   │   ├── daily.py            Practice: one repo per language
│   │   └── db.py               database connection
│   ├── utils/                  helpers (e.g. comparing a student's code to the original)
│   └── static/                 the frontend: plain HTML/CSS/JS, no build step
│       ├── index.html          Build      ├── daily.html        Practice
│       ├── solve.html          Solve      ├── leaderboard.html  Leaderboard
│       ├── review.html         Review     ├── profile.html      Profile
│       ├── styles.css          all styling
│       └── js/
│           ├── pages/          one script per page
│           ├── ui/             shared pieces: nav, code viewer, level bar, report card
│           ├── api/            every call to the backend
│           ├── domain/         student ID, badge list, challenge helpers
│           └── state/          remembers the current challenge between pages
├── data/app.db                 SQLite database (created on first run, not committed)
└── tests/                      backend tests (pytest) and a frontend UI check
GAMIFICATION_GUIDE.txt          plain-language "want to change X? edit Y" guide
```

### Pages and API

| Page | Route | Main API calls |
|---|---|---|
| Build | `/create` | `POST /api/challenges/create`: build a challenge from a repo |
| Practice | `/daily` | `GET /api/daily/languages`, `POST /api/daily/create`: today's challenge |
| Solve | `/solve` | `POST /api/challenges/{id}/submit`: grade an answer and award XP |
| Review | `/review` | `GET /api/challenges/{id}/review`: the latest grade for a challenge |
| Leaderboard | `/leaderboard` | `GET /api/leaderboard`: top students by XP |
| Profile | `/profile` | `GET /api/students/{id}/progress` and `/history`, `PUT /api/students/{id}/display-name` |

---

## Running the tests

```bash
cd backend
pytest
```
(`uv sync` installs pytest for you. With plain `pip`, run `pip install pytest` first.)
A browser-based UI check lives in `backend/tests/frontend/` (see the README there).

---

## Known limitations

- **No accounts.** A student is identified by a random ID saved in their browser. Clearing browser data, or switching browser or computer, starts a new student. Shared computers share one student.
- **No database migrations.** After adding a field to a table in `models.py`, stop the server, delete `backend/data/app.db` and restart, or the app will fail with "no such column".
- **Small local model.** Qwen2.5 7B is fast and private, but hints and feedback can occasionally be vague. Ollama's default context window (4096 tokens) can be too small for long files; see the tip under *Run it*.
- **Practice difficulty varies.** `javascript-algorithms` mixes beginner and advanced topics.
- **Browser caching.** After changing HTML, CSS or JS, press **Ctrl+F5** so the browser loads the new files.

---

## Credits

Practice challenges are generated from these open-source learning repos. All credit for the code goes to their authors, and each is used under its own licence:
[30-Days-Of-Python](https://github.com/Asabeneh/30-Days-Of-Python) by Asabeneh Yetayeh ·
[javascript-algorithms](https://github.com/trekhleb/javascript-algorithms) by Oleksii Trekhleb ·
[Basic-Java](https://github.com/Shubh2-0/Basic-Java) ·
[learngo](https://github.com/inancgumus/learngo) by Inanc Gumus.
