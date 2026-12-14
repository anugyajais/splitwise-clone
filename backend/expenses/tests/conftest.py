import datetime
from pathlib import Path

import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from expenses.models import Group, GroupMember

SAMPLE_CSV = Path(__file__).resolve().parents[3] / 'expenses_export.csv'
JOINED = datetime.date(2026, 1, 1)


@pytest.fixture
def make_user(db):
    def _make(username):
        return User.objects.create_user(username=username, password='test-pass-123')
    return _make


@pytest.fixture
def aisha(make_user):
    return make_user('aisha')


@pytest.fixture
def rohan(make_user):
    return make_user('rohan')


@pytest.fixture
def outsider(make_user):
    """A logged-in user who belongs to none of the test groups."""
    return make_user('outsider')


@pytest.fixture
def flat(aisha, rohan):
    """A group where Aisha and Rohan are current members."""
    group = Group.objects.create(name='Flat', created_by=aisha)
    for user in (aisha, rohan):
        GroupMember.objects.create(group=group, user=user, joined_date=JOINED)
    return group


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
