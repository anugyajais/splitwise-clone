# Scope

This document defines what the product is, who it is for, what the MVP contains, and what is deliberately left for later. When a feature request comes up, check it against this file first. If it is not in the current phase, it goes in the backlog, not in the code.

Related documents:
- [BUILD_PLAN.md](BUILD_PLAN.md): the task checklist for each phase
- [DECISIONS.md](DECISIONS.md): why things are built the way they are
- [docs/data-model.md](docs/data-model.md): target database schema
- [docs/import-anomalies.md](docs/import-anomalies.md): every data problem the importer must handle, and the policy for each

---

## 1. Product vision

A shared expenses app for groups who live or travel together, aimed at Indian users first (INR by default, with multiple currencies supported). It does what Splitwise does, and is better at three things:

1. **Bringing messy history in.** Groups usually arrive with a spreadsheet or another app's export full of mistakes. The importer finds every problem, explains it, suggests a fix and waits for a person to approve it. It never guesses silently and never deletes anything on its own.
2. **Balances that explain themselves.** Every balance can be expanded into the exact expenses and payments behind it, with currency conversions shown. There are no unexplained numbers.
3. **Membership that changes over time.** People move in, move out and join for a trip. Someone is only charged for expenses dated while they were a member.

These three come straight from the original brief (see [docs/assignment/](docs/assignment/)) and remain the core of the product.

### Who it is for

| User | Need |
|---|---|
| Flatmates sharing rent, bills and groceries | Recurring costs, people moving in and out, one clear "who pays whom" |
| Friends on a trip | Multiple currencies, uneven splits, settling up at the end |
| The person who kept the spreadsheet | Moving the history across without losing or corrupting it |

### Product principles

- **Money is exact.** Splits always add up to the total, to the paisa. Rounding follows one documented rule.
- **No silent changes.** Every automatic correction is shown to the user, and anything that deletes or changes data needs approval.
- **Every number has an explanation.** If the app shows a number, it can show how it got there.
- **History is kept.** Edits and deletions are recorded; financial records are never hard-deleted.

---

## 2. Current status (December 2026)

The project began as a 2-day assignment. The design is sound, but the code does not yet do what the earlier documentation claimed. A review on 2026-12-14 found:

- Creating a group or an expense returns a 500 error. Listing groups or settlements fails once any exist. Settlements cannot set a payee.
- The `/balances/` endpoint and the import "resolve" action do not exist, so the dashboard is empty and flagged rows cannot be approved.
- Imported rows are never written to the ledger.
- The membership-date check is described in the docs but not implemented.
- The import endpoints need no login, and an anonymous request can delete all staged import data. Any logged-in user can read and edit every record.
- There are no automated tests.

**Phase 0 (completed 2026-12-14 on branch `phase-0-stabilize`)** fixed the broken endpoints, required login everywhere, limited data to the user's groups, and added tests and CI. Still not working, because these are Phase 1 features:

- No `/balances/` endpoint, so the dashboard shows an error.
- Flagged import rows can be viewed but not approved, and imported rows still never reach the ledger.
- The membership-date check is not implemented. Phase 0 checks only that participants belong to the group.
- The Add Expense screen uses mock participants and doesn't submit. The API works.
- Expenses can't be edited, and groups can't be deleted. Both are switched off until soft delete and split recalculation exist.
- Equal, percentage and share splits can still miss the total by a paisa or two (rounding rule D7).

**Phase 1 (built 2026-12-15 on branch `phase-1-mvp`)** fixed all of the above: sign-up and invite links, membership periods that are enforced, any member as payer, all four split types with largest-remainder rounding, multi-currency expenses with saved rates, balances with a breakdown for each person, editing and soft delete with an activity log, and the importer rewritten as reviewable batches. The golden import test and the permission tests pass (criteria 2–4). Still to do: a click-through of criterion 1 in a browser, and deployment (criterion 6).

---

## 3. Phases

| Phase | Goal | Exit criteria |
|---|---|---|
| **0. Stabilize** | What already exists actually works and is safe | Section 4 |
| **1. MVP** | A small group can use the app end to end without admin help, and import their history | Section 5 |
| **2. Feature parity plus** | The everyday features people expect from Splitwise | Section 6 |
| **3. Differentiators** | Features Splitwise does not do well | Section 6 |

---

## 4. Phase 0: Stabilize

Scope: fix and secure the current code, and add a test foundation. No new features.

Done when:
- [x] Every existing endpoint returns a correct response or a 4xx error. No 500 errors on valid or invalid input.
- [x] Every endpoint requires login, and data is limited to groups the user belongs to.
- [x] Production settings are safe: explicit `ALLOWED_HOSTS` and CORS origins, `DEBUG` off by default, no fallback secret key in production.
- [x] The frontend reads the API URL from an environment variable.
- [x] Automated tests run in CI on every push. (The workflow is committed; its first run happens when the branch is pushed.)
- [x] The README setup steps work on a clean machine.

---

## 5. Phase 1: MVP

### 5.1 In scope

**Accounts**
- Sign up, log in and log out with username or email and a password.
- Sessions refresh automatically. An expired session sends the user back to login instead of showing empty pages.
- **Placeholder members:** a group can include people who have no account yet, so imported names like "Dev" or "Kabir" can be represented. Claiming a placeholder is Phase 2.

**Groups and membership**
- Create a group with a name and a base currency (INR by default).
- Join through an invite link.
- Roles: admin and member. Admins manage membership and imports.
- **Membership periods:** each member has a join date and an optional leave date. A person can have more than one period, such as a guest who visits twice.

**Expenses**
- Add, edit and delete expenses. Deletion is a soft delete and is recorded.
- Fields: description, date, amount, currency, payer, participants, split type and notes.
- Split types: **equal, exact amounts, percentage and shares** (every type in the sample CSV).
- Any member can be recorded as the payer, not only the logged-in user.
- Splits always add up to the total exactly (see the rounding decision in [DECISIONS.md](DECISIONS.md)).
- Participants must be members on the expense date. The app refuses expenses that break this.
- Expenses in a currency other than the group's store the exchange rate used. The rate is pre-filled from a rate table and can be changed.

**Balances**
- **One number per person:** each member's net balance in the group's base currency.
- **Who pays whom:** a simplified list of suggested payments. Simplification can be turned off per group.
- **Breakdown:** each member's net balance expands into every expense and payment that makes it up, showing the original currency, the rate and the converted amount.

**Settlements**
- Record a payment from one member to another. Edit and delete work the same way as for expenses.

**CSV import**
- Upload the known CSV format (the columns of `expenses_export.csv`) into a chosen group.
- Every row is checked against the catalogue in [docs/import-anomalies.md](docs/import-anomalies.md).
- **Review screen:** each flagged row shows the problem, the original data and a suggested fix. The user can accept the suggestion, edit the row or reject it.
- Possible duplicates are shown side by side, and the user decides which to keep.
- Imported names are matched to members once per group, and the matches are remembered.
- **Import report:** lists every row, every problem found and every action taken, with who approved it and when. It stays available after the import.
- Nothing reaches the ledger until the user commits the import. Committing is all-or-nothing, and importing the same file twice is detected.

**Activity**
- A per-group feed of who added, edited or deleted what, built from the audit log.

**Platform**
- A responsive web app usable on a phone browser.

### 5.2 Explicitly out of scope for the MVP

| Not in the MVP | Why / when |
|---|---|
| Expenses between two friends outside any group | A two-person group covers it. Phase 2. |
| Password reset and email verification | Admins can reset passwords at MVP scale. Phase 2. |
| Recurring expenses | Phase 2 |
| Settling up through UPI or any other real payment | The MVP records payments only. UPI links are Phase 2. |
| Live exchange rates from an outside service | A manually maintained rate table is enough for now. Phase 2. |
| Expense paid by more than one person | The data model supports it from day one, but the screens show a single payer. Phase 2. |
| Categories, charts and spending insights | Phase 2 and 3 |
| Comments, receipt photos and notifications | Phase 2 |
| Importing other formats (Splitwise export, bank statements, Google Sheets) | Phase 3 |
| Native mobile apps and offline use | Phase 3, starting with an installable web app |
| Splitting a receipt by item, or entering expenses in plain language | Phase 3 |

### 5.3 MVP acceptance criteria

The MVP is done when all of these are true:

1. A new user can sign up, create a group, invite a second user, add one expense of each split type, view balances and record a settlement, all without admin help.
2. `expenses_export.csv` imports **exactly as provided**. Every problem in [docs/import-anomalies.md](docs/import-anomalies.md) is detected and shown, and nothing is changed without either a logged automatic rule or explicit approval.
3. After the import is resolved using the documented default policies, each member's balance matches a hand-calculated reference. That reference is checked in as an automated test.
4. Someone not in a group cannot read or change any of its data. This is covered by tests.
5. Every balance on screen can be traced to its expenses and payments in the UI.
6. The app is deployed, and the README setup steps work.

---

## 6. After the MVP (backlog, not commitments)

**Phase 2: feature parity plus**
- Password reset and email verification; claiming a placeholder account
- Google sign-in
- Expenses between friends outside groups
- Recurring expenses (rent, wifi, salaries), with participants adjusted automatically for who was a member that month
- Expenses paid by more than one person (in the UI)
- UPI payment links in the settle-up flow
- Live exchange rates with history
- Categories, comments and receipt photos
- Email and push reminders for outstanding balances
- Export to CSV and PDF

**Phase 3: differentiators**
- **Import from anything:** Splitwise exports, bank and UPI statements, and Google Sheets, all using the same review flow
- Splitting a receipt by item (scan the receipt, then assign each item to people)
- Entering expenses in plain language, such as "Rohan paid 1200 for pizza, split with Aisha and Priya"
- Spending insights and budgets for each group
- An installable web app with offline entry

---

## 7. Open questions

These need a decision before the related work starts:

1. **Exact membership dates for the sample data.** Meera "moved out at the end of March", and Sam "moved in mid-April" but has expenses from 8 April. The import should ask for these dates instead of assuming them.
2. **Goa trip.** Should the trip be its own group, separate from the flat? An import currently targets one group.

Decided (2026-12-14):
- **Product name:** deferred to a later phase. "Splitwise" is another company's trademark, so a name must be chosen before any public launch. Until then the working title is used.
- **Google sign-in:** Phase 2.
