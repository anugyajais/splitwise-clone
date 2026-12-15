# Build plan

Ordered tasks for Phase 0 and Phase 1. What each phase must achieve is defined in [SCOPE.md](SCOPE.md); this file is how we get there. Tick items off as they merge. Keep pull requests small: one numbered item, or a few closely related ones, per PR.

---

## Phase 0: Stabilize

**Done 2026-12-14** on branch `phase-0-stabilize`. 51 backend tests; frontend lint and build are clean.

### 0.1 Fix broken endpoints
- [x] `Group.created_by` added (migration 0002); the creator becomes the group's first member
- [x] Serializers use the real field names (`joined_date`/`left_date`, `date`); `Group.created_by` is read-only
- [x] Expense create accepts `date` and `currency`, and validates the currency code
- [x] Settlements take a writable `payee_id`; paying yourself, a payee outside the group, or a non-positive amount gives a 400
- [x] Splits are validated **before** the expense is saved ([splits.py](backend/expenses/splits.py)), so a rejected split saves nothing. Duplicate participants, participants outside the group, and zero total shares also give a 400.
- [x] Removed the duplicate `/import/` route, the duplicate imports and the `print()` debug lines

### 0.2 Security
- [x] Every endpoint requires login (no more `AllowAny`)
- [x] An upload replaces only the uploader's own staged rows (`StagedExpense.uploaded_by`), in one transaction
- [x] All querysets are limited to the requester's groups ([membership.py](backend/expenses/membership.py)). Former members can read but not add. `/users/` shows co-members only, without email.
- [x] Settings come from env variables: `DJANGO_DEBUG`, `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`; production refuses to start without `SECRET_KEY`
- [x] Uploads are limited to 2 MB, must be `.csv`, UTF-8 (an Excel BOM is fine) and have the expected columns. Bad files get a clear 400, and unexpected errors are logged, not returned. (MIME type isn't checked: Windows browsers send `application/vnd.ms-excel` for CSV files.)
- [x] Interim limits until Phase 1: expenses can't be edited (that needs split recalculation), groups can't be deleted (that needs soft delete), and only the payer can delete an expense or settlement

### 0.3 Frontend wiring
- [x] The API URL comes from `VITE_API_URL` ([api.js](frontend/src/utils/api.js)); Login uses `apiCall`
- [x] A 401 clears the session and redirects to `/login`
- [x] Removed the duplicate "Recent Activity" link, the `/account` link and the unused `Dashboard.jsx`
- [x] Load errors are shown on screen. The review page's "Approve" button is disabled until the Phase 1 importer.

### 0.4 Foundation
- [x] pytest-django with tests for every fix ([backend/expenses/tests/](backend/expenses/tests/))
- [x] GitHub Actions ([ci.yml](.github/workflows/ci.yml)): migration check, pytest, `npm run lint`, `npm run build`
- [x] `.env.example` for the backend and frontend; fixed both `.gitignore` files
- [x] `requirements.txt`: converted from UTF-16 to UTF-8; kept only `psycopg2-binary`
- [x] Models registered in [admin.py](backend/expenses/admin.py)

**Phase 0 exit:** the checklist in [SCOPE.md §4](SCOPE.md#4-phase-0-stabilize) is complete.

---

## Phase 1: MVP

**Built 2026-12-15** on branch `phase-1-mvp`, except the last two items of 1.8 (an end-to-end check in a browser, and deployment). 180 backend tests; frontend lint and build are clean.

### 1.1 Data model migration ([docs/data-model.md](docs/data-model.md))
- [x] `Profile` (display_name, is_placeholder, default_currency)
- [x] `Group.base_currency`, `simplify_debts`, `created_by`; `GroupMembership` with `role` and several periods; `GroupInvite`
- [x] `ExpenseShare` (paid_amount, owed_amount, split_input) replaces `Expense.payer` and `ExpenseSplit`; `fx_rate`, `source`, `deleted_at` on Expense; rename `UNEQUAL` → `EXACT`
- [x] Settlement: `from_user`/`to_user`, `fx_rate`, `note`, `source`, `deleted_at`
- [x] `FxRate`, `ImportBatch`, `ImportRow`, `NameAlias`, `ActivityEvent`
- [x] Change `CASCADE` → `PROTECT` on User foreign keys in financial tables
- [x] Data migration for existing data (0004): shares are built from the old payer and splits, any rounding drift goes to the payer, and each group's creator becomes its admin. Tested on a seeded Phase 0 database.

### 1.2 Money core (`expenses/money.py`)
- [x] `allocate(total, weights, payer_id)`: largest remainder with the D7 tie-break
- [x] Split calculators for EQUAL, EXACT, PERCENTAGE and SHARES, all built on `allocate`
- [x] Base-currency conversion: convert the total once, then allocate it across the shares
- [x] Property-based tests: shares always add up to the total; no share is more than 1 paisa away from its exact value

### 1.3 Expenses and settlements API
- [x] Create, update and soft-delete through one service function that validates membership on the expense date
- [x] Any member can be the payer
- [x] Settlements: create, update and soft-delete
- [x] Every change writes an `ActivityEvent`

### 1.4 Balances (`expenses/balances.py`)
- [x] `compute(group)`: net balances using the formula in [docs/data-model.md §4](docs/data-model.md#4-balance-calculation-reference), suggested transfers (the greedy match from D9, or pairwise debts when simplification is off), and each member's breakdown with the original currency, the rate and the base amount of every term
- [x] `GET /api/groups/{id}/balances/` returning all three

### 1.5 Accounts and groups
- [x] Sign-up endpoint and page
- [x] Short-lived access tokens, refresh rotation and blacklisting (D17); automatic refresh in `api.js`
- [x] Create groups; invite links (create, accept); admins edit membership periods
- [x] Add a placeholder member by name

### 1.6 Importer rewrite (`expenses/importer/`)
- [x] Parse into an `ImportBatch` and its `ImportRow`s; detect the same file imported twice by its hash
- [x] One detector per anomaly code in [docs/import-anomalies.md](docs/import-anomalies.md), each with its own test
- [x] Date-run inference (#13), with one approval per run
- [x] Name matching: saved `NameAlias` entries, then exact (ignoring case; anything other than the display name as written is a logged fix), then close matches (only ever a suggestion)
- [x] Possible duplicates linked through `duplicate_of`
- [x] Endpoints: list rows, approve, edit-and-approve, reject, approve a whole run, commit the batch (atomic), discard the batch
- [x] Import report endpoint (each row: problems, action taken, who approved it and when)

### 1.7 Frontend
- [x] Group list and group home (balances, expenses, activity)
- [x] Add and edit expense: real members, payer picker, date, currency with a pre-filled rate, all 4 split types, live check that the split adds up
- [x] Settle-up form
- [x] Balances: one number per person, suggested transfers, expandable breakdown (built with `<button>`s so it works from the keyboard)
- [x] Import, from the group's Import tab: upload → match names → approve date runs → review rows (side-by-side duplicates, member dropdowns, edit or reject) → commit → report
- [x] Activity feed
- [x] Usable on a phone screen (responsive layout; not yet checked on a real device)

### 1.8 Acceptance
- [x] **Golden test:** import `expenses_export.csv` and apply the documented default for every anomaly. Each member's final balance must match a reference calculated by hand and checked into `backend/expenses/tests/fixtures/`.
- [x] Permission tests: someone outside a group gets 404 on every endpoint of that group
- [ ] An end-to-end check of acceptance criterion 1 in [SCOPE.md §5.3](SCOPE.md#53-mvp-acceptance-criteria). Done against the running API (sign-up, group, invite, placeholders, the sample CSV through review and commit, an expense, a payment). It matched the golden balances. A click-through in a browser is still to do.
- [ ] Deploy; update the README's live links and status

---

## Phase 2 and later

See [SCOPE.md §6](SCOPE.md#6-after-the-mvp-backlog-not-commitments). Break each item into tasks here when its phase starts.
