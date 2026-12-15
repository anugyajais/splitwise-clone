# Data model

The target relational schema for the MVP (PostgreSQL in production, SQLite for local development). Section 3 lists how it differs from the code today. The reasons behind each choice are in [DECISIONS.md](../DECISIONS.md).

## 1. Conventions

- **Money** is stored as `Decimal(12, 2)` in the stated currency. Never use floats. All money calculations go through one module (`expenses/money.py`).
- **Currency** is an ISO 4217 code (`INR`, `USD`).
- **Financial records are never hard-deleted.** Expenses, settlements and imports carry `deleted_at`. Foreign keys to `User` from financial tables use `PROTECT`, not `CASCADE`.
- Every table has `created_at`. Editable tables also have `updated_at` and `created_by`.

## 2. Tables

### Identity

**User** (Django built-in) plus **Profile** (one to one)
| Field | Notes |
|---|---|
| `display_name` | The name shown in groups |
| `is_placeholder` | True for people added by name who have no login yet (stored with an unusable password) |
| `default_currency` | Defaults to `INR` |

### Groups

**Group**
| Field | Notes |
|---|---|
| `name` | |
| `base_currency` | Every balance is shown in this currency |
| `simplify_debts` | bool, default true |
| `created_by` | FK User |

**GroupMembership**: one row per period of membership
| Field | Notes |
|---|---|
| `group`, `user` | FKs |
| `role` | `ADMIN` or `MEMBER` |
| `joined_on` | date |
| `left_on` | date, nullable (null means still a member) |

Rule: one user's periods in a group must not overlap (checked in the service layer). "Member on date D" means `joined_on <= D` and (`left_on` is null or `D <= left_on`).

**GroupInvite**
| Field | Notes |
|---|---|
| `group`, `created_by` | FKs |
| `token` | unique, random |
| `expires_at`, `used_by`, `used_at` | |

### Ledger

**Expense**
| Field | Notes |
|---|---|
| `group` | FK, required |
| `description`, `notes` | |
| `date` | when the expense happened, not when it was entered |
| `amount`, `currency` | the original amount as paid |
| `fx_rate` | Decimal(18, 8): 1 unit of `currency` in the group's base currency. 1 when the currencies are the same. **Saved when the expense is recorded.** |
| `split_type` | `EQUAL`, `EXACT`, `PERCENTAGE` or `SHARES` |
| `source` | `MANUAL` or `IMPORT` |
| `import_row` | FK ImportRow, nullable |
| `created_by`, `updated_at`, `deleted_at` | |

**ExpenseShare**: one row per person involved (payer, participant or both)
| Field | Notes |
|---|---|
| `expense`, `user` | unique together |
| `paid_amount` | how much this person paid, in the expense currency |
| `owed_amount` | how much of the cost this person bears, in the expense currency |
| `split_input` | what the user entered: the exact amount, percentage or share count. Null for `EQUAL`. Kept so the expense can be edited and the split recalculated. |

Rules (checked in the service layer and by tests):
`sum(paid_amount) == amount` and `sum(owed_amount) == amount`, exactly. Every share's user must be a member on `expense.date`.
A person's effect on balances from one expense is `paid_amount − owed_amount`.

**Settlement**
| Field | Notes |
|---|---|
| `group` | FK |
| `from_user`, `to_user` | the person who paid, and the person who received the money |
| `amount`, `currency`, `fx_rate` | same rules as Expense |
| `date`, `note` | |
| `source`, `import_row` | as on Expense |
| `created_by`, `updated_at`, `deleted_at` | |

Effect on balances: `from_user` +amount, `to_user` −amount.

**FxRate**: the reference table used to pre-fill `fx_rate`
| Field | Notes |
|---|---|
| `from_currency`, `to_currency`, `date` | unique together |
| `rate`, `source` | entered manually for the MVP (see the decision log) |

### Import

**ImportBatch**
| Field | Notes |
|---|---|
| `group`, `uploaded_by` | FKs |
| `filename`, `file_sha256` | the hash detects the same file being imported twice |
| `status` | `REVIEW`, `COMMITTED` or `DISCARDED` |
| `meta` | JSON: the date runs the importer inferred (lines, format, evidence) and who approved each one |
| `committed_at`, `committed_by` | |

**ImportRow**
| Field | Notes |
|---|---|
| `batch` | FK |
| `line_number` | line in the original file |
| `raw` | JSON: the original cells exactly as read |
| `parsed` | JSON: the importer's normalised reading |
| `anomalies` | JSON list of `{code, message, handling: AUTO or REVIEW, suggestion, blocking, resolved}`, plus `options` where the user must choose and `other_line` for duplicates; codes come from [import-anomalies.md](import-anomalies.md) |
| `status` | `CLEAN`, `NEEDS_REVIEW`, `APPROVED`, `REJECTED` or `COMMITTED` |
| `resolution` | JSON: the final values the user approved |
| `resolved_by`, `resolved_at` | |
| `duplicate_of` | FK ImportRow, nullable: links possible duplicates |

**NameAlias**: remembers how imported names map to people
| Field | Notes |
|---|---|
| `group`, `raw_name` | unique together; `raw_name` stored trimmed and lowercased |
| `user` | FK |

### Audit

**ActivityEvent**
| Field | Notes |
|---|---|
| `group`, `actor` | FKs |
| `verb` | `CREATED`, `UPDATED`, `DELETED`, `RESTORED` or `IMPORTED` |
| `target_type`, `target_id` | |
| `summary` | one readable line for the activity feed, e.g. "added 'Groceries' (100.00 INR)" |
| `before`, `after` | JSON snapshots |

## 3. Changes from the current schema

| Current | Target | Why |
|---|---|---|
| `Expense.payer` (one payer, always the logged-in user) | `ExpenseShare.paid_amount` | Any member can be the payer, and more than one payer is possible later without another migration |
| `ExpenseSplit.owed_amount` | `ExpenseShare.owed_amount` + `split_input` | Keeps what the user entered, so edits recalculate correctly |
| Split type `UNEQUAL` | `EXACT` | Clearer name |
| `Expense.group` nullable | required | Every expense belongs to a group in the MVP |
| No exchange rate stored | `fx_rate` on Expense and Settlement | Old balances must not change when rates change |
| `Settlement.payer`/`payee`, no notes | `from_user`/`to_user`, `note`, `source` | Clearer names; imported settlements can be traced back |
| `GroupMember.joined_date`/`left_date`, one row per user | `GroupMembership` with `role`, several periods allowed | Guests can visit more than once; admins are needed for permissions |
| `StagedExpense` shared by everyone and wiped on each upload | `ImportBatch` + `ImportRow` | Imports belong to a group and an uploader, survive later uploads, and can be committed atomically |
| `on_delete=CASCADE` to User on financial records | `PROTECT` + soft delete | Deleting a user must not erase ledger history |
| No audit log | `ActivityEvent` | Edit history, the activity feed and approval of changes |

## 4. Balance calculation (reference)

For a member *m* in a group with base currency *B*:

```
net(m) = Σ over the group's non-deleted expenses e:      base(e, paid_amount(m)) − base(e, owed_amount(m))
       + Σ over non-deleted settlements s where m is from_user: base(s.amount)
       − Σ over non-deleted settlements s where m is to_user:   base(s.amount)
```

`net(m) > 0` means *m* is owed money; `net(m) < 0` means *m* owes money. The sum of `net` over all members is exactly 0.

Converting to the base currency: the expense total is converted once (`amount × fx_rate`, rounded half-up to 2 decimals). That base total is then divided among the shares with the same largest-remainder rule used for splits. This keeps the base-currency shares adding up to exactly the base total, so balances always sum to zero.

The breakdown for *m* is exactly the list of terms in the sum above. Each term shows the expense or settlement, its date, the original currency amount, the rate and the base amount.
