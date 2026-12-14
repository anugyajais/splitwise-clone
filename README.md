# Shared Expenses App (working title)

A shared expenses app for flatmates and travel groups: split costs four ways, handle several currencies, and work out who pays whom. It aims to beat Splitwise at three things:

- **Importing messy history**, with every problem shown for review. It never guesses silently.
- **Balances that explain themselves**: every number expands into the expenses behind it.
- **Membership that changes over time**: people are only charged for expenses while they were in the group.

It began as a 2-day assignment (archived in [docs/assignment/](docs/assignment/)) and is now being developed into a full product.

> **Status: Phase 0 (stabilizing).** Most features are designed but not working yet. Creating groups and expenses currently fails, balances have no backend, and imported rows never reach the ledger. See [SCOPE.md §2](SCOPE.md#2-current-status-december-2026) for details, and [BUILD_PLAN.md](BUILD_PLAN.md) for the fix list.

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
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser  # there is no sign-up yet; create users this way
python manage.py runserver        # http://127.0.0.1:8000
```

With no `DATABASE_URL` set, the backend uses a local SQLite file (`backend/db.sqlite3`, ignored by git).

### Frontend

Requires Node 20.19+ or 22.12+.

```bash
cd frontend
npm install
npm run dev                       # http://localhost:5173
```

> **Known issue (fix tracked in BUILD_PLAN 0.3):** the API URL is hard-coded to the production backend in [frontend/src/utils/api.js](frontend/src/utils/api.js) and [frontend/src/pages/Login.jsx](frontend/src/pages/Login.jsx). To run against your local backend, switch both to `http://127.0.0.1:8000/api` (the local URL is already in a comment next to each).

### Environment variables (backend)

| Variable | Purpose | Default |
|---|---|---|
| `SECRET_KEY` | Django secret key; **must** be set in production | an insecure development key |
| `DATABASE_URL` | Database connection string | `sqlite:///db.sqlite3` |
| `RENDER` | When present, turns `DEBUG` off | not set (`DEBUG` on) |
| `RENDER_EXTERNAL_HOSTNAME` | Added to `ALLOWED_HOSTS` | not set |

Phase 0 replaces the `RENDER`-based switch with explicit `DJANGO_DEBUG`, `ALLOWED_HOSTS` and `CORS_ALLOWED_ORIGINS` variables, and adds `.env.example` files.

## Project structure

```
backend/
  core/           Django settings, root URLs, WSGI/ASGI
  expenses/       Models, serializers, views, CSV importer (services.py)
frontend/
  src/pages/      One component per screen
  src/components/ Layout and shared UI
  src/utils/      API client
docs/             Data model, import anomaly catalogue, assignment archive
expenses_export.csv   The sample spreadsheet export used to test the importer
```

## Deployment

- Frontend: https://splitwise-clone-three-omega.vercel.app/
- Backend API: https://splitwise-clone-8y2j.onrender.com/api

These deployments run the code as of the original assignment and have the problems listed in the status note above.

## AI assistance

This project is built with AI coding assistants. The assignment phase used Google Gemini; its log is in [docs/assignment/AI_USAGE.md](docs/assignment/AI_USAGE.md). The engineer of record reviews and owns every change.
