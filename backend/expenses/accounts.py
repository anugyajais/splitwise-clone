"""Sign-up, placeholder members and login by username or email (DECISIONS.md D15, D16)."""

import re

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Profile


@receiver(post_save, sender=User)
def ensure_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.get_or_create(
            user=instance, defaults={'display_name': instance.first_name or instance.username}
        )


def user_for_login(identifier):
    """The user a login identifier refers to: a username, or an email address."""
    identifier = (identifier or '').strip()
    if '@' in identifier:
        matches = list(User.objects.filter(email__iexact=identifier)[:2])
        # An email shared by two accounts is ambiguous, so it can't be used to log in.
        return matches[0] if len(matches) == 1 else None
    return User.objects.filter(username__iexact=identifier).first()


def _unique_username(base):
    base = re.sub(r'[^a-z0-9]+', '-', base.lower()).strip('-')[:20] or 'member'
    candidate, n = f"guest-{base}", 1
    while User.objects.filter(username=candidate).exists():
        n += 1
        candidate = f"guest-{base}-{n}"
    return candidate


@transaction.atomic
def create_placeholder(name):
    """A person added by name who has no login yet. They can't log in until claimed (Phase 2)."""
    name = name.strip()
    user = User(username=_unique_username(name))
    user.set_unusable_password()
    user.save()  # the post_save signal creates user.profile
    profile = user.profile
    profile.display_name, profile.is_placeholder = name, True
    profile.save(update_fields=['display_name', 'is_placeholder'])
    return user
