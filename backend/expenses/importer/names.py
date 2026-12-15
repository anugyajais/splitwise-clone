"""Matching names in an import to group members (anomalies 11, 12 and 18).

Order: a saved NameAlias for the group, then an exact match ignoring case and
spaces (an automatic fix), then a close match (only ever a suggestion).
"""

import difflib
from dataclasses import dataclass

from django.contrib.auth.models import User

from ..models import GroupMembership, NameAlias, display_name


def name_key(raw):
    return ' '.join((raw or '').split()).lower()


@dataclass
class Match:
    raw: str
    user: User | None = None
    how: str | None = None        # 'exact', 'case', 'alias', or None when unmatched
    suggestion: User | None = None


class NameIndex:
    def __init__(self, group):
        memberships = GroupMembership.objects.filter(group=group).select_related('user__profile')
        self.members = {m.user_id: m.user for m in memberships}
        self.by_key = {}
        for user in self.members.values():
            for name in {display_name(user), user.username}:
                self.by_key.setdefault(name_key(name), set()).add(user.pk)
        self.aliases = {
            alias.raw_name: alias.user
            for alias in NameAlias.objects.filter(group=group).select_related('user__profile')
        }

    def match(self, raw):
        key = name_key(raw)
        if not key:
            return None
        if key in self.aliases:
            return Match(raw=raw, user=self.aliases[key], how='alias')
        ids = self.by_key.get(key, set())
        if len(ids) == 1:
            user = self.members[next(iter(ids))]
            # Only the name as members see it counts as exact; 'priya' for Priya is a logged fix.
            how = 'exact' if raw == display_name(user) else 'case'
            return Match(raw=raw, user=user, how=how)
        return Match(raw=raw, suggestion=self._close(key))

    def _close(self, key):
        """A single close member name: same first word ('Priya S' -> Priya) or a near spelling."""
        first = key.split()[0]
        candidates = {uid for k, uids in self.by_key.items() if k.split()[0] == first for uid in uids}
        if len(candidates) != 1:
            close = difflib.get_close_matches(key, list(self.by_key), n=2, cutoff=0.8)
            candidates = {uid for k in close for uid in self.by_key[k]}
        return self.members[next(iter(candidates))] if len(candidates) == 1 else None
