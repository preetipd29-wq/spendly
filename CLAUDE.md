# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Spendly — a Flask + SQLite expense tracker built as a step-by-step teaching project. Much of the app is intentionally unimplemented scaffolding: placeholder routes in `app.py` return strings like `"Add expense — coming in Step 7"`, and `database/db.py` contains only a comment describing what to build. When implementing a feature, check which "Step N" it corresponds to and replace the matching placeholder rather than adding a parallel route.

## Commands

```bash
source venv/bin/activate          # virtualenv lives in ./venv (gitignored)
pip install -r requirements.txt   # flask, werkzeug, pytest, pytest-flask
python app.py                     # dev server with debug on, http://localhost:5001
pytest                            # run tests (none exist yet)
pytest path/to/test_file.py::test_name   # single test
```

Note the dev server runs on port **5001**, not Flask's default 5000.

## Architecture

- **`app.py`** — the single Flask app module; all routes live here. No blueprints, no app factory.
- **`database/db.py`** — planned to expose `get_db()` (SQLite connection with `row_factory` and foreign keys enabled), `init_db()` (`CREATE TABLE IF NOT EXISTS` for all tables), and `seed_db()` (sample dev data). The DB file `expense_tracker.db` is gitignored.
- **`templates/`** — Jinja2. Every page extends `base.html`, which provides the navbar, footer, and the blocks `title`, `head` (page-specific CSS), `content`, and `scripts` (page-specific JS). `login.html` / `register.html` already contain forms that `POST` to `/login` and `/register` (fields: `name`, `email`, `password`), but the routes currently only handle GET.
- **`static/css/style.css`** — global styles and design tokens as CSS custom properties in `:root` (`--ink*`, `--paper*`, `--accent*`, `--font-display` = DM Serif Display, `--font-body` = DM Sans, radii, widths). Reuse these variables instead of hard-coding colors/fonts. Page-specific styles go in a separate file loaded via the `head` block (e.g. `landing.css`).
- **`static/js/main.js`** — global JS (currently empty); page-specific scripts are inlined in the template's `scripts` block (e.g. the YouTube modal on `landing.html`).

## Conventions

- Commit messages are prefixed with the area, e.g. `landing: add privacy policy page and route`.
- Currency context is Indian rupees (₹).
