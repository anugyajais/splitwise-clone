# Build plan

Ordered tasks for Phase 0 and Phase 1. What each phase must achieve is defined in [SCOPE.md](SCOPE.md); this file is how we get there. Tick items off as they merge. Keep pull requests small: one numbered item, or a few closely related ones, per PR.

---

## Phase 0: Stabilize

### 0.1 Fix broken endpoints
- [ ] `GroupViewSet.perform_create` passes a `created_by` field the model doesn't have ([views.py:27](backend/expenses/views.py#L27)). Add the field to `Group` with a migration, or stop passing it.
- [ ] Serializers name fields that don't exist: `joined_at` → `joined_date`, `GroupSerializer.created_by`, `settled_at` → `date` ([serializers.py](backend/expenses/serializers.py))
- [ ] `ExpenseSerializer` leaves out `date` and `currency`, so every create fails with `NOT NULL constraint failed: date`
- [ ] `SettlementSerializer`: make `payee` writable (it's currently read-only)
- [ ] `ExpenseViewSet.create`: raise `ValidationError` instead of `return Response(400)`, so `@transaction.atomic` actually undoes the save. Validate splits **before** saving the expense.
- [ ] Remove the duplicate `/import/` route, the duplicate imports and the `print()` debug lines in [views.py](backend/expenses/views.py)

### 0.2 Security
- [ ] Remove `AllowAny` from `upload_csv` and `StagedExpenseViewSet`
- [ ] Stop `process_csv_import` from deleting every `StagedExpense` row ([services.py:20](backend/expenses/services.py#L20)). At minimum, limit the delete to the uploader until D12 replaces it.
- [ ] Limit every queryset to the requester's groups (D13). `/users/` must not expose emails.
- [ ] Settings: remove `'*'` from `ALLOWED_HOSTS`; replace `CORS_ALLOW_ALL_ORIGINS` with `CORS_ALLOWED_ORIGINS` read from an env variable; turn `DEBUG` on only when `DJANGO_DEBUG=1`; fail at startup if `SECRET_KEY` is missing in production
- [ ] Limit upload size and accept only `text/csv`; stop returning raw exception text to the client

### 0.3 Frontend wiring
- [ ] Read the API URL from `VITE_API_URL` in [api.js](frontend/src/utils/api.js); make [Login.jsx](frontend/src/pages/Login.jsx) use `apiCall` too
- [ ] On a 401, clear the tokens and redirect to `/login`
- [ ] Remove the duplicate "Recent Activity" link and the `/account` link that has no route ([Layout.jsx](frontend/src/components/Layout.jsx)); delete the unused [Dashboard.jsx](frontend/src/pages/Dashboard.jsx)
- [ ] Show load errors on screen instead of only in `console.error`

### 0.4 Foundation
- [ ] Add pytest-django; write tests for each bug fixed above
- [ ] Add a GitHub Actions workflow running backend tests and `npm run lint` and `npm run build` on every push and PR
- [ ] Add `.env.example` files for the backend and frontend; fix the malformed `backend/.gitignore` (its entries are separated by commas)
- [ ] `requirements.txt`: keep only one of `psycopg2` and `psycopg2-binary`
- [ ] Register the models in [admin.py](backend/expenses/admin.py)

**Phase 0 exit:** the checklist in [SCOPE.md §4](SCOPE.md#4-phase-0-stabilize).

---

## Phase 1: MVP

### 1.1 Data model migration ([docs/data-model.md](docs/data-model.md))
- [ ] `Profile` (display_name, is_placeholder, default_currency)
- [ ] `Group.base_currency`, `simplify_debts`, `created_by`; `GroupMembership` with `role` and several periods; `GroupInvite`
- [ ] `ExpenseShare` (paid_amount, owed_amount, split_input) replaces `Expense.payer` and `ExpenseSplit`; `fx_rate`, `source`, `deleted_at` on Expense; rename `UNEQUAL` → `EXACT`
- [ ] Settlement: `from_user`/`to_user`, `fx_rate`, `note`, `source`, `deleted_at`
- [ ] `FxRate`, `ImportBatch`, `ImportRow`, `NameAlias`, `ActivityEvent`
- [ ] Change `CASCADE` → `PROTECT` on User foreign keys in financial tables
- [ ] Write a data migration for any production data that already exists (or document a reset if none exists)

### 1.2 Money core (`expenses/money.py`)
- [ ] `allocate(total, weights, payer_id)`: largest remainder with the D7 tie-break
- [ ] Split calculators for EQUAL, EXACT, PERCENTAGE and SHARES, all built on `allocate`
- [ ] Base-currency conversion: convert the total once, then allocate it across the shares
- [ ] Property-based tests: shares always add up to the total; no share is more than 1 paisa away from its exact value

### 1.3 Expenses and settlements API
- [ ] Create, update and soft-delete through one service function that validates membership on the expense date
- [ ] Any member can be the payer
- [ ] Settlements: create, update and soft-delete
- [ ] Every change writes an `ActivityEvent`

### 1.4 Balances (`expenses/balances.py`)
- [ ] `net_balances(group)` using the formula in [docs/data-model.md §4](docs/data-model.md#4-balance-calculation-reference)
- [ ] `suggested_transfers(group)`: the greedy match (D9), or pairwise debts when simplification is off
- [ ] `breakdown(group, member)`: each term of the sum, with the original currency, the rate and the base amount
- [ ] `GET /api/groups/{id}/balances/` returning all three

### 1.5 Accounts and groups
- [ ] Sign-up endpoint and page
- [ ] Short-lived access tokens, refresh rotation and blacklisting (D17); automatic refresh in `api.js`
- [ ] Create groups; invite links (create, accept); admins edit membership periods
- [ ] Add a placeholder member by name

### 1.6 Importer rewrite (`expenses/importer/`)
- [ ] Parse into an `ImportBatch` and its `ImportRow`s; detect the same file imported twice by its hash
- [ ] One detector per anomaly code in [docs/import-anomalies.md](docs/import-anomalies.md), each with its own test
- [ ] Date-run inference (#13), with one approval per run
- [ ] Name matching: exact (ignoring case), then close matches, then saved `NameAlias` entries
- [ ] Possible duplicates linked through `duplicate_of`
- [ ] Endpoints: list rows, approve, edit-and-approve, reject, approve a whole run, commit the batch (atomic), discard the batch
- [ ] Import report endpoint (each row: problems, action taken, who approved it and when)

### 1.7 Frontend
- [ ] Group list and group home (balances, expenses, activity)
- [ ] Add and edit expense: real members, payer picker, date, currency with a pre-filled rate, all 4 split types, live check that the split adds up
- [ ] Settle-up form
- [ ] Balances: one number per person, suggested transfers, expandable breakdown (built with `<button>`s so it works from the keyboard)
- [ ] Import wizard: upload → choose group → match names → approve date runs → review rows (side-by-side duplicates, member dropdowns, edit or reject) → commit → report
- [ ] Activity feed
- [ ] Usable on a phone screen

### 1.8 Acceptance
- [ ] **Golden test:** import `expenses_export.csv` and apply the documented default for every anomaly. Each member's final balance must match a reference calculated by hand and checked into `backend/expenses/tests/fixtures/`.
- [ ] Permission tests: someone outside a group gets 404 on every endpoint of that group
- [ ] An end-to-end check of acceptance criterion 1 in [SCOPE.md §5.3](SCOPE.md#53-mvp-acceptance-criteria)
- [ ] Deploy; update the README's live links and status

---

## Phase 2 and later

See [SCOPE.md §6](SCOPE.md#6-after-the-mvp-backlog-not-commitments). Break each item into tasks here when its phase starts.
