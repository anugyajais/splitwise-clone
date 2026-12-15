import datetime
from pathlib import Path

import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from expenses.models import Group, GroupMembership

SAMPLE_CSV = Path(__file__).resolve().parents[3] / 'expenses_export.csv'
JOINED = datetime.date(2026, 1, 1)
ADMIN, MEMBER = GroupMembership.Role.ADMIN, GroupMembership.Role.MEMBER


@pytest.fixture
def make_user(db):
    def _make(username, **extra):
        return User.objects.create_user(username=username, password='test-pass-123', **extra)
    return _make


@pytest.fixture
def aisha(make_user):
    return make_user('aisha')


@pytest.fixture
def rohan(make_user):
    return make_user('rohan')


@pytest.fixture
def priya(make_user):
    return make_user('priya')


@pytest.fixture
def outsider(make_user):
    """A logged-in user who belongs to none of the test groups."""
    return make_user('outsider')


@pytest.fixture
def make_group(db):
    def _make(name, members, admin=None, joined=JOINED, **fields):
        group = Group.objects.create(name=name, created_by=admin or members[0], **fields)
        for user in members:
            role = ADMIN if user == (admin or members[0]) else MEMBER
            GroupMembership.objects.create(group=group, user=user, joined_on=joined, role=role)
        return group
    return _make


@pytest.fixture
def flat(make_group, aisha, rohan):
    """A group where Aisha (admin) and Rohan are current members since 2026-01-01."""
    return make_group('Flat', [aisha, rohan])


@pytest.fixture
def client_for():
    def _client(user=None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user)
        return client
    return _client


@pytest.fixture
def sample_csv_bytes():
    return SAMPLE_CSV.read_bytes()
