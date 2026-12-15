"""The audit log (DECISIONS.md D14). Every change to a group's data writes one event."""

from datetime import date, datetime
from decimal import Decimal

from .models import ActivityEvent, display_name


def jsonable(value):
    """Turn model values into something JSONField can store."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    return value


def snapshot_expense(expense):
    return jsonable({
        'description': expense.description,
        'notes': expense.notes,
        'date': expense.date,
        'amount': expense.amount,
        'currency': expense.currency,
        'fx_rate': expense.fx_rate,
        'split_type': expense.split_type,
        'shares': [
            {
                'user_id': share.user_id,
                'name': display_name(share.user),
                'paid_amount': share.paid_amount,
                'owed_amount': share.owed_amount,
                'split_input': share.split_input,
            }
            for share in expense.shares.select_related('user__profile').order_by('user_id')
        ],
    })


def snapshot_settlement(settlement):
    return jsonable({
        'from_user_id': settlement.from_user_id,
        'from_name': display_name(settlement.from_user),
        'to_user_id': settlement.to_user_id,
        'to_name': display_name(settlement.to_user),
        'amount': settlement.amount,
        'currency': settlement.currency,
        'fx_rate': settlement.fx_rate,
        'date': settlement.date,
        'note': settlement.note,
    })


def snapshot_membership(membership):
    return jsonable({
        'user_id': membership.user_id,
        'name': display_name(membership.user),
        'role': membership.role,
        'joined_on': membership.joined_on,
        'left_on': membership.left_on,
    })


def record(group, actor, verb, target_type, target_id=None, summary='', before=None, after=None):
    return ActivityEvent.objects.create(
        group=group,
        actor=actor,
        verb=verb,
        target_type=target_type,
        target_id=target_id,
        summary=summary[:255],
        before=before,
        after=after,
    )
