"""Creating, editing, deleting and restoring expenses and settlements.

Every change to the ledger goes through these functions, so the rules live in
one place and every change writes an ActivityEvent (DECISIONS.md D14, D18):
- the person making the change is a current member of the group;
- the payer and every participant are members on the expense date (D2);
- splits add up to the total exactly (D7, via money.py);
- the exchange rate into the group's base currency is saved on the record (D8);
- deleting is a soft delete, and can be undone.
"""

from dataclasses import dataclass, field
from datetime import date as Date
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone

from . import activity, membership, money
from .fx import lookup_rate
from .models import (
    ActivityEvent,
    Expense,
    ExpenseShare,
    Group,
    Settlement,
    Source,
    display_name,
)


class LedgerError(ValueError):
    """A change that breaks a ledger rule. `field` says which input is at fault."""

    def __init__(self, message, field=None):
        super().__init__(message)
        self.field = field


@dataclass
class ExpenseData:
    group: Group
    description: str
    date: Date
    amount: Decimal
    currency: str
    split_type: str
    payer: User
    # (user, value) in the order given; value as in money.compute_owed
    participants: list
    notes: str = ''
    fx_rate: Decimal | None = None


@dataclass
class SettlementData:
    group: Group
    from_user: User
    to_user: User
    amount: Decimal
    currency: str
    date: Date
    note: str = ''
    fx_rate: Decimal | None = None


@dataclass
class _Checked:
    fx_rate: Decimal
    owed: dict = field(default_factory=dict)


def format_amount(amount, currency):
    return f"{Decimal(amount):,.2f} {currency}"


def _require_current_member(actor, group):
    if not membership.is_current_member(actor, group):
        raise LedgerError("Only current members of this group can change its expenses and payments.")


def _clean_currency(currency):
    code = (currency or '').strip().upper()
    if len(code) != 3 or not code.isalpha():
        raise LedgerError("Use a 3-letter currency code such as INR or USD.", 'currency')
    return code


def _resolve_rate(group, currency, on_date, fx_rate):
    """The rate into the group's base currency: the one given, else the rate table's."""
    if currency == group.base_currency:
        if fx_rate is not None and Decimal(fx_rate) != 1:
            raise LedgerError(f"The rate must be 1 for amounts in {group.base_currency}.", 'fx_rate')
        return Decimal('1')
    if fx_rate is not None:
        if Decimal(fx_rate) <= 0:
            raise LedgerError("The exchange rate must be more than zero.", 'fx_rate')
        return Decimal(fx_rate)
    rate = lookup_rate(currency, group.base_currency, on_date)
    if rate is None:
        raise LedgerError(
            f"There's no saved {currency} to {group.base_currency} rate for {on_date.isoformat()}. "
            "Enter the rate you used.",
            'fx_rate',
        )
    return rate


def check_expense(data):
    """Validate ExpenseData without saving. Raises LedgerError; returns the rate and shares."""
    data.currency = _clean_currency(data.currency)
    data.description = (data.description or '').strip()
    if not data.description:
        raise LedgerError("Add a description.", 'description')
    amount = Decimal(data.amount)
    if amount == 0:
        raise LedgerError("The amount can't be zero.", 'amount')
    if not money.has_at_most_two_decimals(amount):
        raise LedgerError("Amounts can have at most 2 decimal places.", 'amount')

    users = [user for user, _ in data.participants]
    if len({user.pk for user in users}) != len(users):
        raise LedgerError("Each person can appear only once in a split.", 'splits')
    outside = membership.not_members_on(data.group, [data.payer, *users], data.date)
    if outside:
        names = ', '.join(sorted({display_name(user) for user in outside}))
        raise LedgerError(
            f"Not members of this group on {data.date.isoformat()}: {names}.",
            'paid_by' if outside == [data.payer] else 'splits',
        )

    try:
        owed = money.compute_owed(
            data.split_type,
            amount,
            [(user.pk, value) for user, value in data.participants],
            payer_id=data.payer.pk,
        )
    except money.SplitError as exc:
        raise LedgerError(str(exc), 'splits') from exc

    return _Checked(fx_rate=_resolve_rate(data.group, data.currency, data.date, data.fx_rate), owed=owed)


def _write_shares(expense, data, owed):
    stored_input = data.split_type != Expense.SplitType.EQUAL
    inputs = {user.pk: value for user, value in data.participants}
    user_ids = sorted(set(owed) | {data.payer.pk})
    ExpenseShare.objects.bulk_create(
        ExpenseShare(
            expense=expense,
            user_id=user_id,
            paid_amount=expense.amount if user_id == data.payer.pk else money.ZERO,
            owed_amount=owed.get(user_id, money.ZERO),
            split_input=Decimal(inputs[user_id]) if stored_input and user_id in inputs else None,
        )
        for user_id in user_ids
    )


@transaction.atomic
def create_expense(actor, data, source=Source.MANUAL, import_row=None):
    _require_current_member(actor, data.group)
    checked = check_expense(data)
    expense = Expense.objects.create(
        group=data.group,
        description=data.description,
        notes=data.notes or '',
        date=data.date,
        amount=Decimal(data.amount),
        currency=data.currency,
        fx_rate=checked.fx_rate,
        split_type=data.split_type,
        source=source,
        import_row=import_row,
        created_by=actor,
    )
    _write_shares(expense, data, checked.owed)
    verb = ActivityEvent.Verb.IMPORTED if source == Source.IMPORT else ActivityEvent.Verb.CREATED
    activity.record(
        data.group, actor, verb, 'expense', expense.pk,
        summary=f"added '{expense.description}' ({format_amount(expense.amount, expense.currency)})",
        after=activity.snapshot_expense(expense),
    )
    return expense


def expense_data_from(expense):
    """The current state of an expense as ExpenseData, used as the base for an edit."""
    shares = list(expense.shares.select_related('user').order_by('user_id'))
    payers = [share.user for share in shares if share.paid_amount]
    participants = [
        (share.user, share.split_input)
        for share in shares
        if share.owed_amount or share.split_input is not None
    ]
    return ExpenseData(
        group=expense.group,
        description=expense.description,
        notes=expense.notes,
        date=expense.date,
        amount=expense.amount,
        currency=expense.currency,
        fx_rate=expense.fx_rate,
        split_type=expense.split_type,
        payer=payers[0] if payers else None,
        participants=participants,
    )


@transaction.atomic
def update_expense(actor, expense, data):
    """Replace an expense's details and recalculate its shares."""
    if expense.deleted_at:
        raise LedgerError("This expense was deleted. Restore it before editing.")
    _require_current_member(actor, expense.group)
    data.group = expense.group
    checked = check_expense(data)
    before = activity.snapshot_expense(expense)

    expense.description = data.description
    expense.notes = data.notes or ''
    expense.date = data.date
    expense.amount = Decimal(data.amount)
    expense.currency = data.currency
    expense.fx_rate = checked.fx_rate
    expense.split_type = data.split_type
    expense.save()
    expense.shares.all().delete()
    _write_shares(expense, data, checked.owed)

    activity.record(
        expense.group, actor, ActivityEvent.Verb.UPDATED, 'expense', expense.pk,
        summary=f"edited '{expense.description}'",
        before=before, after=activity.snapshot_expense(expense),
    )
    return expense


@transaction.atomic
def delete_expense(actor, expense):
    if expense.deleted_at:
        return expense
    _require_current_member(actor, expense.group)
    expense.deleted_at = timezone.now()
    expense.save(update_fields=['deleted_at', 'updated_at'])
    activity.record(
        expense.group, actor, ActivityEvent.Verb.DELETED, 'expense', expense.pk,
        summary=f"deleted '{expense.description}' ({format_amount(expense.amount, expense.currency)})",
        before=activity.snapshot_expense(expense),
    )
    return expense


@transaction.atomic
def restore_expense(actor, expense):
    if not expense.deleted_at:
        return expense
    _require_current_member(actor, expense.group)
    # The membership rules may have changed while it was deleted: check again.
    check_expense(expense_data_from(expense))
    expense.deleted_at = None
    expense.save(update_fields=['deleted_at', 'updated_at'])
    activity.record(
        expense.group, actor, ActivityEvent.Verb.RESTORED, 'expense', expense.pk,
        summary=f"restored '{expense.description}'",
        after=activity.snapshot_expense(expense),
    )
    return expense


# --- Settlements ---------------------------------------------------------------


def check_settlement(data):
    """Validate SettlementData without saving. Raises LedgerError; returns the rate."""
    data.currency = _clean_currency(data.currency)
    amount = Decimal(data.amount)
    if amount <= 0:
        raise LedgerError("The amount must be more than zero.", 'amount')
    if not money.has_at_most_two_decimals(amount):
        raise LedgerError("Amounts can have at most 2 decimal places.", 'amount')
    if data.from_user.pk == data.to_user.pk:
        raise LedgerError("A payment needs two different people.", 'to_user')
    # Former members can still settle up after leaving, so any period counts.
    members = membership.ever_member_ids(data.group)
    for key, user in (('from_user', data.from_user), ('to_user', data.to_user)):
        if user.pk not in members:
            raise LedgerError(f"{display_name(user)} has never been a member of this group.", key)
    return _resolve_rate(data.group, data.currency, data.date, data.fx_rate)


def _settlement_summary(settlement, verb_text):
    return (
        f"{verb_text} a payment from {display_name(settlement.from_user)} to "
        f"{display_name(settlement.to_user)} ({format_amount(settlement.amount, settlement.currency)})"
    )


@transaction.atomic
def create_settlement(actor, data, source=Source.MANUAL, import_row=None):
    _require_current_member(actor, data.group)
    fx_rate = check_settlement(data)
    settlement = Settlement.objects.create(
        group=data.group,
        from_user=data.from_user,
        to_user=data.to_user,
        amount=Decimal(data.amount),
        currency=data.currency,
        fx_rate=fx_rate,
        date=data.date,
        note=data.note or '',
        source=source,
        import_row=import_row,
        created_by=actor,
    )
    verb = ActivityEvent.Verb.IMPORTED if source == Source.IMPORT else ActivityEvent.Verb.CREATED
    activity.record(
        data.group, actor, verb, 'settlement', settlement.pk,
        summary=_settlement_summary(settlement, 'recorded'),
        after=activity.snapshot_settlement(settlement),
    )
    return settlement


def settlement_data_from(settlement):
    return SettlementData(
        group=settlement.group,
        from_user=settlement.from_user,
        to_user=settlement.to_user,
        amount=settlement.amount,
        currency=settlement.currency,
        fx_rate=settlement.fx_rate,
        date=settlement.date,
        note=settlement.note,
    )


@transaction.atomic
def update_settlement(actor, settlement, data):
    if settlement.deleted_at:
        raise LedgerError("This payment was deleted. Restore it before editing.")
    _require_current_member(actor, settlement.group)
    data.group = settlement.group
    fx_rate = check_settlement(data)
    before = activity.snapshot_settlement(settlement)
    for name in ('from_user', 'to_user', 'amount', 'currency', 'date', 'note'):
        setattr(settlement, name, getattr(data, name))
    settlement.note = settlement.note or ''
    settlement.fx_rate = fx_rate
    settlement.save()
    activity.record(
        settlement.group, actor, ActivityEvent.Verb.UPDATED, 'settlement', settlement.pk,
        summary=_settlement_summary(settlement, 'edited'),
        before=before, after=activity.snapshot_settlement(settlement),
    )
    return settlement


@transaction.atomic
def delete_settlement(actor, settlement):
    if settlement.deleted_at:
        return settlement
    _require_current_member(actor, settlement.group)
    settlement.deleted_at = timezone.now()
    settlement.save(update_fields=['deleted_at', 'updated_at'])
    activity.record(
        settlement.group, actor, ActivityEvent.Verb.DELETED, 'settlement', settlement.pk,
        summary=_settlement_summary(settlement, 'deleted'),
        before=activity.snapshot_settlement(settlement),
    )
    return settlement


@transaction.atomic
def restore_settlement(actor, settlement):
    if not settlement.deleted_at:
        return settlement
    _require_current_member(actor, settlement.group)
    check_settlement(settlement_data_from(settlement))
    settlement.deleted_at = None
    settlement.save(update_fields=['deleted_at', 'updated_at'])
    activity.record(
        settlement.group, actor, ActivityEvent.Verb.RESTORED, 'settlement', settlement.pk,
        summary=_settlement_summary(settlement, 'restored'),
        after=activity.snapshot_settlement(settlement),
    )
    return settlement

