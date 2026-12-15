"""Group membership rules (DECISIONS.md D2, D13).

- Anyone who is or was a member of a group can read it.
- Current members can add and edit expenses and settlements.
- Admins (a current period with the ADMIN role) manage membership and imports.
- A participant must be a member on the expense date.
- One person's periods in a group must not overlap, and a period can't be
  shortened or removed if that would leave one of their expenses uncovered.
- A group always keeps at least one current admin.
"""

import datetime

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import activity
from .models import ActivityEvent, ExpenseShare, GroupMembership, Settlement, display_name


class MembershipError(ValueError):
    """A membership change that breaks a rule. The message is shown to the user."""


def active_on(on_date):
    """A filter for membership periods that include `on_date`."""
    return Q(joined_on__lte=on_date) & (Q(left_on__isnull=True) | Q(left_on__gte=on_date))


def group_ids_for(user):
    """Ids of every live group the user is or was a member of (a subquery)."""
    return GroupMembership.objects.filter(user=user, group__deleted_at__isnull=True).values('group_id')


def is_member_on(user, group, on_date):
    return GroupMembership.objects.filter(active_on(on_date), group=group, user=user).exists()


def is_current_member(user, group):
    return is_member_on(user, group, timezone.localdate())


def is_admin(user, group):
    return GroupMembership.objects.filter(
        active_on(timezone.localdate()), group=group, user=user, role=GroupMembership.Role.ADMIN
    ).exists()


def ever_member_ids(group):
    return set(GroupMembership.objects.filter(group=group).values_list('user_id', flat=True))


def not_members_on(group, users, on_date):
    """The users from `users` who were not members of `group` on `on_date`."""
    member_ids = set(
        GroupMembership.objects.filter(active_on(on_date), group=group, user__in=users)
        .values_list('user_id', flat=True)
    )
    return [user for user in users if user.pk not in member_ids]


def _covers(periods, on_date):
    return any(p.joined_on <= on_date and (p.left_on is None or on_date <= p.left_on) for p in periods)


def _validate(group, user, joined_on, left_on, exclude_id=None):
    """Check a new or changed period against the person's other periods and expenses."""
    if left_on is not None and left_on < joined_on:
        raise MembershipError("The leave date can't be before the join date.")

    others = list(GroupMembership.objects.filter(group=group, user=user).exclude(pk=exclude_id))
    far_future = datetime.date.max
    for other in others:
        if joined_on <= (other.left_on or far_future) and other.joined_on <= (left_on or far_future):
            ending = other.left_on.isoformat() if other.left_on else 'now'
            raise MembershipError(
                f"{display_name(user)} is already a member from {other.joined_on.isoformat()} "
                f"to {ending}. Periods can't overlap."
            )

    proposed = others + [GroupMembership(joined_on=joined_on, left_on=left_on)]
    _check_shares_covered(group, user, proposed)
    return others


def _check_shares_covered(group, user, periods):
    shares = (
        ExpenseShare.objects.filter(expense__group=group, expense__deleted_at__isnull=True, user=user)
        .select_related('expense')
        .order_by('expense__date')
    )
    uncovered = [share.expense for share in shares if not _covers(periods, share.expense.date)]
    if uncovered:
        listed = ', '.join(f"'{e.description}' on {e.date.isoformat()}" for e in uncovered[:3])
        more = f" and {len(uncovered) - 3} more" if len(uncovered) > 3 else ''
        raise MembershipError(
            f"{display_name(user)} is part of expenses outside these dates: {listed}{more}. "
            "Change those expenses first."
        )


def _check_admin_remains(group, changed_id=None, replacement=None):
    """After a change, the group must still have a current admin."""
    today = timezone.localdate()
    admins = GroupMembership.objects.filter(
        active_on(today), group=group, role=GroupMembership.Role.ADMIN
    ).exclude(pk=changed_id)
    still_admin = replacement is not None and (
        replacement.role == GroupMembership.Role.ADMIN
        and replacement.joined_on <= today
        and (replacement.left_on is None or today <= replacement.left_on)
    )
    if not admins.exists() and not still_admin:
        raise MembershipError("A group needs at least one current admin. Make someone else an admin first.")


@transaction.atomic
def add_period(group, user, joined_on, left_on=None, role=GroupMembership.Role.MEMBER, actor=None):
    _validate(group, user, joined_on, left_on)
    membership = GroupMembership.objects.create(
        group=group, user=user, joined_on=joined_on, left_on=left_on, role=role
    )
    activity.record(
        group, actor, ActivityEvent.Verb.CREATED, 'membership', membership.pk,
        summary=f"added {display_name(user)} as a member from {joined_on.isoformat()}",
        after=activity.snapshot_membership(membership),
    )
    return membership


@transaction.atomic
def update_period(membership, actor=None, **changes):
    group, user = membership.group, membership.user
    before = activity.snapshot_membership(membership)
    joined_on = changes.get('joined_on', membership.joined_on)
    left_on = changes.get('left_on', membership.left_on)
    role = changes.get('role', membership.role)

    _validate(group, user, joined_on, left_on, exclude_id=membership.pk)
    proposed = GroupMembership(joined_on=joined_on, left_on=left_on, role=role)
    _check_admin_remains(group, changed_id=membership.pk, replacement=proposed)

    membership.joined_on, membership.left_on, membership.role = joined_on, left_on, role
    membership.save(update_fields=['joined_on', 'left_on', 'role'])
    activity.record(
        group, actor, ActivityEvent.Verb.UPDATED, 'membership', membership.pk,
        summary=f"changed {display_name(user)}'s membership",
        before=before, after=activity.snapshot_membership(membership),
    )
    return membership


@transaction.atomic
def delete_period(membership, actor=None):
    group, user = membership.group, membership.user
    others = list(GroupMembership.objects.filter(group=group, user=user).exclude(pk=membership.pk))
    _check_shares_covered(group, user, others)
    has_payments = Settlement.objects.alive().filter(
        Q(from_user=user) | Q(to_user=user), group=group
    ).exists()
    if has_payments and not others:
        raise MembershipError(
            f"{display_name(user)} has payments recorded in this group, so they must keep at least one period."
        )
    _check_admin_remains(group, changed_id=membership.pk)

    before = activity.snapshot_membership(membership)
    pk = membership.pk
    membership.delete()
    activity.record(
        group, actor, ActivityEvent.Verb.DELETED, 'membership', pk,
        summary=f"removed a membership period for {display_name(user)}",
        before=before,
    )
