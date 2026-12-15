"""Reviewing and committing an import (DECISIONS.md D1, D10-D12).

Nothing reaches the ledger until commit(), which writes every approved and
clean row in one transaction, or nothing at all.
"""

from datetime import date as Date
from decimal import Decimal, InvalidOperation

from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone

from .. import accounts, activity, ledger, membership
from ..models import ActivityEvent, ImportBatch, ImportRow, NameAlias, Source, display_name
from . import dates
from .analysis import UNDECIDED, analyze_batch
from .names import name_key
from .reading import read_upload


class ReviewError(ValueError):
    """A review action that can't be done. The message is shown to the user."""

    def __init__(self, message, details=None):
        super().__init__(message)
        self.details = details or []


def _require_open(batch):
    if batch.status != ImportBatch.Status.REVIEW:
        raise ReviewError(f"This import is {batch.get_status_display().lower()}; it can't be changed.")


# --- Upload ------------------------------------------------------------------------------


@transaction.atomic
def create_batch(group, user, filename, data):
    digest, raw_rows = read_upload(data)
    earlier = (
        ImportBatch.objects.filter(group=group, file_sha256=digest)
        .exclude(status=ImportBatch.Status.DISCARDED)
        .first()
    )
    if earlier:
        when = timezone.localtime(earlier.created_at).date().isoformat()
        state = 'committed' if earlier.status == ImportBatch.Status.COMMITTED else 'still in review'
        raise ReviewError(
            f"This file was already imported into this group on {when} and is {state} (import #{earlier.pk}). "
            "Discard that import first if you want to start again."
        )
    batch = ImportBatch.objects.create(group=group, uploaded_by=user, filename=filename[:255], file_sha256=digest)
    ImportRow.objects.bulk_create(ImportRow(batch=batch, line_number=line, raw=raw) for line, raw in raw_rows)
    entries = [(line, dates.read(raw.get('date'))) for line, raw in raw_rows]
    batch.meta = {'date_runs': dates.infer_runs(entries)}
    batch.save(update_fields=['meta'])
    analyze_batch(batch)
    return batch


# --- Turning approved values into ledger data -------------------------------------------


def _user(group, user_id, field):
    if user_id in (None, ''):
        raise ReviewError(f"Choose who for '{field}'.")
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        raise ReviewError(f"'{field}' must be a member.")
    if user_id not in membership.ever_member_ids(group):
        raise ReviewError(f"Everyone in '{field}' must be a member of this group.")
    return User.objects.select_related('profile').get(pk=user_id)


def _decimal(value, field):
    try:
        number = Decimal(str(value))
        if not number.is_finite():
            raise InvalidOperation
        return number
    except (InvalidOperation, TypeError, ValueError):
        raise ReviewError(f"'{field}' must be a number.")


def _date(value):
    try:
        return Date.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise ReviewError("The date must be a valid date (YYYY-MM-DD).")


def to_ledger_data(group, values):
    """('EXPENSE' | 'SETTLEMENT' | 'SKIP', ExpenseData | SettlementData | None)."""
    kind = (values or {}).get('kind', 'EXPENSE')
    if kind == 'SKIP':
        return kind, None
    rate = values.get('fx_rate')
    fx_rate = _decimal(rate, 'fx_rate') if rate not in (None, '') else None
    if kind == 'SETTLEMENT':
        return kind, ledger.SettlementData(
            group=group,
            from_user=_user(group, values.get('from_user'), 'from_user'),
            to_user=_user(group, values.get('to_user'), 'to_user'),
            amount=_decimal(values.get('amount'), 'amount'),
            currency=values.get('currency') or group.base_currency,
            date=_date(values.get('date')),
            note=values.get('note') or values.get('notes') or '',
            fx_rate=fx_rate,
        )
    if kind != 'EXPENSE':
        raise ReviewError(f"Unknown kind '{kind}'.")
    splits = values.get('splits') or []
    participants = [
        (_user(group, s.get('user_id'), 'splits'),
         _decimal(s['value'], 'splits') if s.get('value') not in (None, '') else None)
        for s in splits
    ]
    return kind, ledger.ExpenseData(
        group=group,
        description=values.get('description') or '',
        notes=values.get('notes') or '',
        date=_date(values.get('date')),
        amount=_decimal(values.get('amount'), 'amount'),
        currency=values.get('currency') or group.base_currency,
        split_type=values.get('split_type') or 'EQUAL',
        payer=_user(group, values.get('paid_by'), 'paid_by'),
        participants=participants,
        fx_rate=fx_rate,
    )


def validate_values(group, values):
    """Check final values against the same rules as a manual entry."""
    kind, data = to_ledger_data(group, values)
    try:
        if kind == 'EXPENSE':
            ledger.check_expense(data)
        elif kind == 'SETTLEMENT':
            ledger.check_settlement(data)
    except ledger.LedgerError as exc:
        raise ReviewError(str(exc))
    return kind


# --- Row actions ---------------------------------------------------------------------------


def _resolve(row, actor, status, resolution):
    row.status = status
    row.resolution = resolution
    row.resolved_by = actor
    row.resolved_at = timezone.now()
    row.save(update_fields=['status', 'resolution', 'resolved_by', 'resolved_at'])


@transaction.atomic
def approve_row(row, actor, values=None, choice=None):
    """Approve a row as suggested, with edited values, or by picking one of its options."""
    batch = row.batch
    _require_open(batch)
    if row.status not in UNDECIDED:
        raise ReviewError("This row has already been decided. Reopen it to change the decision.")

    if values is None:
        values = row.parsed.get('proposal')
        if values is None:
            raise ReviewError("This row needs a decision: edit it or reject it.")
        action = 'ACCEPTED_SUGGESTION'
    else:
        action = 'CHOSE_OPTION' if choice else 'EDITED'
    values = dict(values)

    kind = validate_values(batch.group, values)
    resolution = {**values, '_action': action}
    if choice:
        resolution['_choice'] = choice
    if action == 'ACCEPTED_SUGGESTION':
        _remember_suggested_names(row, actor)
    _resolve(row, actor, ImportRow.Status.REJECTED if kind == 'SKIP' else ImportRow.Status.APPROVED, resolution)
    analyze_batch(batch)
    return row


def _remember_suggested_names(row, actor):
    """Accepting 'Priya S is Priya' saves that match for the whole group (#12)."""
    for anomaly in row.anomalies:
        if anomaly['code'] == 'PAYER_NAME_UNKNOWN' and anomaly.get('suggested_user_id') and not anomaly['resolved']:
            NameAlias.objects.get_or_create(
                group=row.batch.group, raw_name=name_key(anomaly['raw_name']),
                defaults={'user_id': anomaly['suggested_user_id'], 'created_by': actor},
            )


@transaction.atomic
def reject_row(row, actor, reason=''):
    _require_open(row.batch)
    if row.status not in UNDECIDED:
        raise ReviewError("This row has already been decided. Reopen it to change the decision.")
    _resolve(row, actor, ImportRow.Status.REJECTED,
             {'kind': 'SKIP', 'skip_reason': reason or 'Rejected', '_action': 'REJECTED'})
    analyze_batch(row.batch)
    return row


@transaction.atomic
def reopen_row(row, actor):
    _require_open(row.batch)
    if row.status not in (ImportRow.Status.APPROVED, ImportRow.Status.REJECTED):
        raise ReviewError("Only approved or rejected rows can be reopened.")
    row.status = ImportRow.Status.NEEDS_REVIEW
    row.resolution = None
    row.resolved_by = None
    row.resolved_at = None
    row.save(update_fields=['status', 'resolution', 'resolved_by', 'resolved_at'])
    analyze_batch(row.batch)
    return row


@transaction.atomic
def approve_run(batch, run_id, actor, fmt=None):
    """Approve the date format for a whole run of rows, optionally switching it (#13)."""
    _require_open(batch)
    runs = batch.meta.get('date_runs', [])
    run = next((r for r in runs if r['id'] == run_id), None)
    if run is None:
        raise ReviewError("There's no such date run.")
    if fmt is not None:
        if fmt not in (dates.MDY, dates.DMY):
            raise ReviewError("The format must be MDY or DMY.")
        run['format'] = fmt
    run['approved_by'] = actor.pk
    run['approved_by_name'] = display_name(actor)
    run['approved_at'] = timezone.now().isoformat()
    batch.meta = {**batch.meta, 'date_runs': runs}
    batch.save(update_fields=['meta'])
    analyze_batch(batch)
    return run


# --- Names ------------------------------------------------------------------------------


def name_overview(batch):
    """Every distinct name in the file, how it matches, and the dates it appears on."""
    from .names import NameIndex
    index = NameIndex(batch.group)
    seen = {}
    for row in batch.rows.all():
        day = row.parsed.get('date')
        cells = [('payer', row.raw.get('paid_by') or '')]
        cells += [('participant', name) for name in (row.raw.get('split_with') or '').split(';')]
        for role, raw in cells:
            key = name_key(raw)
            if not key:
                continue
            entry = seen.setdefault(key, {'raw_names': set(), 'lines': [], 'as_payer': 0, 'dates': []})
            entry['raw_names'].add(raw.strip())
            entry['lines'].append(row.line_number)
            entry['as_payer'] += role == 'payer'
            if day:
                entry['dates'].append(day)

    periods = {}
    for m in batch.group.memberships.all():
        periods.setdefault(m.user_id, []).append((m.joined_on, m.left_on))

    overview = []
    for key, entry in sorted(seen.items()):
        match = index.match(next(iter(entry['raw_names'])))
        user = match.user if match else None
        days = sorted(entry['dates'])
        uncovered = []
        if user:
            for day in days:
                d = Date.fromisoformat(day)
                if not any(s <= d and (e is None or d <= e) for s, e in periods.get(user.pk, [])):
                    uncovered.append(day)
        overview.append({
            'key': key,
            'raw_names': sorted(entry['raw_names']),
            'lines': sorted(set(entry['lines'])),
            'as_payer': entry['as_payer'],
            'first_date': days[0] if days else None,
            'last_date': days[-1] if days else None,
            'user_id': user.pk if user else None,
            'how': match.how if match else None,
            'suggested_user_id': match.suggestion.pk if match and match.suggestion else None,
            'dates_outside_membership': sorted(set(uncovered)),
        })
    return overview


@transaction.atomic
def map_name(batch, actor, raw_name, user_id=None, create=None):
    """Match an imported name to a member, or create a placeholder member for it.

    `create` is {display_name, joined_on, left_on?} and adds a placeholder with
    that membership period. The match is saved for the group (NameAlias).
    """
    _require_open(batch)
    group = batch.group
    key = name_key(raw_name)
    if not key:
        raise ReviewError("Give the name as it appears in the file.")
    if (user_id is None) == (create is None):
        raise ReviewError("Either choose a member or create a new one.")
    if create is not None:
        name = (create.get('display_name') or raw_name).strip()
        try:
            joined_on = Date.fromisoformat(create['joined_on'])
            left_on = Date.fromisoformat(create['left_on']) if create.get('left_on') else None
        except (KeyError, TypeError, ValueError):
            raise ReviewError("Give a join date (and optional leave date) as YYYY-MM-DD.")
        user = accounts.create_placeholder(name)
        try:
            membership.add_period(group, user, joined_on, left_on, actor=actor)
        except membership.MembershipError as exc:
            raise ReviewError(str(exc))
    else:
        user = _user(group, user_id, 'user_id')
    NameAlias.objects.update_or_create(group=group, raw_name=key, defaults={'user': user, 'created_by': actor})
    analyze_batch(batch)
    return user


# --- Commit and discard -----------------------------------------------------------------


@transaction.atomic
def commit(batch, actor):
    batch = ImportBatch.objects.select_for_update().get(pk=batch.pk)
    _require_open(batch)
    if not membership.is_current_member(actor, batch.group):
        raise ReviewError("Only current members can commit an import.")
    analyze_batch(batch)
    rows = list(batch.rows.all().order_by('line_number'))
    pending = [row.line_number for row in rows if row.status == ImportRow.Status.NEEDS_REVIEW]
    if pending:
        raise ReviewError(
            f"{len(pending)} rows still need a decision.",
            [{'line': line, 'error': 'Needs review'} for line in pending],
        )

    errors, counts = [], {'expenses': 0, 'settlements': 0, 'skipped': 0}
    for row in rows:
        if row.status == ImportRow.Status.REJECTED:
            counts['skipped'] += 1
            continue
        values = row.resolution if row.status == ImportRow.Status.APPROVED else row.parsed.get('proposal')
        try:
            kind, data = to_ledger_data(batch.group, values)
            if kind == 'EXPENSE':
                ledger.create_expense(actor, data, source=Source.IMPORT, import_row=row)
                counts['expenses'] += 1
            elif kind == 'SETTLEMENT':
                ledger.create_settlement(actor, data, source=Source.IMPORT, import_row=row)
                counts['settlements'] += 1
            else:
                counts['skipped'] += 1
        except (ReviewError, ledger.LedgerError) as exc:
            errors.append({'line': row.line_number, 'error': str(exc)})
            continue
        row.status = ImportRow.Status.COMMITTED
        row.save(update_fields=['status'])

    if errors:
        # Raising rolls back everything written above: all or nothing (D12).
        raise ReviewError(f"{len(errors)} rows can't be saved, so nothing was imported.", errors)

    batch.status = ImportBatch.Status.COMMITTED
    batch.committed_by = actor
    batch.committed_at = timezone.now()
    batch.save(update_fields=['status', 'committed_by', 'committed_at'])
    activity.record(
        batch.group, actor, ActivityEvent.Verb.IMPORTED, 'import', batch.pk,
        summary=(f"imported {counts['expenses']} expenses and {counts['settlements']} payments "
                 f"from {batch.filename}"),
        after=counts,
    )
    return counts


@transaction.atomic
def discard(batch, actor):
    _require_open(batch)
    batch.status = ImportBatch.Status.DISCARDED
    batch.meta = {**batch.meta, 'discarded_by': actor.pk, 'discarded_at': timezone.now().isoformat()}
    batch.save(update_fields=['status', 'meta'])
    return batch
