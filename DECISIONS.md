# Decision log

Each significant product or engineering decision: the context, the options considered, what was chosen, and why. Newer decisions can replace older ones. When that happens, the old entry is marked **Superseded** and kept, not deleted.

Status values: **Accepted** (agreed, maybe not built yet) · **Implemented** · **Superseded**

| # | Decision | Status | Date |
|---|---|---|---|
| D1 | [Hold imported rows for review before they reach the ledger](#d1-hold-imported-rows-for-review) | Implemented (Phase 1) | 2026-06 |
| D2 | [Membership has start and end dates](#d2-membership-has-start-and-end-dates) | Implemented (Phase 1) | 2026-06 |
| D3 | [One number per person, plus a full breakdown](#d3-one-number-per-person-plus-a-full-breakdown) | Implemented (Phase 1) | 2026-06 |
| D4 | [No public sign-up](#d4-no-public-sign-up) | Superseded by D16 | 2026-06 |
| D5 | [Stabilize before adding features](#d5-stabilize-before-adding-features) | Implemented (Phase 0 done) | 2026-12-14 |
| D6 | [Store what each person paid and owes on every expense](#d6-store-what-each-person-paid-and-owes-on-every-expense) | Implemented (Phase 1) | 2026-12-14 |
| D7 | [Rounding: largest remainder](#d7-rounding-largest-remainder) | Implemented (Phase 1) | 2026-12-14 |
| D8 | [Save the exchange rate on each expense](#d8-save-the-exchange-rate-on-each-expense) | Implemented (Phase 1) | 2026-12-14 |
| D9 | [Simplify debts with a greedy match, and allow turning it off](#d9-simplify-debts-with-a-greedy-match-and-allow-turning-it-off) | Implemented (Phase 1) | 2026-12-14 |
| D10 | [Importer: fix formats automatically, ask about everything else](#d10-importer-fix-formats-automatically-ask-about-everything-else) | Implemented (Phase 1) | 2026-12-14 |
| D11 | [Duplicates: never choose a winner automatically](#d11-duplicates-never-choose-a-winner-automatically) | Implemented (Phase 1) | 2026-12-14 |
| D12 | [Imports are batches tied to a group](#d12-imports-are-batches-tied-to-a-group) | Implemented (Phase 1) | 2026-12-14 |
| D13 | [Access is limited to group members](#d13-access-is-limited-to-group-members) | Implemented (Phase 1) | 2026-12-14 |
| D14 | [Soft delete, PROTECT, and an audit log](#d14-soft-delete-protect-and-an-audit-log) | Implemented (Phase 1) | 2026-12-14 |
| D15 | [Placeholder members are ordinary users without a login](#d15-placeholder-members-are-ordinary-users-without-a-login) | Implemented (Phase 1) | 2026-12-14 |
| D16 | [Self sign-up with invite links](#d16-self-sign-up-with-invite-links) | Implemented (Phase 1) | 2026-12-14 |
| D17 | [Keep JWT, with short-lived access tokens](#d17-keep-jwt-with-short-lived-access-tokens) | Implemented (Phase 1) | 2026-12-14 |
| D18 | [Keep the stack; put business logic in services](#d18-keep-the-stack-put-business-logic-in-services) | Implemented (Phase 1) | 2026-12-14 |

---

## Original decisions (assignment, June 2026)

### D1. Hold imported rows for review
- **Context:** The brief says "a crashed import and a silent guess are both failing answers."
- **Options:** (a) insert valid rows and skip bad ones; (b) reject the whole file on the first error; (c) store every row in a holding table, flag the problems and let a person resolve them.
- **Decision:** (c).
- **Why:** Nothing is lost, nothing is guessed silently, and the person who knows the data makes the final call.
- **Status note (Dec 2026):** The holding table (`StagedExpense`) exists, but clean rows were never written to the ledger, and the approval endpoint was never built. D12 refines the design. **Phase 1:** replaced by import batches (D12), which are reviewed row by row and committed in one transaction.

### D2. Membership has start and end dates
- **Context:** Meera moved out at the end of March, and Sam moved in mid-April. Sam asked: "Why would March electricity affect my balance?"
- **Options:** (a) membership is permanent and the user removes people from splits by hand; (b) membership has start and end dates, and splits are checked against the expense date.
- **Decision:** (b). It now allows **several periods per person**, for a guest like Dev who visits twice.
- **Status note (Dec 2026):** The fields exist, but no code checks them. **Phase 1:** checked on every expense create and edit, and by the importer (`OUTSIDE_MEMBERSHIP`). Editing a period that would leave an existing share uncovered is refused.

### D3. One number per person, plus a full breakdown
- **Context:** Aisha wants "one number per person". Rohan wants "no magic numbers".
- **Decision:** The balances endpoint returns each member's net balance, the suggested payments, and a breakdown for each member listing every expense and payment that contributes to their balance.
- **Clarification (Dec 2026):** The breakdown is **for each member's net balance**, not for each pair of people. Once debts are simplified (D9), "A pays B" is not tied to particular expenses. What can be traced exactly is each person's net figure. The formula is in [docs/data-model.md §4](docs/data-model.md#4-balance-calculation-reference).
- **Status note (Dec 2026):** The UI exists, but the `/balances/` endpoint was never built. **Phase 1:** `GET /api/groups/{id}/balances/` returns all three; the Balances tab expands each person into their terms.

### D4. No public sign-up
- **Decision (June 2026):** Leave out sign-up; an admin creates users. This was reasonable for a closed household and a 2-day deadline.
- **Superseded by D16:** a product other groups can use needs self sign-up.

---

## Decisions for the product (December 2026)

### D5. Stabilize before adding features
- **Context:** A review found broken endpoints (500 errors on creating groups and expenses), data that anyone could access without logging in, and imports that never reach the ledger.
- **Options:** (a) build new features on top and fix as we go; (b) rewrite from scratch; (c) a short stabilization phase, then features.
- **Decision:** (c), as Phase 0 in [SCOPE.md](SCOPE.md).
- **Why:** The design is sound and most models carry over, so a rewrite would throw away good work. Building on code that returns 500 errors and has no permission checks would multiply the problems.

### D6. Store what each person paid and owes on every expense
- **Context:** The current model has a single `payer` (always the logged-in user) and a separate `ExpenseSplit` for what each person owes.
- **Options:** (a) keep one payer field; (b) store, for each person, both what they paid and what they owe (`ExpenseShare`).
- **Decision:** (b).
- **Why:** Any member can be the payer; expenses paid by more than one person need no later migration; and each person's effect on balances is simply `paid − owed`, which makes balances and breakdowns easy to compute. The MVP screens still show a single payer.

### D7. Rounding: largest remainder
- **Context:** ₹100 split 3 ways is 33.33 × 3 = 99.99. The current code loses the 0.01 even though its comment says the payer absorbs it, so balances drift.
- **Options:** (a) round each share and accept the drift; (b) give the whole difference to the payer; (c) the largest-remainder method.
- **Decision:** (c), for every split type and for converting to the base currency.
  1. Work out each share exactly, then round it down to the paisa.
  2. The leftover is at most (number of people − 1) paise. Give 1 paisa at a time to the shares with the largest discarded fractions.
  3. Ties: the payer first, then by user id ascending. This is deterministic, and the same inputs always give the same output.
- **Input amounts** with more than 2 decimals are flagged at import (anomaly #10). When they are accepted, they are rounded half-up.
- **Why:** Splits always add up to the total exactly, nobody is off by more than 1 paisa, and the result can be reproduced. The rule lives in one function (`allocate()` in `expenses/money.py`), so changing it is a one-place change.

### D8. Save the exchange rate on each expense
- **Context:** Priya: "The sheet pretends a dollar is a rupee." The UI currently claims "real-time USD/INR conversion", which does not exist.
- **Options:** (a) convert using today's rate every time balances are shown; (b) save the rate when the expense is recorded; (c) never convert, and show balances per currency.
- **Decision:** (b). Each expense and settlement stores `fx_rate` into the group's base currency. The rate is pre-filled from an `FxRate` table for the expense date and can be changed. For the MVP the table is maintained by hand; a live rate service is Phase 2.
- **Why:** With (a), old balances change every day and no one can audit them, which conflicts with Rohan's request. With (c), Aisha doesn't get one number. A saved rate is also how people actually settle trip costs.

### D9. Simplify debts with a greedy match, and allow turning it off
- **Context:** Aisha wants "who pays whom, how much, done".
- **Options:** (a) show raw debts between each pair; (b) the minimum number of payments (NP-hard in general); (c) a greedy match: the biggest creditor is paid by the biggest debtor, repeated.
- **Decision:** (c), on by default and switchable per group.
- **Why:** At most n−1 payments, fast, easy to explain, and good enough at group sizes. Turning it off shows the pairwise debts for groups that prefer those.

### D10. Importer: fix formats automatically, ask about everything else
- **Context:** Meera: "I want to approve anything the app deletes or changes." But asking for approval of every `"1,200"` would bury the real problems.
- **Decision:** Fixes that only change **format** (thousands separators, whitespace, matching a name exactly while ignoring case) are applied automatically and listed in the import report. Anything that changes **meaning** (date interpretation, dropping a participant, rescaling percentages, skipping a row, choosing between duplicates, turning an expense into a settlement) waits for approval. Mixed date formats are approved once per run of rows, not once per row.
- **The full policy for each anomaly** is in [docs/import-anomalies.md](docs/import-anomalies.md).

### D11. Duplicates: never choose a winner automatically
- **Context:** The brief asks: "If two people logged the same dinner with different amounts, which row wins?" (Thalassa: ₹2400 logged by Aisha, ₹2450 by Rohan.)
- **Options:** (a) keep the first row; (b) keep the larger amount; (c) keep the row with notes; (d) show both and let the user decide.
- **Decision:** (d). If the amounts match, the suggestion is to keep the row with more detail. If they differ, there is no default, and notes such as "I think hers is wrong" are shown only as a hint.
- **Why:** Any automatic rule is a silent guess about real money between real people.

### D12. Imports are batches tied to a group
- **Context:** `StagedExpense` is shared by everyone, and every upload deletes all staged rows, including another user's import that is still in review.
- **Decision:** `ImportBatch` (group, uploader, file hash, status) and `ImportRow` (raw, parsed, anomalies, resolution). Committing a batch writes every approved row to the ledger in one transaction. Importing the same file twice is detected by its hash.
- **Why:** Imports become isolated, can be resumed and audited, and are all-or-nothing.

### D13. Access is limited to group members
- **Context:** Today any logged-in user can read and edit every record, and the import endpoints need no login at all.
- **Decision:**
  - Every query is filtered to the groups the user belongs to.
  - Current members can create and edit; former members can still read the group's history.
  - Only admins can manage membership, run imports and approve import fixes.
  - `/users/` returns only people who share a group with the requester, and never their email addresses.
- **Why:** This is a basic requirement for a money app. Former members keep read access because their balances may still be outstanding.

### D14. Soft delete, PROTECT, and an audit log
- **Context:** `on_delete=CASCADE` from User means deleting an account erases ledger history. Meera wants to approve deletions and changes.
- **Decision:**
  - Expenses, settlements and imports get `deleted_at` (soft delete).
  - Foreign keys to User from financial tables use `PROTECT`.
  - Every create, update or delete writes an `ActivityEvent` with snapshots before and after. That log also feeds the activity page.
- **Why:** Mistakes can be undone, there is a trail for disputes, and the activity feed comes almost for free.

### D15. Placeholder members are ordinary users without a login
- **Context:** Imported names (Dev, Kabir) and new members who haven't signed up yet must be able to appear in splits.
- **Options:** (a) a separate `Person` table that expenses point to instead of User; (b) User rows with an unusable password and `is_placeholder = true`.
- **Decision:** (b).
- **Why:** Every foreign key stays pointing at User, so placeholders need no special cases. A real person can later claim the account (Phase 2) by attaching a login to it.

### D16. Self sign-up with invite links
- **Supersedes D4.**
- **Decision:** For the MVP: sign up with username or email and a password, and join groups through invite links. Email verification, password reset and Google sign-in are Phase 2; until then an admin resets passwords.
- **Why:** The app cannot be used by anyone outside the original flat without it. Verification and reset need an email provider, which isn't needed to prove the core value.

### D17. Keep JWT, with short-lived access tokens
- **Context:** The frontend (Vercel) and the API (Render) are on different domains. Tokens currently last a day, are kept in `localStorage`, and are never refreshed.
- **Options:** (a) session cookies, which across different domains need SameSite=None and CSRF handling; (b) JWT in `localStorage` with short-lived access tokens and refresh-token rotation; (c) a refresh token in an httpOnly cookie, which needs a shared parent domain.
- **Decision:** (b) for the MVP: access tokens last 15 minutes, refresh tokens are rotated and blacklisted, and the client refreshes automatically on a 401.
- **Known trade-off:** tokens in `localStorage` can be stolen if the site has an XSS flaw. Revisit (c) once the app has its own domain.

### D18. Keep the stack; put business logic in services
- **Decision:**
  - Keep Django + DRF + PostgreSQL and React + Vite.
  - Split calculation, balances and import rules live in plain Python service modules (`money.py`, `balances.py`, `importer/`). Views stay thin.
  - Tests use pytest-django, with the sample CSV as a test fixture.
  - On the frontend, the API URL comes from an environment variable and TanStack Query handles data loading. TypeScript is deferred.
- **Why:** The money and import rules are the product. Kept as plain functions, they are easy to test thoroughly and to change in one place. Rewriting the stack would add risk for no gain.
