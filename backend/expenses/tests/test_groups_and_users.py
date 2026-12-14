import datetime

from expenses.models import Group, GroupMember


def test_create_group_makes_creator_a_member(client_for, aisha):
    response = client_for(aisha).post('/api/groups/', {'name': 'Goa trip'}, format='json')

    assert response.status_code == 201, response.data
    assert response.data['created_by']['username'] == 'aisha'
    group = Group.objects.get(pk=response.data['id'])
    assert GroupMember.objects.filter(group=group, user=aisha, left_date__isnull=True).exists()


def test_group_list_shows_members_and_only_own_groups(client_for, flat, aisha, outsider):
    Group.objects.create(name='Someone else', created_by=outsider)

    response = client_for(aisha).get('/api/groups/')

    assert response.status_code == 200
    assert [g['name'] for g in response.data] == ['Flat']
    members = {m['user']['username']: m for m in response.data[0]['members']}
    assert set(members) == {'aisha', 'rohan'}
    assert members['aisha']['joined_date'] == '2026-01-01'
    assert members['aisha']['left_date'] is None


def test_outsider_cannot_see_or_edit_group(client_for, flat, outsider):
    client = client_for(outsider)
    assert client.get(f'/api/groups/{flat.id}/').status_code == 404
    assert client.patch(f'/api/groups/{flat.id}/', {'name': 'x'}, format='json').status_code == 404


def test_former_member_can_read_but_not_rename(client_for, flat, rohan):
    GroupMember.objects.filter(group=flat, user=rohan).update(left_date=datetime.date(2026, 3, 31))
    client = client_for(rohan)

    assert client.get(f'/api/groups/{flat.id}/').status_code == 200
    assert client.patch(f'/api/groups/{flat.id}/', {'name': 'x'}, format='json').status_code == 403


def test_groups_cannot_be_deleted_yet(client_for, flat, aisha):
    assert client_for(aisha).delete(f'/api/groups/{flat.id}/').status_code == 405
    assert Group.objects.filter(pk=flat.pk).exists()


def test_users_list_is_limited_to_co_members_without_email(client_for, flat, aisha, outsider):
    aisha.email = 'aisha@example.com'
    aisha.save()

    response = client_for(aisha).get('/api/users/')

    assert response.status_code == 200
    assert [u['username'] for u in response.data] == ['aisha', 'rohan']
    assert all('email' not in u for u in response.data)
