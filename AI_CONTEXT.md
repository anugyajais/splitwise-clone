# AI context

A briefing for AI coding assistants working in this repository. Read it before making changes.

## What this is

A shared expenses app (a Splitwise alternative) built with Django + DRF and React + Vite. Its distinctive features are a CSV importer that holds every row for review, balances that can be traced to their expenses, and group membership with start and end dates. Product scope is in [SCOPE.md](SCOPE.md); reasons for decisions are in [DECISIONS.md](DECISIONS.md).

## Current phase

**Phase 1: MVP** is next (see [BUILD_PLAN.md](BUILD_PLAN.md)). Phase 0 was completed on branch `phase-0-stabilize`. If a task isn't in the current phase of BUILD_PLAN.md, ask before starting it.

Do not trust the old assignment-era claims. The membership-date check, the `/balances/` endpoint and import approval do not exist yet. [SCOPE.md §2](SCOPE.md#2-current-status-december-2026) lists what works and what doesn't.

## Rules that must not be broken

1. **Money:** use `Decimal` only, never floats. Splits must add up to the total exactly, using the largest-remainder rule (D7). All money calculations go through `expenses/money.py` once it exists. Don't round anywhere else.
2. **Exchange rates** are saved on each expense and settlement (`fx_rate`). Never convert using "today's" rate (D8).
3. **The importer never guesses silently.** Format-only fixes are automatic and logged; anything that changes meaning waits for approval (D10). Every new anomaly rule needs an entry in [docs/import-anomalies.md](docs/import-anomalies.md) and a test.
4. **No hard deletes** of financial records. Use soft delete and `PROTECT` foreign keys to User (D14).
5. **Every query is limited to groups the user belongs to** (D13). Never use `AllowAny` on data endpoints.
6. **Business logic lives in services** (`money.py`, `balances.py`, `importer/`). Views and serializers stay thin (D18).
7. **Participants must be group members on the expense date** (D2).

## Layout

```
backend/core/                Settings and root URLs (JWT auth at /api/auth/login/ and /api/auth/refresh/)
backend/expenses/models.py   Current models (the target schema is in docs/data-model.md)
backend/expenses/services.py Current CSV importer (to be replaced by expenses/importer/)
backend/expenses/splits.py   Split calculation (to become money.py with the D7 rounding rule)
backend/expenses/membership.py  Membership queries used to limit data to the user's groups
backend/expenses/tests/      pytest suite; run `pytest` from backend/
backend/expenses/views.py    DRF viewsets plus the upload_csv view
frontend/src/utils/api.js    Fetch wrapper; attaches the JWT from localStorage
frontend/src/pages/          One component per screen
expenses_export.csv          Sample data; must import exactly as provided (never edit it)
```

## Conventions

- Backend tests use pytest-django. Any change to money or import code needs a test. `expenses_export.csv` is the shared fixture for import tests.
- When a decision changes, update DECISIONS.md: mark the old entry **Superseded** and add a new one. Don't rewrite history.
- If code and the docs ([docs/data-model.md](docs/data-model.md), [docs/import-anomalies.md](docs/import-anomalies.md)) disagree, raise it. Don't quietly pick one.
- Keep commits small and focused; no bulk commits.
