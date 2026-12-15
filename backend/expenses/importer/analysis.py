"""Detect every anomaly in docs/import-anomalies.md and propose a fix for each row.

analyze_batch() is re-run whenever something it depends on changes (names
mapped, members added, a date run or row approved). It only rewrites rows that
are still undecided (CLEAN or NEEDS_REVIEW); decided rows feed it as context.

Each row ends up with:
  parsed['draft']     best-effort final values, used to pre-fill the edit form
  parsed['proposal']  the draft when every problem has a suggested fix, else None
  anomalies           [{code, message, handling, suggestion, blocking, resolved, options}]
A row is CLEAN when it has no REVIEW anomaly left open, else NEEDS_REVIEW.
"""

import re
from datetime import date as Date
from decimal import Decimal, InvalidOperation

from .. import money
from ..fx import lookup_rate
from ..models import GroupMembership, ImportRow, display_name
from . import dates
from .names import NameIndex, name_key
from .reading import REQUIRED_COLUMNS

AUTO, REVIEW = 'AUTO', 'REVIEW'
UNDECIDED = (ImportRow.Status.CLEAN, ImportRow.Status.NEEDS_REVIEW)

SPLIT_TYPES = {
    'equal': 'EQUAL', 'unequal': 'EXACT', 'exact': 'EXACT',
    'percentage': 'PERCENTAGE', 'percent': 'PERCENTAGE', 'share': 'SHARES', 'shares': 'SHARES',
}
GROUPED_NUMBER = re.compile(r'^-?\d{1,3}(,\d{3})+(\.\d+)?$')
DETAIL_PART = re.compile(r'^(.*?)[\s:=]+(-?\d+(?:\.\d+)?)\s*%?$')
SETTLEMENT_WORDS = re.compile(
    r'\b(paid\s+(\w+\s+)?back|pay(ing)?\s+(\w+\s+)?back|repaid|repay(ment)?|settle(d|ment)?|returned\s+money)\b',
    re.IGNORECASE,
)
REFUND_WORDS = {'refund', 'refunded', 'cancelled', 'canceled', 'cancellation', 'return', 'returned', 'reversal'}
STOPWORDS = {'at', 'the', 'a', 'an', 'for', 'of', 'and', 'in', 'on', 'to', 'from', 'with'}
DUPLICATE_DAYS = 1
CONFLICT_TOLERANCE = Decimal('0.05')
SIMILARITY = 0.6


def tokens(text):
    return {word for word in re.findall(r"[a-z0-9']+", (text or '').lower()) if word not in STOPWORDS}


def similarity(a, b):
    ta, tb = tokens(a), tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def _nice(iso):
    d = Date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b %Y')}"


class _Row:
    """Working state while analysing one row."""

    def __init__(self, row):
        self.row = row
        self.line = row.line_number
        self.cells = {column: (row.raw.get(column) or '') for column in REQUIRED_COLUMNS}
        self.anomalies = []
        self.values = {
            'kind': 'EXPENSE',
            'description': self.cells['description'].strip(),
            'notes': self.cells['notes'].strip(),
        }
        self.payer = None
        self.participants = []   # [(raw, User or None)]
        self.amount = None
        self.duplicate_of = None

    def add(self, code, message, handling=REVIEW, suggestion=None, blocking=False, resolved=False, **extra):
        self.anomalies.append({
            'code': code, 'message': message, 'handling': handling, 'suggestion': suggestion,
            'blocking': blocking, 'resolved': resolved, **extra,
        })

    @property
    def blocked(self):
        return any(a['blocking'] and not a['resolved'] for a in self.anomalies)


class _Context:
    def __init__(self, batch):
        self.batch = batch
        self.group = batch.group
        self.base = batch.group.base_currency
        self.names = NameIndex(batch.group)
        self.runs = batch.meta.get('date_runs', [])
        entries = [(r.line_number, dates.read(r.raw.get('date'))) for r in batch.rows.all()]
        self.dates = dates.resolve(entries, self.runs)
        self.periods = {}
        for m in GroupMembership.objects.filter(group=batch.group):
            self.periods.setdefault(m.user_id, []).append((m.joined_on, m.left_on))

    def member_on(self, user, iso):
        day = Date.fromisoformat(iso)
        return any(start <= day and (end is None or day <= end) for start, end in self.periods.get(user.pk, []))

    def run(self, run_id):
        return next((run for run in self.runs if run['id'] == run_id), None)


# --- Per-row detectors -----------------------------------------------------------------


def _check_date(work, ctx):
    raw = work.cells['date'].strip()
    info = ctx.dates[work.line]
    state, chosen, alternative = info['state'], info['date'], info['alternative']
    text = f"{work.values['description']} {work.values['notes']}"
    months = dates.months_mentioned(text)

    if state in ('EMPTY', 'INVALID'):
        message = "There's no date." if state == 'EMPTY' else f"'{raw}' isn't a date that can be read."
        work.add('INVALID_DATE', message, blocking=True)
        return
    if state == 'NO_YEAR':
        if chosen:
            work.add('DATE_NO_YEAR', f"'{raw}' has no year.",
                     suggestion=f"Use {_nice(chosen)}, the year of the rows around it")
        else:
            work.add('DATE_NO_YEAR', f"'{raw}' has no year, and no nearby row has one.", blocking=True)
        work.values['date'] = chosen
        return

    month_says_other = (
        alternative and months
        and Date.fromisoformat(chosen).month not in months
        and Date.fromisoformat(alternative).month in months
    )
    if state == 'BOUNDARY' or (state == 'RUN' and month_says_other):
        reason = 'the dates around it'
        if month_says_other:
            chosen, alternative, reason = alternative, chosen, 'the description'
        elif months and Date.fromisoformat(chosen).month in months:
            reason = 'the description'
        where = " It sits where the file switches date format." if state == 'BOUNDARY' else ''
        work.add('DATE_AMBIGUOUS', f"'{raw}' could be {_nice(chosen)} or {_nice(alternative)}.{where}",
                 suggestion=f"Use {_nice(chosen)}, which fits {reason}")
    elif state == 'RUN':
        run = ctx.run(info['run_id'])
        order = 'month first' if run['format'] == dates.MDY else 'day first'
        evidence = run['evidence_lines'][:3]
        because = (f" because of unambiguous dates on lines {', '.join(map(str, evidence))}"
                   if evidence else '')
        work.add(
            'DATE_FORMAT_MIXED',
            f"'{raw}' could be {_nice(chosen)} or {_nice(alternative)}. Lines {run['first_line']}-"
            f"{run['last_line']} are read {order}{because}.",
            suggestion=f"Use {_nice(chosen)}",
            resolved=bool(run['approved_by']),
            run_id=run['id'],
        )
    work.values['date'] = chosen


def _check_amount(work, ctx):
    raw = work.cells['amount'].strip()
    text = raw.replace(' ', '')
    if GROUPED_NUMBER.match(text):
        text = text.replace(',', '')
        work.add('THOUSANDS_SEPARATOR', f"Read '{raw}' as {text}.", handling=AUTO)
    try:
        amount = Decimal(text)
        if not amount.is_finite():
            raise InvalidOperation
    except InvalidOperation:
        work.add('INVALID_AMOUNT', f"'{raw}' isn't an amount." if raw else "There's no amount.", blocking=True)
        return
    if not money.has_at_most_two_decimals(amount):
        rounded = money.round_half_up(amount)
        work.add('EXCESS_PRECISION', f"{amount} has more than 2 decimal places.",
                 suggestion=f"Round it to {rounded}")
        amount = rounded
    if amount == 0:
        work.add('ZERO_AMOUNT', "The amount is 0.", suggestion="Skip this row (it stays in the report)")
        work.values['kind'] = 'SKIP'
    work.amount = amount
    work.values['amount'] = str(amount)


def _check_currency(work, ctx):
    raw = work.cells['currency'].strip()
    code = raw.upper()
    if not code:
        work.add('MISSING_CURRENCY', "There's no currency.", suggestion=f"Use {ctx.base}, the group's currency")
        code = ctx.base
    elif len(code) != 3 or not code.isalpha():
        work.add('INVALID_CURRENCY', f"'{raw}' isn't a currency code.", blocking=True)
        return
    work.values['currency'] = code
    work.values['fx_rate'] = None
    day = work.values.get('date')
    if code != ctx.base and day:
        rate = lookup_rate(code, ctx.base, Date.fromisoformat(day))
        if rate is not None:
            work.values['fx_rate'] = str(rate)
            work.add('FOREIGN_CURRENCY', f"Converted at 1 {code} = {rate.normalize():f} {ctx.base}, "
                     f"the saved rate for {_nice(day)}.", handling=AUTO)
        else:
            work.add('MISSING_FX_RATE', f"There's no saved {code} to {ctx.base} rate for {_nice(day)}.",
                     suggestion=None, blocking=True)


def _resolve_name(work, ctx, raw, role):
    match = ctx.names.match(raw)
    if match is None:
        return None
    if match.how == 'case':
        work.add('PAYER_NAME_CASE', f"Matched '{raw}' to {display_name(match.user)}.", handling=AUTO)
        return match.user
    if match.how == 'alias':
        work.add('PAYER_NAME_UNKNOWN', f"Matched '{raw}' to {display_name(match.user)} using this group's saved name match.",
                 resolved=True)
        return match.user
    if match.user:
        return match.user
    if match.suggestion:
        work.add('PAYER_NAME_UNKNOWN', f"'{raw}' doesn't match a member exactly.",
                 suggestion=f"It's {display_name(match.suggestion)}", raw_name=raw,
                 suggested_user_id=match.suggestion.pk)
        return match.suggestion
    if role == 'payer':
        work.add('PAYER_NAME_UNKNOWN', f"'{raw}' doesn't match any member.", blocking=True, raw_name=raw)
    else:
        work.add('NON_MEMBER_PARTICIPANT', f"'{raw}' isn't a member of this group.", blocking=True, raw_name=raw)
    return None


def _check_people(work, ctx):
    payer_raw = work.cells['paid_by']
    if not payer_raw.strip():
        work.add('MISSING_PAYER', "No one is recorded as the payer.", blocking=True)
    else:
        work.payer = _resolve_name(work, ctx, payer_raw, 'payer')
    for raw in work.cells['split_with'].split(';'):
        if raw.strip():
            work.participants.append((raw.strip(), _resolve_name(work, ctx, raw, 'participant')))
    work.values['paid_by'] = work.payer.pk if work.payer else None


def _parse_details(text):
    """'Rohan 700; Priya 400' -> {'rohan': Decimal(700), ...}; None if any part can't be read."""
    parts = [part.strip() for part in (text or '').split(';') if part.strip()]
    details = {}
    for part in parts:
        match = DETAIL_PART.match(part)
        if not match or not match[1].strip():
            return None
        details[name_key(match[1])] = Decimal(match[2])
    return details


def _settlement_values(work, other):
    work.values.update({
        'kind': 'SETTLEMENT', 'from_user': work.payer.pk, 'to_user': other.pk,
        'note': work.values['notes'],
    })


def _check_split(work, ctx):
    if work.values['kind'] == 'SKIP':
        return
    raw_type = work.cells['split_type'].strip().lower()
    split_type = SPLIT_TYPES.get(raw_type)
    if raw_type and not split_type:
        work.add('INVALID_SPLIT', f"'{work.cells['split_type']}' isn't a split type.", blocking=True)
        return

    known = [user for _, user in work.participants if user]
    single = len(work.participants) == 1 and known and work.payer and known[0] != work.payer
    positive = work.amount is not None and work.amount > 0
    text = f"{work.values['description']} {work.values['notes']}"
    if single and positive and (not split_type or SETTLEMENT_WORDS.search(text)):
        other = known[0]
        work.add('SETTLEMENT_AS_EXPENSE',
                 f"This looks like {display_name(work.payer)} paying {display_name(other)} back, not a shared expense.",
                 suggestion=f"Record it as a payment from {display_name(work.payer)} to {display_name(other)}")
        _settlement_values(work, other)
        return
    if single and positive:
        other = known[0]
        settlement = {**work.values, 'kind': 'SETTLEMENT', 'from_user': work.payer.pk, 'to_user': other.pk,
                      'note': work.values['notes']}
        work.add('PERSONAL_TRANSFER',
                 f"Only {display_name(other)} is in the split and {display_name(work.payer)} paid, so this looks "
                 "like a private payment between them rather than a group expense.",
                 blocking=True,
                 options=[
                     {'label': f"Record it as a payment from {display_name(work.payer)} to {display_name(other)}",
                      'values': settlement},
                     {'label': "Leave it out of the group", 'values': {'kind': 'SKIP'}},
                 ])
    if not split_type:
        if len(work.participants) > 1:
            work.add('INVALID_SPLIT', "There's no split type.", suggestion="Split it equally")
        split_type = 'EQUAL'

    details = _parse_details(work.cells['split_details'])
    if details is None:
        work.add('INVALID_SPLIT', f"The split details '{work.cells['split_details']}' can't be read.", blocking=True)
        details = {}

    entries = []
    for raw, user in work.participants:
        value = details.get(name_key(raw))
        if value is None and user is not None:
            value = next((v for k, v in details.items() if (m := ctx.names.match(k)) and m.user == user), None)
        entries.append((raw, user, value))

    if split_type == 'EQUAL' and details:
        values = [value for _, _, value in entries]
        listed = work.cells['split_details'].strip()
        if None not in values and len(set(values)) == 1:
            work.add('SPLIT_TYPE_CONFLICT', f"The split type is equal, but shares are also given ({listed}). "
                     "They're all the same, so it's the same split.", suggestion="Keep it as an equal split")
        else:
            draft = dict(work.values, split_type='SHARES',
                         splits=[{'user_id': u.pk if u else None, 'value': str(v) if v is not None else None}
                                 for _, u, v in entries])
            work.add('SPLIT_TYPE_CONFLICT', f"The split type is equal, but different shares are given ({listed}).",
                     blocking=True,
                     options=[{'label': 'Use the shares given', 'values': draft},
                              {'label': 'Split it equally', 'values': dict(work.values, split_type='EQUAL')}])
    elif split_type != 'EQUAL':
        missing = [raw for raw, _, value in entries if value is None]
        if missing:
            work.add('INVALID_SPLIT', f"No {split_type.lower()} value for {', '.join(missing)}.", blocking=True)
        elif split_type == 'PERCENTAGE':
            total = sum(value for _, _, value in entries)
            if total != 100:
                scaled = ', '.join(f"{raw} {(v * 100 / total).quantize(Decimal('0.01'))}%" for raw, _, v in entries)
                work.add('PERCENT_NOT_100', f"The percentages add up to {total.normalize():f}%, not 100%.",
                         suggestion=f"Scale them to 100% ({scaled})")
                split_type = 'SHARES'  # the same proportions, as weights
        elif split_type == 'EXACT' and work.amount is not None:
            total = sum(value for _, _, value in entries)
            if total != work.amount:
                work.add('INVALID_SPLIT', f"The amounts add up to {total}, not the total of {work.amount}.",
                         blocking=True)

    keep_values = split_type != 'EQUAL'
    work.values['split_type'] = split_type
    work.values['splits'] = [
        {'user_id': user.pk if user else None, 'value': str(value) if keep_values and value is not None else None}
        for _, user, value in entries
    ]
    _check_membership_dates(work, ctx)
    _offer_non_member_options(work)


def _offer_non_member_options(work):
    """For a non-member in an equal split (#18): leave them out, or charge their share to the payer.

    Adding them as a guest is done by matching the name to a new member instead.
    """
    unknown = [a for a in work.anomalies if a['code'] == 'NON_MEMBER_PARTICIPANT']
    known = [s for s in work.values['splits'] if s['user_id']]
    if not unknown or work.values['split_type'] != 'EQUAL' or not known:
        return
    names = ', '.join(a['raw_name'] for a in unknown)
    options = [{
        'label': f"Leave {names} out and split it among the others",
        'values': dict(work.values, splits=[dict(s, value=None) for s in known]),
    }]
    if work.payer:
        weights = {s['user_id']: 1 for s in known}
        weights[work.payer.pk] = weights.get(work.payer.pk, 0) + len(unknown)
        options.append({
            'label': f"Charge {names}'s share to {display_name(work.payer)}",
            'values': dict(work.values, split_type='SHARES',
                           splits=[{'user_id': uid, 'value': str(w)} for uid, w in weights.items()]),
        })
    for anomaly in unknown:
        anomaly['options'] = options


def _check_membership_dates(work, ctx):
    day = work.values.get('date')
    if not day:
        return
    if work.payer and not ctx.member_on(work.payer, day):
        work.add('OUTSIDE_MEMBERSHIP', f"{display_name(work.payer)} (the payer) wasn't a member on {_nice(day)}.",
                 blocking=True, user_ids=[work.payer.pk])
    users = {user.pk: user for _, user in work.participants if user}
    outside = [user for user in users.values() if not ctx.member_on(user, day)]
    if not outside:
        return
    names = ', '.join(display_name(user) for user in outside)
    remaining = [s for s in work.values['splits'] if s['user_id'] not in {u.pk for u in outside}]
    if work.values['split_type'] == 'EXACT' or not remaining:
        work.add('OUTSIDE_MEMBERSHIP', f"{names} wasn't a member on {_nice(day)}.", blocking=True,
                 user_ids=[u.pk for u in outside])
        return
    work.add('OUTSIDE_MEMBERSHIP', f"{names} wasn't a member on {_nice(day)}.",
             suggestion=f"Remove {names} and split it again among the others", user_ids=[u.pk for u in outside])
    work.values['splits'] = remaining


# --- Batch-level detectors -------------------------------------------------------------


def _decided_values(row):
    if row.status in (ImportRow.Status.APPROVED, ImportRow.Status.COMMITTED):
        return row.resolution
    return None


def _check_refunds(works, decided):
    """A negative amount reverses the earlier expense it refunds, in the same proportions (#5)."""
    ordered = sorted(list(works.values()) + list(decided.values()), key=lambda item: item['line'])
    for work in works.values():
        work = work['work']
        if work.amount is None or work.amount >= 0:
            continue
        wanted = tokens(work.values['description']) - REFUND_WORDS
        candidates = [
            item for item in ordered
            if item['line'] < work.line and wanted and wanted <= tokens(item['description'])
            and item.get('currency') == work.values.get('currency')
        ]
        if not candidates:
            work.add('NEGATIVE_AMOUNT', f"The amount is negative ({work.amount}), and no earlier expense matches it.",
                     blocking=True)
            continue
        original = candidates[-1]
        # An undecided original only counts once it has a complete proposal.
        source = original['values'] if original.get('ready', True) else None
        if not source or source.get('kind') != 'EXPENSE':
            work.add('NEGATIVE_AMOUNT', f"The amount is negative: a refund of '{original['description']}' "
                     f"(line {original['line']}). Decide line {original['line']} first; the refund mirrors its split.",
                     blocking=True, refund_of=original['line'])
            continue
        split_type, splits = source['split_type'], source['splits']
        if split_type == 'EXACT':  # a partial refund keeps the proportions, not the amounts
            split_type = 'SHARES'
        work.values['split_type'] = split_type
        work.values['splits'] = [dict(s) for s in splits]
        work.add('NEGATIVE_AMOUNT', f"The amount is negative: a refund of '{original['description']}' "
                 f"(line {original['line']}).",
                 suggestion=f"Reverse it in the same proportions as line {original['line']}",
                 refund_of=original['line'])


def _check_duplicates(works, decided):
    items = [i for i in list(works.values()) + list(decided.values())
             if i['values'] and i['values'].get('kind') == 'EXPENSE' and i['date'] and i['amount']]
    items.sort(key=lambda item: item['line'])
    for index, first in enumerate(items):
        for second in items[index + 1:]:
            gap = abs((Date.fromisoformat(first['date']) - Date.fromisoformat(second['date'])).days)
            if gap > DUPLICATE_DAYS or similarity(first['description'], second['description']) < SIMILARITY:
                continue
            a, b = first['amount'], second['amount']
            if a <= 0 or b <= 0:
                continue
            if a == b:
                keeper, other = sorted(
                    (first, second), key=lambda i: (not i['notes'], -len(i['description']), i['line'])
                )
                _flag_same(keeper, other)
            elif abs(a - b) <= CONFLICT_TOLERANCE * max(a, b):
                _flag_conflict(first, second)
                _flag_conflict(second, first)
            if 'work' in second:
                second['work'].duplicate_of = first['row']


def _flag_same(keeper, other):
    detail = 'which has notes' if keeper['notes'] else 'the earlier one'
    if 'work' in other:
        other['work'].add(
            'DUPLICATE_SAME_AMOUNT',
            f"Looks like the same expense as line {keeper['line']} ('{keeper['description']}'): "
            "same day, same amount.",
            suggestion=f"Skip this row and keep line {keeper['line']}, {detail}",
            other_line=keeper['line'],
        )
        other['work'].values['kind'] = 'SKIP'
        other['work'].values['skip_reason'] = f"Duplicate of line {keeper['line']}"
    if 'work' in keeper:
        keeper['work'].add(
            'DUPLICATE_SAME_AMOUNT',
            f"Line {other['line']} ('{other['description']}') looks like the same expense.",
            suggestion="Keep this row", other_line=other['line'],
        )


def _flag_conflict(this, other):
    if 'work' not in this:
        return
    work = this['work']
    hint = f" Its notes say: \"{other['notes']}\" (a hint only)." if other['notes'] else ''
    own_hint = f" This row's notes say: \"{this['notes']}\" (a hint only)." if this['notes'] else ''
    work.add(
        'DUPLICATE_CONFLICT',
        f"Line {other['line']} ('{other['description']}', {other['amount']} paid by {other['payer_name']}) "
        f"may be the same event with a different amount.{hint}{own_hint} There's no default: choose which to keep.",
        blocking=True, other_line=other['line'],
        options=[
            {'label': 'Keep this row', 'values': dict(work.values)},
            {'label': 'Skip this row', 'values': {'kind': 'SKIP', 'skip_reason': f"Duplicate of line {other['line']}"}},
        ],
    )


# --- Entry point -------------------------------------------------------------------------


def _summary(row, values, work=None):
    """What the batch-level detectors need to know about a row."""
    values = values or {}
    payer_name = work.cells['paid_by'].strip() if work else (row.raw.get('paid_by') or '').strip()
    amount = values.get('amount')
    return {
        'row': row, 'line': row.line_number, 'values': values,
        'description': values.get('description') or (row.raw.get('description') or '').strip(),
        'notes': values.get('notes') or (row.raw.get('notes') or '').strip(),
        'date': values.get('date'), 'amount': Decimal(amount) if amount else None,
        'currency': values.get('currency'), 'payer_name': payer_name,
    }


def analyze_batch(batch):
    ctx = _Context(batch)
    rows = list(batch.rows.all().order_by('line_number'))
    works, decided = {}, {}
    for row in rows:
        if row.status in UNDECIDED:
            work = _Row(row)
            _check_date(work, ctx)
            _check_amount(work, ctx)
            _check_currency(work, ctx)
            _check_people(work, ctx)
            _check_split(work, ctx)
            works[row.pk] = {**_summary(row, work.values, work), 'work': work, 'ready': not work.blocked}
        else:
            decided[row.pk] = _summary(row, _decided_values(row))

    _check_refunds(works, decided)
    _check_duplicates(works, decided)

    for item in works.values():
        work, row = item['work'], item['row']
        row.anomalies = work.anomalies
        draft = {key: value for key, value in work.values.items() if value is not None or key == 'fx_rate'}
        open_review = [a for a in work.anomalies if a['handling'] == REVIEW and not a['resolved']]
        row.parsed = {
            'date': ctx.dates[row.line_number]['date'],
            'date_state': ctx.dates[row.line_number]['state'],
            'draft': draft,
            'proposal': None if work.blocked else draft,
        }
        row.status = ImportRow.Status.NEEDS_REVIEW if open_review else ImportRow.Status.CLEAN
        row.duplicate_of = work.duplicate_of
    ImportRow.objects.bulk_update(
        [item['row'] for item in works.values()], ['anomalies', 'parsed', 'status', 'duplicate_of']
    )
    return batch
