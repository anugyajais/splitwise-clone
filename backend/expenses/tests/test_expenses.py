import datetime
from decimal import Decimal

import pytest

from expenses.models import ActivityEvent, Expense, ExpenseShare, FxRate, GroupMembership


def payload(group, users, **overrides):
    data = {
        'group': group.id,
        'amount': '100.00',
        'description': 'Groceries',
        'split_type': 'EQUAL',
        'date': '2026-02-03',
        'splits': [{'user_id': u.id} for u in users],
    }
    data.update(overrides)
    return data


def shares_by_name(response):
    return {
        s['user']['username']: (s['paid_amount'], s['owed_amount'])
        for s in response.data['shares']
    }


def test_create_equal_expense_defaults_payer_and_currency(client_for, flat, aisha, rohan):
    response = client_for(aisha).post('/api/expenses/', payload(flat, [aisha, rohan]), format='json')

    assert response.status_code == 201, response.data
    assert response.data['paid_by']['username'] == 'aisha'
    assert response.data['currency'] == 'INR'
    assert response.data['fx_rate'] == '1.00000000'
    assert shares_by_name(response) == {'aisha': ('100.00', '50.00'), 'rohan': ('0.00', '50.00')}


def test_equal_split_adds_up_exactly(client_for, make_group, aisha, rohan, priya):
    group = make_group('Three', [aisha, rohan, priya])
    response = client_for(aisha).post(
        '/api/expenses/', payload(group, [aisha, rohan, priya], paid_by=rohan.id), format='json'
    )
    assert response.status_code == 201, response.data
    owed = {name: owed for name, (_, owed) in shares_by_name(response).items()}
    assert owed == {'aisha': '33.33', 'rohan': '33.34', 'priya': '33.33'}  # payer gets the paisa


def test_any_member_can_be_the_payer(client_for, flat, aisha, rohan):
    response = client_for(aisha).post(
        '/api/expenses/', payload(flat, [aisha], paid_by=rohan.id), format='json'
    )
    assert response.status_code == 201, response.data
    assert response.data['paid_by']['username'] == 'rohan'
    assert shares_by_name(response) == {'aisha': ('0.00', '100.00'), 'rohan': ('100.00', '0.00')}


@pytest.mark.parametrize('split_type,values,expected', [
    ('EXACT', ['70', '30'], ['70.00', '30.00']),
    ('PERCENTAGE', ['25', '75'], ['25.00', '75.00']),
    ('SHARES', ['1', '3'], ['25.00', '75.00']),
])
def test_each_split_type(client_for, flat, aisha, rohan, split_type, values, expected):
    splits = [{'user_id': u.id, 'value': v} for u, v in zip([aisha, rohan], values)]
    response = client_for(aisha).post(
        '/api/expenses/', payload(flat, [], split_type=split_type, splits=splits), format='json'
    )
    assert response.status_code == 201, response.data
    owed = {s['user']['username']: s['owed_amount'] for s in response.data['shares']}
    assert [owed['aisha'], owed['rohan']] == expected
    inputs = {s['user']['username']: s['split_input'] for s in response.data['shares']}
    assert Decimal(inputs['aisha']) == Decimal(values[0])


def test_invalid_split_saves_nothing(client_for, flat, aisha, rohan):
    splits = [{'user_id': aisha.id, 'value': '10'}, {'user_id': rohan.id, 'value': '10'}]
    response = client_for(aisha).post(
        '/api/expenses/', payload(flat, [], split_type='EXACT', splits=splits), format='json'
    )
    assert response.status_code == 400
    assert 'add up to 20.00' in str(response.data['splits'])
    assert Expense.objects.count() == 0
    assert ExpenseShare.objects.count() == 0
    assert ActivityEvent.objects.count() == 0


@pytest.mark.parametrize('overrides,field', [
    ({'amount': '0'}, 'amount'),
    ({'amount': '-30'}, 'amount'),
    ({'amount': '10.005'}, 'amount'),
    ({'currency': 'RUPEES'}, 'currency'),
    ({'splits': []}, 'splits'),
    ({'description': ''}, 'description'),
    ({'split_type': 'UNEQUAL'}, 'split_type'),
])
def test_rejects_bad_input(client_for, flat, aisha, rohan, overrides, field):
    response = client_for(aisha).post('/api/expenses/', payload(flat, [aisha, rohan], **overrides), format='json')
    assert response.status_code == 400
    assert field in response.data


def test_missing_date_is_a_400(client_for, flat, aisha, rohan):
    data = payload(flat, [aisha, rohan])
    del data['date']
    response = client_for(aisha).post('/api/expenses/', data, format='json')
    assert response.status_code == 400
    assert 'date' in response.data


def test_duplicate_participant_rejected(client_for, flat, aisha):
    response = client_for(aisha).post('/api/expenses/', payload(flat, [aisha, aisha]), format='json')
    assert response.status_code == 400
    assert 'only once' in str(response.data)


def test_participants_must_be_group_members(client_for, flat, aisha, outsider):
    response = client_for(aisha).post('/api/expenses/', payload(flat, [aisha, outsider]), format='json')
    assert response.status_code == 400
    assert 'splits' in response.data


def test_participants_must_be_members_on_the_expense_date(client_for, flat, aisha, rohan):
    """Sam's rule: March electricity can't land on someone who joined in April."""
    GroupMembership.objects.filter(group=flat, user=rohan).update(joined_on=datetime.date(2026, 4, 8))

    march = client_for(aisha).post('/api/expenses/', payload(flat, [aisha, rohan], date='2026-03-18'), format='json')
    april = client_for(aisha).post('/api/expenses/', payload(flat, [aisha, rohan], date='2026-04-12'), format='json')

    assert march.status_code == 400
    assert 'Not members of this group on 2026-03-18: rohan' in str(march.data['splits'])
    assert april.status_code == 201


def test_payer_must_be_a_member_on_the_expense_date(client_for, flat, aisha, rohan):
    GroupMembership.objects.filter(group=flat, user=rohan).update(left_on=datetime.date(2026, 3, 29))
    response = client_for(aisha).post(
        '/api/expenses/', payload(flat, [aisha], paid_by=rohan.id, date='2026-04-02'), format='json'
    )
    assert response.status_code == 400
    assert 'paid_by' in response.data


def test_outsider_cannot_add_to_a_group(client_for, flat, outsider):
    response = client_for(outsider).post('/api/expenses/', payload(flat, [outsider]), format='json')
    assert response.status_code == 400
    assert 'group' in response.data


def test_former_member_cannot_add_expenses(client_for, flat, aisha, rohan):
    GroupMembership.objects.filter(group=flat, user=rohan).update(left_on=datetime.date(2026, 3, 31))
    response = client_for(rohan).post('/api/expenses/', payload(flat, [aisha, rohan]), format='json')
    assert response.status_code == 400


def test_foreign_currency_uses_saved_rate(client_for, flat, aisha, rohan):
    FxRate.objects.create(from_currency='USD', to_currency='INR', date=datetime.date(2026, 3, 1), rate=Decimal('83.25'))
    response = client_for(aisha).post(
        '/api/expenses/', payload(flat, [aisha, rohan], currency='usd', amount='84', date='2026-03-10'), format='json'
    )
    assert response.status_code == 201, response.data
    assert response.data['currency'] == 'USD'
    assert response.data['fx_rate'] == '83.25000000'
    assert response.data['base_amount'] == '6993.00'


def test_foreign_currency_without_rate_asks_for_one(client_for, flat, aisha, rohan):
    response = client_for(aisha).post(
        '/api/expenses/', payload(flat, [aisha, rohan], currency='USD'), format='json'
    )
    assert response.status_code == 400
    assert 'fx_rate' in response.data

    manual = client_for(aisha).post(
        '/api/expenses/', payload(flat, [aisha, rohan], currency='USD', fx_rate='84'), format='json'
    )
    assert manual.status_code == 201
    assert manual.data['fx_rate'] == '84.00000000'


def test_saved_rate_does_not_change_when_table_changes(client_for, flat, aisha, rohan):
    rate = FxRate.objects.create(from_currency='USD', to_currency='INR', date=datetime.date(2026, 1, 1), rate=Decimal('80'))
    created = client_for(aisha).post(
        '/api/expenses/', payload(flat, [aisha, rohan], currency='USD'), format='json'
    ).data
    rate.rate = Decimal('90')
    rate.save()
    edited = client_for(aisha).patch(f"/api/expenses/{created['id']}/", {'description': 'Food'}, format='json')
    assert edited.data['fx_rate'] == '80.00000000'


def test_edit_recalculates_shares_from_stored_inputs(client_for, flat, aisha, rohan):
    splits = [{'user_id': aisha.id, 'value': '1'}, {'user_id': rohan.id, 'value': '3'}]
    created = client_for(aisha).post(
        '/api/expenses/', payload(flat, [], split_type='SHARES', splits=splits), format='json'
    ).data

    response = client_for(rohan).patch(f"/api/expenses/{created['id']}/", {'amount': '200'}, format='json')

    assert response.status_code == 200, response.data
    assert shares_by_name(response) == {'aisha': ('200.00', '50.00'), 'rohan': ('0.00', '150.00')}
    event = ActivityEvent.objects.filter(verb='UPDATED').get()
    assert event.actor == rohan
    assert event.before['amount'] == '100.00'
    assert event.after['amount'] == '200.00'


def test_edit_can_change_payer_and_participants(client_for, make_group, aisha, rohan, priya):
    group = make_group('Three', [aisha, rohan, priya])
    created = client_for(aisha).post('/api/expenses/', payload(group, [aisha, rohan]), format='json').data
    response = client_for(aisha).put(
        f"/api/expenses/{created['id']}/",
        payload(group, [rohan, priya], paid_by=priya.id, amount='90'),
        format='json',
    )
    assert response.status_code == 200, response.data
    assert shares_by_name(response) == {'priya': ('90.00', '45.00'), 'rohan': ('0.00', '45.00')}


def test_invalid_edit_changes_nothing(client_for, flat, aisha, rohan):
    created = client_for(aisha).post('/api/expenses/', payload(flat, [aisha, rohan]), format='json').data
    response = client_for(aisha).patch(
        f"/api/expenses/{created['id']}/", {'split_type': 'PERCENTAGE'}, format='json'
    )
    assert response.status_code == 400
    assert Expense.objects.get().split_type == 'EQUAL'
    assert ExpenseShare.objects.count() == 2


def test_delete_is_soft_and_restorable(client_for, flat, aisha, rohan):
    created = client_for(aisha).post('/api/expenses/', payload(flat, [aisha, rohan]), format='json').data
    url = f"/api/expenses/{created['id']}/"
    client = client_for(rohan)  # any current member, not only the payer

    assert client.delete(url).status_code == 204
    assert Expense.objects.get().deleted_at is not None
    assert client.get(f'/api/expenses/?group={flat.id}').data == []
    assert len(client.get(f'/api/expenses/?group={flat.id}&include_deleted=1').data) == 1
    assert client.patch(url, {'amount': '5'}, format='json').status_code == 400

    restored = client.post(f'{url}restore/')
    assert restored.status_code == 200
    assert restored.data['deleted_at'] is None
    verbs = list(ActivityEvent.objects.order_by('id').values_list('verb', flat=True))
    assert verbs == ['CREATED', 'DELETED', 'RESTORED']


def test_former_member_cannot_edit_or_delete(client_for, flat, aisha, rohan):
    created = client_for(aisha).post('/api/expenses/', payload(flat, [aisha, rohan]), format='json').data
    GroupMembership.objects.filter(group=flat, user=rohan).update(left_on=datetime.date(2026, 3, 31))
    url = f"/api/expenses/{created['id']}/"
    assert client_for(rohan).get(url).status_code == 200
    assert client_for(rohan).patch(url, {'amount': '1'}, format='json').status_code == 403
    assert client_for(rohan).delete(url).status_code == 403


def test_expense_list_is_scoped_and_filterable(client_for, flat, make_group, aisha, rohan, outsider):
    client_for(aisha).post('/api/expenses/', payload(flat, [aisha, rohan]), format='json')
    other = make_group('Other', [outsider])
    client_for(outsider).post('/api/expenses/', payload(other, [outsider]), format='json')

    assert [e['description'] for e in client_for(rohan).get('/api/expenses/').data] == ['Groceries']
    assert client_for(rohan).get(f'/api/expenses/?group={other.id}').data == []
    assert len(client_for(outsider).get('/api/expenses/').data) == 1
