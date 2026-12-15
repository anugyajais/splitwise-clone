import datetime
from decimal import Decimal

from django.utils import timezone

from expenses import ledger
from expenses.models import ActivityEvent, Group, GroupInvite, GroupMembership


def test_create_group_makes_creator_admin(client_for, aisha):
    response = client_for(aisha).post('/api/groups/', {'name': 'Goa trip', 'base_currency': 'usd'}, format='json')

    assert response.status_code == 201, response.data
    assert response.data['base_currency'] == 'USD'
    assert response.data['simplify_debts'] is True
    group = Group.objects.get(pk=response.data['id'])
    member = GroupMembership.objects.get(group=group, user=aisha)
    assert member.role == 'ADMIN'
    assert member.left_on is None
    assert ActivityEvent.objects.filter(group=group, verb='CREATED', target_type='group').exists()


def test_group_list_shows_memberships_and_only_own_groups(client_for, flat, make_group, aisha, outsider):
    make_group('Someone else', [outsider])

    response = client_for(aisha).get('/api/groups/')

    assert [g['name'] for g in response.data] == ['Flat']
    group = response.data[0]
    assert group['my_role'] == 'ADMIN'
    assert {m['user']['username']: m['role'] for m in group['memberships']} == {'aisha': 'ADMIN', 'rohan': 'MEMBER'}
    assert group['memberships'][0]['joined_on'] == '2026-01-01'


def test_only_admins_change_settings(client_for, flat, rohan, aisha):
    assert client_for(rohan).patch(f'/api/groups/{flat.id}/', {'name': 'x'}, format='json').status_code == 403
    response = client_for(aisha).patch(f'/api/groups/{flat.id}/', {'simplify_debts': False}, format='json')
    assert response.status_code == 200
    assert response.data['simplify_debts'] is False


def test_base_currency_locked_once_ledger_has_entries(client_for, flat, aisha, rohan):
    ledger.create_settlement(rohan, ledger.SettlementData(
        group=flat, from_user=rohan, to_user=aisha, amount=Decimal('5'), currency='INR', date=datetime.date(2026, 2, 1),
    ))
    response = client_for(aisha).patch(f'/api/groups/{flat.id}/', {'base_currency': 'USD'}, format='json')
    assert response.status_code == 400
    assert 'base_currency' in response.data


def test_outsider_and_former_member_access(client_for, flat, rohan, outsider):
    assert client_for(outsider).get(f'/api/groups/{flat.id}/').status_code == 404
    GroupMembership.objects.filter(group=flat, user=rohan).update(left_on=datetime.date(2026, 3, 31))
    response = client_for(rohan).get(f'/api/groups/{flat.id}/')
    assert response.status_code == 200
    assert response.data['is_current_member'] is False
    assert response.data['my_role'] is None


def test_delete_group_requires_settled_balances(client_for, flat, aisha, rohan):
    ledger.create_settlement(rohan, ledger.SettlementData(
        group=flat, from_user=rohan, to_user=aisha, amount=Decimal('5'), currency='INR', date=datetime.date(2026, 2, 1),
    ))
    client = client_for(aisha)
    assert client_for(rohan).delete(f'/api/groups/{flat.id}/').status_code == 403
    assert client.delete(f'/api/groups/{flat.id}/').status_code == 400

    ledger.create_settlement(aisha, ledger.SettlementData(
        group=flat, from_user=aisha, to_user=rohan, amount=Decimal('5'), currency='INR', date=datetime.date(2026, 2, 2),
    ))
    assert client.delete(f'/api/groups/{flat.id}/').status_code == 204
    assert Group.objects.get(pk=flat.pk).deleted_at is not None
    assert client.get('/api/groups/').data == []


# --- Membership periods --------------------------------------------------------------


def test_admin_adds_placeholder_member(client_for, flat, aisha):
    response = client_for(aisha).post(
        f'/api/groups/{flat.id}/members/',
        {'display_name': 'Dev', 'joined_on': '2026-02-08', 'left_on': '2026-02-09'},
        format='json',
    )
    assert response.status_code == 201, response.data
    assert response.data['user']['display_name'] == 'Dev'
    assert response.data['user']['is_placeholder'] is True
    assert response.data['user']['username'].startswith('guest-dev')


def test_member_can_have_two_periods_but_not_overlapping(client_for, flat, aisha):
    client = client_for(aisha)
    dev = client.post(f'/api/groups/{flat.id}/members/',
                      {'display_name': 'Dev', 'joined_on': '2026-02-08', 'left_on': '2026-02-09'}, format='json').data
    second = client.post(f'/api/groups/{flat.id}/members/',
                         {'user_id': dev['user']['id'], 'joined_on': '2026-03-08', 'left_on': '2026-03-14'}, format='json')
    assert second.status_code == 201, second.data

    overlap = client.post(f'/api/groups/{flat.id}/members/',
                          {'user_id': dev['user']['id'], 'joined_on': '2026-03-10'}, format='json')
    assert overlap.status_code == 400
    assert "can't overlap" in str(overlap.data)


def test_cannot_add_strangers_by_id(client_for, flat, aisha, outsider):
    response = client_for(aisha).post(
        f'/api/groups/{flat.id}/members/', {'user_id': outsider.id, 'joined_on': '2026-01-01'}, format='json'
    )
    assert response.status_code == 400
    assert 'user_id' in response.data


def test_only_admins_manage_members(client_for, flat, rohan):
    response = client_for(rohan).post(
        f'/api/groups/{flat.id}/members/', {'display_name': 'Sam', 'joined_on': '2026-04-08'}, format='json'
    )
    assert response.status_code == 403


def test_period_cannot_exclude_existing_expenses(client_for, flat, aisha, rohan):
    ledger.create_expense(aisha, ledger.ExpenseData(
        group=flat, description='March electricity', date=datetime.date(2026, 3, 18), amount=Decimal('100'),
        currency='INR', split_type='EQUAL', payer=aisha, participants=[(aisha, None), (rohan, None)],
    ))
    period = GroupMembership.objects.get(group=flat, user=rohan)
    url = f'/api/groups/{flat.id}/members/{period.id}/'

    response = client_for(aisha).patch(url, {'left_on': '2026-02-28'}, format='json')
    assert response.status_code == 400
    assert "'March electricity' on 2026-03-18" in str(response.data)

    assert client_for(aisha).patch(url, {'left_on': '2026-03-31'}, format='json').status_code == 200
    assert client_for(aisha).delete(url).status_code == 400


def test_group_keeps_an_admin(client_for, flat, aisha, rohan):
    period = GroupMembership.objects.get(group=flat, user=aisha)
    response = client_for(aisha).patch(f'/api/groups/{flat.id}/members/{period.id}/', {'role': 'MEMBER'}, format='json')
    assert response.status_code == 400
    assert 'at least one current admin' in str(response.data)

    rohan_period = GroupMembership.objects.get(group=flat, user=rohan)
    client_for(aisha).patch(f'/api/groups/{flat.id}/members/{rohan_period.id}/', {'role': 'ADMIN'}, format='json')
    assert client_for(aisha).patch(
        f'/api/groups/{flat.id}/members/{period.id}/', {'role': 'MEMBER'}, format='json'
    ).status_code == 200


# --- Invites ---------------------------------------------------------------------------


def test_invite_flow(client_for, flat, aisha, priya):
    created = client_for(aisha).post(f'/api/groups/{flat.id}/invites/')
    assert created.status_code == 201
    token = created.data['token']

    preview = client_for(priya).get(f'/api/invites/{token}/')
    assert preview.status_code == 200
    assert preview.data['group_name'] == 'Flat'
    assert preview.data['problem'] is None

    accepted = client_for(priya).post(f'/api/invites/{token}/accept/')
    assert accepted.status_code == 201, accepted.data
    member = GroupMembership.objects.get(group=flat, user=priya)
    assert member.role == 'MEMBER'
    assert member.joined_on == timezone.localdate()

    reused = client_for(priya).post(f'/api/invites/{token}/accept/')
    assert reused.status_code == 400
    assert 'already been used' in str(reused.data)


def test_expired_invite_rejected(client_for, flat, aisha, priya):
    invite = GroupInvite.objects.create(group=flat, created_by=aisha, expires_at=timezone.now() - datetime.timedelta(minutes=1))
    response = client_for(priya).post(f'/api/invites/{invite.token}/accept/')
    assert response.status_code == 400
    assert 'expired' in str(response.data)


def test_only_admins_create_invites(client_for, flat, rohan, outsider):
    assert client_for(rohan).post(f'/api/groups/{flat.id}/invites/').status_code == 403
    assert client_for(outsider).post(f'/api/groups/{flat.id}/invites/').status_code == 404


def test_unknown_invite_is_404(client_for, priya):
    assert client_for(priya).get('/api/invites/nope/').status_code == 404


# --- Users and activity ---------------------------------------------------------------


def test_users_list_is_limited_to_co_members_without_email(client_for, flat, aisha, outsider):
    aisha.email = 'aisha@example.com'
    aisha.save()
    response = client_for(aisha).get('/api/users/')
    assert [u['username'] for u in response.data] == ['aisha', 'rohan']
    assert all('email' not in u for u in response.data)


def test_activity_feed(client_for, flat, aisha, rohan):
    ledger.create_expense(aisha, ledger.ExpenseData(
        group=flat, description='Wifi', date=datetime.date(2026, 2, 5), amount=Decimal('1199'),
        currency='INR', split_type='EQUAL', payer=rohan, participants=[(aisha, None), (rohan, None)],
    ))
    response = client_for(rohan).get(f'/api/groups/{flat.id}/activity/')
    assert response.status_code == 200
    assert response.data[0]['summary'] == "added 'Wifi' (1,199.00 INR)"
    assert response.data[0]['actor']['username'] == 'aisha'


def test_fx_rate_lookup(client_for, flat, aisha):
    from expenses.models import FxRate
    FxRate.objects.create(from_currency='INR', to_currency='USD', date=datetime.date(2026, 3, 1), rate=Decimal('0.0125'))
    response = client_for(aisha).get(f'/api/groups/{flat.id}/fx-rate/?currency=usd&date=2026-03-09')
    assert response.data['rate'] == '80.00000000'  # the inverse of the stored INR→USD rate
    missing = client_for(aisha).get(f'/api/groups/{flat.id}/fx-rate/?currency=EUR&date=2026-03-09')
    assert missing.data['rate'] is None
