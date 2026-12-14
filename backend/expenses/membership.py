"""Group membership queries used for access control (DECISIONS.md D13).

Phase 0 rule: anyone who has ever been in a group can read it; only current
members can add to it. Checking that expense participants were members on the
expense date (D2) is Phase 1.
"""
from django.db.models import Q
from django.utils import timezone

from .models import GroupMember


def group_ids_for(user):
    """Ids of every group the user is or was a member of (a subquery)."""
    return GroupMember.objects.filter(user=user).values('group_id')


def is_current_member(user, group, on_date=None):
    on_date = on_date or timezone.localdate()
    return GroupMember.objects.filter(
        Q(left_date__isnull=True) | Q(left_date__gte=on_date),
        group=group,
        user=user,
        joined_date__lte=on_date,
    ).exists()
