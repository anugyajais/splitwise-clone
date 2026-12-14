# Shared Expenses App (working title)

A shared expenses app for flatmates and travel groups: split costs four ways, handle several currencies, and work out who pays whom. It aims to beat Splitwise at three things:

- **Importing messy history**, with every problem shown for review. It never guesses silently.
- **Balances that explain themselves**: every number expands into the expenses behind it.
- **Membership that changes over time**: people are only charged for expenses while they were in the group.

It began as a 2-day assignment (archived in [docs/assignment/](docs/assignment/)) and is now being developed into a full product.

> **Status: Phase 0 (stabilize) is complete; Phase 1 (MVP) is next.** Groups, expenses and settlements work through the API, every endpoint requires login and is limited to the user's groups, and there are automated tests and CI. Still missing until Phase 1: the balances endpoint, approving imported rows into the ledger, the membership-date check, and a working Add Expense screen. See [SCOPE.md §2](SCOPE.md#2-current-status-december-2026).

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
python manage.py migrate
python manage.py createsuperuser  # there is no sign-up yet; create users this way
python manage.py runserver        # http://127.0.0.1:8000
```

Groups and their members can be managed in the Django admin at http://127.0.0.1:8000/admin/. Creating a group through the API makes you its first member; adding other members needs the admin until invites arrive in Phase 1.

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

Frontend (see [frontend/.env.example](frontend/.env.example)):

| Variable | Purpose | Default |
|---|---|---|
| `VITE_API_URL` | Backend API base URL, including `/api` | `http://127.0.0.1:8000/api` |

## Project structure

```
backend/
  core/           Django settings, root URLs, WSGI/ASGI
  expenses/       Models, serializers, views
    splits.py     Split calculation (pure functions)
    membership.py Group membership checks used for access control
    services.py   CSV importer
    tests/        pytest suite
frontend/
  src/pages/      One component per screen
  src/components/ Layout and shared UI
  src/utils/      API client
docs/             Data model, import anomaly catalogue, assignment archive
.github/workflows CI: backend tests, frontend lint and build
expenses_export.csv   The sample spreadsheet export used to test the importer
```

## Deployment

- Frontend: https://splitwise-clone-three-omega.vercel.app/
- Backend API: https://splitwise-clone-8y2j.onrender.com/api

These deployments still run the original assignment code. Before deploying this version:

1. **Render:** set `CORS_ALLOWED_ORIGINS=https://splitwise-clone-three-omega.vercel.app`. Without it, the browser blocks every request from the frontend. `SECRET_KEY` must already be set. The old `RENDER` variable no longer controls debug mode, because debug is now off unless `DJANGO_DEBUG=1`.
2. **Render:** run `python manage.py migrate` (migration `0002` adds two columns).
3. **Vercel:** set `VITE_API_URL=https://splitwise-clone-8y2j.onrender.com/api`. Without it, the build points at `127.0.0.1`.

## AI assistance

This project is built with AI coding assistants. The assignment phase used Google Gemini; its log is in [docs/assignment/AI_USAGE.md](docs/assignment/AI_USAGE.md). The engineer of record reviews and owns every change.
