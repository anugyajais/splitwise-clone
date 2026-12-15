# Import anomaly catalogue

Every data problem the CSV importer must handle, how it is detected, and what happens to it. This is the importer's specification. When the code and this file disagree, one of them is a bug.

Line numbers refer to `expenses_export.csv`. The header is line 1, so the first expense is line 2.

## Ground rules

1. **Nothing is lost.** Every row in the file is stored as raw text in the import batch, including rows that end up rejected.
2. **Two kinds of handling.**
   - **Auto (logged):** a format-only fix that cannot change what the row means. Examples: removing thousands separators, trimming whitespace, matching a name exactly while ignoring case. These are applied automatically and listed in the import report.
   - **Review:** anything that changes what a row means, including picking a date reading, choosing between duplicates, dropping a participant, rescaling percentages or skipping a row. The importer proposes a fix, and nothing happens until a person approves it, edits it or rejects it. (This is Meera's rule: "I want to approve anything the app deletes or changes.")
3. **One row can have several problems.** Every problem is listed, and a row can only be committed once all of them are resolved.
4. **The import report** records each row's problems, the action taken, whether it was automatic or approved, and who approved it and when.

## Catalogue

All 20 are detected by the Phase 1 importer ([backend/expenses/importer/analysis.py](../backend/expenses/importer/analysis.py)). `test_sample_csv_detects_every_catalogued_anomaly` checks that each code is found on exactly the lines expected, and nothing else. `DATE_FORMAT_MIXED` is shown on every row whose reading depends on its run's format, and is approved once per run.

| # | Code | Problem | Lines | Detection | Default policy | Handling |
|---|---|---|---|---|---|---|
| 1 | `MISSING_PAYER` | No payer | 13 (House cleaning supplies) | `paid_by` is empty | No suggestion. The user must pick the payer. | Review |
| 2 | `SETTLEMENT_AS_EXPENSE` | A repayment was logged as an expense | 14 (Rohan paid Aisha back) | No `split_type`, a single participant who is not the payer, or the description or notes mention paying someone back | Suggest turning it into a Settlement from Rohan to Aisha | Review |
| 3 | `PERSONAL_TRANSFER` | A private payment between two people logged as a group expense | 38 (Sam deposit share) | One participant who is not the payer, with an "equal" split | Ask the user: record it as a settlement, or leave it out of the group | Review |
| 4 | `PERCENT_NOT_100` | Percentages don't add up to 100 | 15 (Pizza Friday), 32 (Weekend brunch): 30+30+30+20 = 110% | Sum of percentages ≠ 100 | Suggest scaling them to 100%. The user can edit them instead. | Review |
| 5 | `NEGATIVE_AMOUNT` | Negative amount | 26 (Parasailing refund, −30 USD) | amount < 0 | Treat it as a refund of a matching earlier expense (line 23, Parasailing) and reverse it in the same proportions as that expense's split | Review |
| 6 | `ZERO_AMOUNT` | Zero amount | 31 (Dinner order Swiggy) | amount = 0 | Suggest skipping it. The row stays in the report. | Review |
| 7 | `MISSING_CURRENCY` | No currency | 28 (Groceries DMart) | `currency` is empty | Suggest the group's base currency (INR) | Review |
| 8 | `FOREIGN_CURRENCY` | Amount not in the group's currency | 20, 21, 23, 26 (USD) | currency ≠ group base currency | Use the rate-table rate for the expense date; the user can change it. Store the rate on the expense. (Priya's request) | Auto (logged) |
| 9 | `THOUSANDS_SEPARATOR` | Amount written with a comma | 7 (`"1,200"`) | Amount matches the grouped-number pattern | Remove the commas | Auto (logged) |
| 10 | `EXCESS_PRECISION` | More than 2 decimal places | 10 (Cylinder refill, 899.995) | More than 2 decimal digits | Suggest rounding half-up to 900.00 | Review |
| 11 | `PAYER_NAME_CASE` | Same person, different case or extra spaces | 9 (`priya`), 27 (`rohan `) | Matches a member exactly once trimmed and lowercased | Match to that member | Auto (logged) |
| 12 | `PAYER_NAME_UNKNOWN` | Name doesn't match any member | 11 (`Priya S`) | No exact match; a close match is found | Suggest the closest member. Save the user's choice as a name match for this group. | Review |
| 13 | `DATE_FORMAT_MIXED` | The file switches between month-first and day-first dates | Lines 2–15 (Feb) and 35–43 (Apr) are month-first; lines 16–33 (Mar) are day-first. Most dates such as `2/3/2026` could be read either way on their own. | Split the file into runs of consecutive rows. Rows with a part greater than 12 (`2/14`, `15/03`) show which format a run uses. Apply that format to the rest of the run. | Show each run with its inferred format and ask for one approval per run, not per row | Review (per run) |
| 14 | `DATE_AMBIGUOUS` | A date still unclear after working out its run's format | 16 (`1/3/2026` March rent: at the boundary between runs; 3 Jan or 1 Mar), 34 (`4/5/2026` Deep cleaning: between a day-first and a month-first run; 5 Apr or 4 May; the notes question it too) | The row sits at a run boundary, or its two readings disagree with its description or notes | Suggest the reading that fits the description and nearby dates ("March rent" → 1 Mar; line 34 → 5 Apr). The user confirms each row. | Review |
| 15 | `DATE_NO_YEAR` | Date has no year | 27 (`14-Mar`, Airport cab) | No year in the date | Suggest the year of the neighbouring rows (2026) | Review |
| 16 | `DUPLICATE_SAME_AMOUNT` | Same expense logged twice with different wording | 5 & 6 (Marina Bites, 3200, same day, same payer) | Same date (±1 day), same amount, similar description | Show both rows side by side. Suggest keeping the one with notes (line 5). | Review |
| 17 | `DUPLICATE_CONFLICT` | Same event logged twice with different amounts and payers | 24 & 25 (Thalassa dinner: 2400 by Aisha, 2450 by Rohan) | Same date, similar description, amounts within 5% | Show both rows side by side. No default winner. Line 25's notes ("I think hers is wrong") are shown as a hint only. | Review |
| 18 | `NON_MEMBER_PARTICIPANT` | Someone in the split isn't in the group | 23 (Parasailing: "Dev's friend Kabir") | A participant name matches no member | Options: charge Kabir's share to Dev, or leave Kabir out and split again. To add Kabir as a guest instead, create a placeholder member for him on the Names step. | Review |
| 19 | `OUTSIDE_MEMBERSHIP` | A participant wasn't a member on that date | 36 (Groceries 4/2: Meera, who had left; notes say "oops Meera still in the group list") | Expense date is outside the participant's membership period | Suggest removing them and splitting again among the remaining participants. (Sam's request) | Review |
| 20 | `SPLIT_TYPE_CONFLICT` | Split type doesn't match the split details | 42 (Furniture: `equal` but has shares 1:1:1:1) | Split details given for an `equal` split | Shares of 1:1:1:1 are the same as equal, so suggest equal and note it. If the details differ from equal, the user picks. | Review |

### Safety checks (not in the sample file)

These catch a row that cannot be read as written. None of them fires on `expenses_export.csv`. Except where noted, each one blocks the row until a person edits or rejects it.

| Code | Problem |
|---|---|
| `INVALID_AMOUNT` | The amount is not a number |
| `INVALID_DATE` | The date matches no known format, or is not a real date |
| `INVALID_SPLIT` | An unknown split type, unreadable split details, a participant with no value, or exact amounts that don't add up to the total. A missing split type alone is not blocking: it suggests an equal split. |
| `INVALID_CURRENCY` | The currency is not a three-letter code |
| `MISSING_FX_RATE` | A foreign-currency row has no saved rate for its date; enter one when editing the row |

### Not anomalies (checked and accepted as valid)

| Lines | Row | Why it's fine |
|---|---|---|
| 12 | Aisha birthday cake, exact split without the payer | Splits add up to the total (700+400+400 = 1500). A payer doesn't have to be a participant. |
| 22 | Scooter rentals, shares 1:2:1:2 | Valid shares split |
| 35 | April rent, shares 2:1:1 | Valid; the notes explain why |
| 5, 19–27 | Dev in the Feb dinner and the Goa trip | Dev is a guest member with two membership periods (see open question 3 in [SCOPE.md](../SCOPE.md)) |

## Membership periods for the sample data

These must be set up before the import (or during it, when prompted). Dates marked "confirm" must be asked for, not assumed.

| Member | Joined | Left |
|---|---|---|
| Aisha, Rohan, Priya | before 2026-02-01 | n/a |
| Meera | before 2026-02-01 | end of March 2026 (confirm: the notes on line 33 say she moves out "Sunday" after 28 Mar, which is 29 Mar) |
| Dev (guest) | 2026-02-08 (confirm) | 2026-02-09 (confirm) |
| Dev (guest), Goa trip | 2026-03-08 | 2026-03-14 (confirm) |
| Sam | 2026-04-08 (confirm: "mid-April" in the brief, but his first row is 8 April) | n/a |

## Changing a policy

A policy change needs three updates together: this table, the matching rule in the importer, and its test. Record the reason in [DECISIONS.md](../DECISIONS.md).
