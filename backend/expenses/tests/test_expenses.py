import datetime

import pytest

from expenses.models import Expense, ExpenseSplit, Group, GroupMember


def expense_payload(group, users, **overrides):
    payload = {
        'group': group.id,
        'amount': '100.00',
        'currency': 'INR',
        'description': 'Groceries',
        'split_type': 'EQUAL',
        'date': '2026-02-03',
        'splits': [{'user_id': u.id} for u in users],
    }
    payload.update(overrides)
    return payload


def test_create_equal_expense(client_for, flat, aisha, rohan):
    response = client_for(aisha).post(
        '/api/expenses/', expense_payload(flat, [aisha, rohan], currency='usd'), format='json'
    )

    assert response.status_code == 201, response.data
    assert response.data['payer']['username'] == 'aisha'
    assert response.data['currency'] == 'USD'
    assert response.data['date'] == '2026-02-03'
    assert sorted(s['owed_amount'] for s in response.data['splits']) == ['50.00', '50.00']


@pytest.mark.parametrize('split_type,inputs,expected', [
    ('UNEQUAL', [{'owed_amount': '70'}, {'owed_amount': '30'}], ['70.00', '30.00']),
    ('PERCENTAGE', [{'percentage': '25'}, {'percentage': '75'}], ['25.00', '75.00']),
    ('SHARE', [{'share': '1'}, {'share': '3'}], ['25.00', '75.00']),
])
def test_create_each_split_type(client_for, flat, aisha, rohan, split_type, inputs, expected):
    splits = [{'user_id': u.id, **extra} for u, extra in zip([aisha, rohan], inputs)]
    payload = expense_payload(flat, [], split_type=split_type, splits=splits)

    response = client_for(aisha).post('/api/expenses/', payload, format='json')

    assert response.status_code == 201, response.data
    owed = {s['user']['username']: s['owed_amount'] for s in response.data['splits']}
    assert [owed['aisha'], owed['rohan']] == expected


def test_missing_date_is_a_400_not_a_500(client_for, flat, aisha, rohan):
    payload = expense_payload(flat, [aisha, rohan])
    del payload['date']

    response = client_for(aisha).post('/api/expenses/', payload, format='json')

    assert response.status_code == 400
    assert 'date' in response.data


def test_invalid_split_saves_nothing(client_for, flat, aisha, rohan):
    """Previously the expense was saved even when its splits were rejected."""
    splits = [{'user_id': aisha.id, 'owed_amount': '10'}, {'user_id': rohan.id, 'owed_amount': '10'}]
    payload = expense_payload(flat, [], split_type='UNEQUAL', splits=splits)

    response = client_for(aisha).post('/api/expenses/', payload, format='json')

    assert response.status_code == 400
    assert 'splits' in response.data
    assert Expense.objects.count() == 0
    assert ExpenseSplit.objects.count() == 0


@pytest.mark.parametrize('overrides,field', [
    ({'amount': '0'}, 'amount'),
    ({'amount': '-30'}, 'amount'),
    ({'currency': 'RUPEES'}, 'currency'),
    ({'splits': []}, 'splits'),
])
def test_rejects_bad_input(client_for, flat, aisha, rohan, overrides, field):
    payload = expense_payload(flat, [aisha, rohan], **overrides)
    response = client_for(aisha).post('/api/expenses/', payload, format='json')
    assert response.status_code == 400
    assert field in response.data


def test_duplicate_participant_rejected(client_for, flat, aisha):
    response = client_for(aisha).post(
        '/api/expenses/', expense_payload(flat, [aisha, aisha]), format='json'
    )
    assert response.status_code == 400


def test_participants_must_be_group_members(client_for, flat, aisha, outsider):
    response = client_for(aisha).post(
        '/api/expenses/', expense_payload(flat, [aisha, outsider]), format='json'
    )
    assert response.status_code == 400
    assert 'outsider' in str(response.data['splits'])


def test_cannot_add_expense_to_someone_elses_group(client_for, flat, outsider):
    response = client_for(outsider).post(
        '/api/expenses/', expense_payload(flat, [outsider]), format='json'
    )
    assert response.status_code == 400
    assert 'group' in response.data


def test_former_member_cannot_add_expenses(client_for, flat, aisha, rohan):
    GroupMember.objects.filter(group=flat, user=rohan).update(left_date=datetime.date(2026, 3, 31))
    response = client_for(rohan).post(
        '/api/expenses/', expense_payload(flat, [aisha, rohan]), format='json'
    )
    assert response.status_code == 400


def test_expense_list_is_scoped_to_own_groups(client_for, flat, aisha, rohan, outsider):
    client_for(aisha).post('/api/expenses/', expense_payload(flat, [aisha, rohan]), format='json')
    other = Group.objects.create(name='Other')
    GroupMember.objects.create(group=other, user=outsider, joined_date=datetime.date(2026, 1, 1))
    client_for(outsider).post('/api/expenses/', expense_payload(other, [outsider]), format='json')

    assert [e['description'] for e in client_for(rohan).get('/api/expenses/').data] == ['Groceries']
    assert len(client_for(outsider).get('/api/expenses/').data) == 1


def test_only_payer_can_delete_and_edits_are_disabled(client_for, flat, aisha, rohan):
    created = client_for(aisha).post(
        '/api/expenses/', expense_payload(flat, [aisha, rohan]), format='json'
    ).data
    url = f"/api/expenses/{created['id']}/"

    assert client_for(rohan).delete(url).status_code == 403
    assert client_for(aisha).patch(url, {'amount': '1'}, format='json').status_code == 405
    assert client_for(aisha).delete(url).status_code == 204
