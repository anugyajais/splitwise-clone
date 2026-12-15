import { SPLIT_LABELS, formatDate, formatMoney, personName } from '../../utils/format';

export const CODE_LABELS = {
  MISSING_PAYER: 'No payer',
  SETTLEMENT_AS_EXPENSE: 'Repayment logged as an expense',
  PERSONAL_TRANSFER: 'Private payment',
  PERCENT_NOT_100: "Percentages don't add up",
  NEGATIVE_AMOUNT: 'Refund',
  ZERO_AMOUNT: 'Zero amount',
  MISSING_CURRENCY: 'No currency',
  FOREIGN_CURRENCY: 'Foreign currency',
  THOUSANDS_SEPARATOR: 'Comma in amount',
  EXCESS_PRECISION: 'Too many decimals',
  PAYER_NAME_CASE: 'Name spelling',
  PAYER_NAME_UNKNOWN: 'Unknown name',
  DATE_FORMAT_MIXED: 'Date format',
  DATE_AMBIGUOUS: 'Unclear date',
  DATE_NO_YEAR: 'No year',
  DUPLICATE_SAME_AMOUNT: 'Possible duplicate',
  DUPLICATE_CONFLICT: 'Conflicting duplicate',
  NON_MEMBER_PARTICIPANT: 'Not a member',
  OUTSIDE_MEMBERSHIP: 'Outside membership dates',
  SPLIT_TYPE_CONFLICT: "Split type doesn't match",
  INVALID_AMOUNT: 'Unreadable amount',
  INVALID_DATE: 'Unreadable date',
  INVALID_SPLIT: 'Unreadable split',
  INVALID_CURRENCY: 'Unreadable currency',
  MISSING_FX_RATE: 'No exchange rate',
};

export const STATUS_LABELS = {
  CLEAN: 'Ready',
  NEEDS_REVIEW: 'Needs review',
  APPROVED: 'Approved',
  REJECTED: 'Left out',
  COMMITTED: 'Imported',
};

export const statusBadge = (status, ui) =>
  ({
    CLEAN: ui.badgeOk,
    NEEDS_REVIEW: ui.badgeWarn,
    APPROVED: ui.badgeOk,
    REJECTED: ui.badgeBad,
    COMMITTED: ui.badge,
  })[status] || ui.badge;

export const RAW_COLUMNS = [
  'date', 'description', 'paid_by', 'amount', 'currency', 'split_type', 'split_with', 'split_details', 'notes',
];

// A one-line description of what a row will become in the ledger.
export function describeValues(values, peopleById) {
  if (!values) return 'Needs a decision before it can be imported.';
  const who = (id) => personName(peopleById[id]) || '?';
  if (values.kind === 'SKIP') return `Left out of the group${values.skip_reason ? ` (${values.skip_reason})` : ''}.`;
  const amount = values.amount ? formatMoney(values.amount, values.currency || 'INR') : '?';
  if (values.kind === 'SETTLEMENT') {
    return `Payment on ${formatDate(values.date)}: ${who(values.from_user)} paid ${who(values.to_user)} ${amount}.`;
  }
  const splits = values.splits || [];
  const shown = splits
    .map((s) => (values.split_type === 'EQUAL' || s.value == null ? who(s.user_id) : `${who(s.user_id)} ${Number(s.value)}`))
    .join(', ');
  const rate = values.fx_rate ? ` at ${Number(values.fx_rate)}` : '';
  return `Expense on ${formatDate(values.date)}: ${who(values.paid_by)} paid ${amount}${rate}, split ${
    (SPLIT_LABELS[values.split_type] || '').toLowerCase()} between ${shown}.`;
}
