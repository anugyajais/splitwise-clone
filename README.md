# Shared Expenses App (working title)

A shared expenses app for flatmates and travel groups: split costs four ways, handle several currencies, and work out who pays whom. It aims to beat Splitwise at three things:

- **Importing messy history**, with every problem shown for review. It never guesses silently.
- **Balances that explain themselves**: every number expands into the expenses behind it.
- **Membership that changes over time**: people are only charged for expenses while they were in the group.

It began as a 2-day assignment (archived in [docs/assignment/](docs/assignment/)) and is now being developed into a full product.

> **Status: Phase 1 (MVP) is built on branch `phase-1-mvp` and not yet deployed.** Sign-up, groups with invites and membership periods, all four split types, multi-currency expenses, balances with a breakdown, an activity log, and a CSV importer that holds every row for review. Still to do: a click-through in a browser, and deployment. See [SCOPE.md §2](SCOPE.md#2-current-status-december-2026).

## Documentation

| Document | Contents |
|---|---|
| [SCOPE.md](SCOPE.md) | Vision, users, MVP scope and exclusions, phases, acceptance criteria |
| [BUILD_PLAN.md](BUILD_PLAN.md) | Ordered task checklist for each phase |
| [DECISIONS.md](DECISIONS.md) | Decision log: options considered and why each was chosen |
| [docs/data-model.md](docs/data-model.md) | Target database schema and the balance formula |
| [docs/import-anomalies.md](docs/import-anomalies.md) | Every CSV problem the importer handles, and the policy for each |
| [AI_CONTEXT.md](AI_CONTEXT.md) | Briefing for AI coding assistants working in this repo |

## Tech stack

- **Backend:** Python 3.12+, Django 6, Django REST Framework, Simple JWT
- **Frontend:** React 19, Vite 8, React Router, CSS Modules
- **Database:** PostgreSQL in production, SQLite for local development
- **Hosting:** Vercel (frontend) and Render (backend)

## Running locally

### Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env              # sets DJANGO_DEBUG=1 for local development
python manage.py migrate         # also creates the token blacklist tables
python manage.py runserver        # http://127.0.0.1:8000
```

Sign up in the app, create a group, and invite others with a link from the Members tab. People without an account can be added as placeholder members. Exchange rates are entered in the Django admin (`python manage.py createsuperuser`, then http://127.0.0.1:8000/admin/ → Fx rates). For a foreign-currency expense the app pre-fills the latest saved rate on or before its date, and the rate can be changed.

Run the tests from `backend/` with `pytest`. They use an in-memory database and never touch `db.sqlite3`.

### Frontend

Requires Node 20.19+ or 22.12+.

```bash
cd frontend
npm install
cp .env.example .env.local        # points the app at http://127.0.0.1:8000/api
npm run dev                       # http://localhost:5173
```

`npm run lint` and `npm run build` are what CI runs.

### Environment variables

Backend (see [backend/.env.example](backend/.env.example)):

| Variable | Purpose | Default |
|---|---|---|
| `DJANGO_DEBUG` | `1` turns on debug mode for local development | off |
| `SECRET_KEY` | Django secret key. **Required** when debug is off; the server won't start without it. | a development key, only when `DJANGO_DEBUG=1` |
| `ALLOWED_HOSTS` | Comma-separated hostnames the API answers to. Render's own hostname is added automatically. | `127.0.0.1,localhost` |
| `CORS_ALLOWED_ORIGINS` | Comma-separated frontend origins allowed to call the API | `http://localhost:5173,http://127.0.0.1:5173` |
| `DATABASE_URL` | Database connection string | `sqlite:///db.sqlite3` |
| `AUTH_THROTTLE_RATE` | Rate limit for sign-up, log-in and token refresh, per client | `20/min` |

Frontend (see [frontend/.env.example](frontend/.env.example)):

| Variable | Purpose | Default |
|---|---|---|
| `VITE_API_URL` | Backend API base URL, including `/api` | `http://127.0.0.1:8000/api` |

## Project structure

```
backend/
  core/            Django settings, root URLs, WSGI/ASGI
  expenses/        Models, serializers, views (thin), and the services below
    money.py       Split calculation and rounding (largest remainder, D7)
    ledger.py      Create, edit, delete and restore expenses and payments
    balances.py    Net balances, suggested transfers, per-person breakdown
    membership.py  Membership periods and access checks
    activity.py    Activity log
    fx.py          Exchange-rate lookup
    importer/      CSV reading, date and name inference, anomaly detection, review, report
    tests/         pytest suite, including the golden import test
frontend/
  src/pages/       Groups, account, invites; group/ and imports/ hold the group screens
  src/components/  Layout and shared UI
  src/utils/       API client, data hook, formatting, split preview
docs/             Data model, import anomaly catalogue, assignment archive
.github/workflows CI: backend tests, frontend lint and build
expenses_export.csv   The sample spreadsheet export used to test the importer
```

## Deployment

- Frontend: https://splitwise-clone-three-omega.vercel.app/
- Backend API: https://splitwise-clone-8y2j.onrender.com/api

These deployments still run the original assignment code. Before deploying this version:

1. **Render:** set `CORS_ALLOWED_ORIGINS=https://splitwise-clone-three-omega.vercel.app`. Without it, the browser blocks every request from the frontend. `SECRET_KEY` must already be set. The old `RENDER` variable no longer controls debug mode, because debug is now off unless `DJANGO_DEBUG=1`.
2. **Render:** back up the database, then run `python manage.py migrate`. Migrations `0003`–`0006` convert existing expenses to the new schema; `0004` stops with an error if any expense or settlement has no group, so assign those first.
3. **Vercel:** set `VITE_API_URL=https://splitwise-clone-8y2j.onrender.com/api`. Without it, the build points at `127.0.0.1`.

## AI assistance

This project is built with AI coding assistants. The assignment phase used Google Gemini; its log is in [docs/assignment/AI_USAGE.md](docs/assignment/AI_USAGE.md). The engineer of record reviews and owns every change.
