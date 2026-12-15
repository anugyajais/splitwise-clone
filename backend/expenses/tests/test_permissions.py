"""Acceptance criterion 4: someone outside a group can't read or change any of its data.

Every endpoint that names a group or one of its records returns 404 to an
outsider, so they can't even learn that it exists.
"""

import datetime
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from expenses import ledger
from expenses.importer import review
from expenses.models import GroupInvite, GroupMembership

HEADER = b'date,description,paid_by,amount,currency,split_type,split_with,split_details,notes\n'


@pytest.fixture
def world(flat, aisha, rohan):
    day = datetime.date(2026, 2, 3)
    expense = ledger.create_expense(aisha, ledger.ExpenseData(
        group=flat, description='Rent', date=day, amount=Decimal('100'), currency='INR',
        split_type='EQUAL', payer=aisha, participants=[(aisha, None), (rohan, None)],
    ))
    settlement = ledger.create_settlement(rohan, ledger.SettlementData(
        group=flat, from_user=rohan, to_user=aisha, amount=Decimal('50'), currency='INR', date=day,
    ))
    batch = review.create_batch(flat, aisha, 'x.csv', HEADER + b'2026-02-03,Tea,Aisha,10,INR,equal,Aisha;Rohan,,\n')
    return {
        'g': flat.id, 'e': expense.id, 's': settlement.id, 'b': batch.id,
        'r': batch.rows.get().id, 'm': GroupMembership.objects.get(group=flat, user=rohan).id,
    }


ENDPOINTS = [
    ('get', '/api/groups/{g}/'),
    ('patch', '/api/groups/{g}/'),
    ('delete', '/api/groups/{g}/'),
    ('get', '/api/groups/{g}/balances/'),
    ('get', '/api/groups/{g}/activity/'),
    ('get', '/api/groups/{g}/fx-rate/'),
    ('get', '/api/groups/{g}/members/'),
    ('post', '/api/groups/{g}/members/'),
    ('patch', '/api/groups/{g}/members/{m}/'),
    ('delete', '/api/groups/{g}/members/{m}/'),
    ('get', '/api/groups/{g}/invites/'),
    ('post', '/api/groups/{g}/invites/'),
    ('get', '/api/groups/{g}/imports/'),
    ('post', '/api/groups/{g}/imports/'),
    ('get', '/api/expenses/{e}/'),
    ('patch', '/api/expenses/{e}/'),
    ('put', '/api/expenses/{e}/'),
    ('delete', '/api/expenses/{e}/'),
    ('post', '/api/expenses/{e}/restore/'),
    ('get', '/api/settlements/{s}/'),
    ('patch', '/api/settlements/{s}/'),
    ('delete', '/api/settlements/{s}/'),
    ('post', '/api/settlements/{s}/restore/'),
    ('get', '/api/imports/{b}/'),
    ('get', '/api/imports/{b}/rows/'),
    ('post', '/api/imports/{b}/rows/{r}/approve/'),
    ('post', '/api/imports/{b}/rows/{r}/reject/'),
    ('post', '/api/imports/{b}/rows/{r}/reopen/'),
    ('post', '/api/imports/{b}/runs/0/approve/'),
    ('get', '/api/imports/{b}/names/'),
    ('post', '/api/imports/{b}/names/'),
    ('post', '/api/imports/{b}/reanalyze/'),
    ('post', '/api/imports/{b}/commit/'),
    ('post', '/api/imports/{b}/discard/'),
    ('get', '/api/imports/{b}/report/'),
]


@pytest.mark.parametrize('method,url', ENDPOINTS)
def test_outsider_gets_404(client_for, outsider, world, method, url):
    response = getattr(client_for(outsider), method)(url.format(**world), {}, format='json')
    assert response.status_code == 404, (method, url, response.status_code)


def test_outsider_lists_are_empty(client_for, outsider, world):
    client = client_for(outsider)
    for url in ('/api/groups/', '/api/expenses/', '/api/settlements/', '/api/imports/'):
        assert client.get(url).data == [], url
    assert client.get(f"/api/expenses/?group={world['g']}").data == []
    assert [u['username'] for u in client.get('/api/users/').data] == ['outsider']


def test_outsider_cannot_write_into_the_group(client_for, outsider, world, rohan):
    client = client_for(outsider)
    expense = client.post('/api/expenses/', {
        'group': world['g'], 'description': 'x', 'amount': '1', 'date': '2026-02-03',
        'splits': [{'user_id': rohan.id}], 'paid_by': rohan.id,
    }, format='json')
    settlement = client.post('/api/settlements/', {
        'group': world['g'], 'from_user': rohan.id, 'to_user': rohan.id, 'amount': '1', 'date': '2026-02-03',
    }, format='json')
    upload = client.post(f"/api/groups/{world['g']}/imports/",
                         {'file': SimpleUploadedFile('x.csv', HEADER)}, format='multipart')
    assert expense.status_code == 400
    assert settlement.status_code == 400
    assert upload.status_code == 404


def test_invite_is_the_only_way_in(client_for, outsider, flat, aisha):
    invite = GroupInvite.objects.create(
        group=flat, created_by=aisha,
        expires_at=datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1),
    )
    client = client_for(outsider)
    assert client.get(f'/api/groups/{flat.id}/').status_code == 404
    assert client.post(f'/api/invites/{invite.token}/accept/').status_code == 201
    assert client.get(f'/api/groups/{flat.id}/').status_code == 200
