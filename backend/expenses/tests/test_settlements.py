import datetime

import pytest

from expenses.models import ActivityEvent, GroupMembership, Settlement


def payload(group, to_user, **overrides):
    data = {'group': group.id, 'to_user': to_user.id, 'amount': '250.00', 'date': '2026-02-25'}
    data.update(overrides)
    return data


def test_record_payment_defaults_from_user_to_requester(client_for, flat, aisha, rohan):
    response = client_for(rohan).post('/api/settlements/', payload(flat, aisha, note='rent'), format='json')

    assert response.status_code == 201, response.data
    assert response.data['from_user']['username'] == 'rohan'
    assert response.data['to_user']['username'] == 'aisha'
    assert response.data['currency'] == 'INR'
    assert response.data['note'] == 'rent'
    assert ActivityEvent.objects.get().summary == 'recorded a payment from rohan to aisha (250.00 INR)'


def test_record_payment_between_two_other_members(client_for, make_group, aisha, rohan, priya):
    group = make_group('Three', [aisha, rohan, priya])
    response = client_for(aisha).post(
        '/api/settlements/', payload(group, priya, from_user=rohan.id), format='json'
    )
    assert response.status_code == 201, response.data
    assert response.data['from_user']['username'] == 'rohan'


@pytest.mark.parametrize('overrides,field', [
    ({'amount': '0'}, 'amount'),
    ({'amount': '-5'}, 'amount'),
    ({'currency': 'XX'}, 'currency'),
])
def test_rejects_bad_amounts(client_for, flat, aisha, rohan, overrides, field):
    response = client_for(rohan).post('/api/settlements/', payload(flat, aisha, **overrides), format='json')
    assert response.status_code == 400
    assert field in response.data


def test_cannot_pay_yourself(client_for, flat, aisha):
    response = client_for(aisha).post('/api/settlements/', payload(flat, aisha), format='json')
    assert response.status_code == 400
    assert 'to_user' in response.data


def test_payee_must_have_been_in_the_group(client_for, flat, aisha, outsider):
    response = client_for(aisha).post('/api/settlements/', payload(flat, outsider), format='json')
    assert response.status_code == 400
    assert 'to_user' in response.data


def test_former_member_can_be_paid_back(client_for, flat, aisha, rohan):
    """Meera moved out but is still owed money: paying her must work."""
    GroupMembership.objects.filter(group=flat, user=rohan).update(left_on=datetime.date(2026, 3, 29))
    response = client_for(aisha).post(
        '/api/settlements/', payload(flat, rohan, date='2026-05-01'), format='json'
    )
    assert response.status_code == 201, response.data


def test_edit_delete_restore(client_for, flat, aisha, rohan):
    created = client_for(rohan).post('/api/settlements/', payload(flat, aisha), format='json').data
    url = f"/api/settlements/{created['id']}/"
    client = client_for(aisha)

    edited = client.patch(url, {'amount': '300'}, format='json')
    assert edited.status_code == 200, edited.data
    assert edited.data['amount'] == '300.00'
    assert edited.data['from_user']['username'] == 'rohan'

    assert client.delete(url).status_code == 204
    assert Settlement.objects.get().deleted_at is not None
    assert client.get('/api/settlements/').data == []
    assert client.post(f'{url}restore/').status_code == 200

    verbs = list(ActivityEvent.objects.order_by('id').values_list('verb', flat=True))
    assert verbs == ['CREATED', 'UPDATED', 'DELETED', 'RESTORED']


def test_outsider_cannot_record_or_see(client_for, flat, aisha, rohan, outsider):
    created = client_for(rohan).post('/api/settlements/', payload(flat, aisha), format='json').data
    assert client_for(outsider).post('/api/settlements/', payload(flat, aisha), format='json').status_code == 400
    assert client_for(outsider).get('/api/settlements/').data == []
    assert client_for(outsider).get(f"/api/settlements/{created['id']}/").status_code == 404
