import pytest
from django.contrib.auth.models import User
from django.core.cache import cache
from rest_framework.test import APIClient

from expenses.accounts import create_placeholder
from expenses.models import Profile


@pytest.fixture
def anon():
    return APIClient()


def test_signup_returns_tokens_and_profile(anon, db):
    response = anon.post('/api/auth/signup/', {
        'username': 'meera', 'email': 'meera@example.com', 'password': 'a-long-passphrase', 'display_name': 'Meera K',
    }, format='json')

    assert response.status_code == 201, response.data
    assert response.data['access'] and response.data['refresh']
    assert response.data['user']['display_name'] == 'Meera K'
    assert 'password' not in response.data['user']

    me = APIClient()
    me.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
    assert me.get('/api/auth/me/').data['username'] == 'meera'


@pytest.mark.parametrize('data,field', [
    ({'username': 'aisha', 'password': 'a-long-passphrase'}, 'username'),
    ({'username': 'AISHA', 'password': 'a-long-passphrase'}, 'username'),
    ({'username': 'new', 'email': 'aisha@example.com', 'password': 'a-long-passphrase'}, 'email'),
    ({'username': 'new', 'password': '123'}, 'password'),
    ({'username': 'guest-dev', 'password': 'a-long-passphrase'}, 'username'),
    ({'username': 'has space', 'password': 'a-long-passphrase'}, 'username'),
])
def test_signup_validation(anon, make_user, data, field):
    make_user('aisha', email='aisha@example.com')
    response = anon.post('/api/auth/signup/', data, format='json')
    assert response.status_code == 400
    assert field in response.data


def test_login_with_username_or_email(anon, make_user):
    make_user('aisha', email='Aisha@Example.com')
    by_name = anon.post('/api/auth/login/', {'username': 'aisha', 'password': 'test-pass-123'}, format='json')
    by_email = anon.post('/api/auth/login/', {'username': 'aisha@example.com', 'password': 'test-pass-123'}, format='json')
    wrong = anon.post('/api/auth/login/', {'username': 'aisha', 'password': 'nope'}, format='json')
    assert by_name.status_code == 200
    assert by_email.status_code == 200
    assert wrong.status_code == 401


def test_refresh_rotates_and_old_token_is_blacklisted(anon, make_user):
    make_user('aisha')
    tokens = anon.post('/api/auth/login/', {'username': 'aisha', 'password': 'test-pass-123'}, format='json').data

    first = anon.post('/api/auth/refresh/', {'refresh': tokens['refresh']}, format='json')
    assert first.status_code == 200
    assert first.data['refresh'] != tokens['refresh']

    reuse = anon.post('/api/auth/refresh/', {'refresh': tokens['refresh']}, format='json')
    assert reuse.status_code == 401


def test_logout_blacklists_refresh_token(make_user):
    make_user('aisha')
    client = APIClient()
    tokens = client.post('/api/auth/login/', {'username': 'aisha', 'password': 'test-pass-123'}, format='json').data
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    assert client.post('/api/auth/logout/', {'refresh': tokens['refresh']}, format='json').status_code == 205
    assert client.post('/api/auth/refresh/', {'refresh': tokens['refresh']}, format='json').status_code == 401


def test_update_me(client_for, aisha):
    response = client_for(aisha).patch('/api/auth/me/', {'display_name': 'Aisha R', 'default_currency': 'usd'}, format='json')
    assert response.status_code == 200, response.data
    aisha.profile.refresh_from_db()
    assert aisha.profile.display_name == 'Aisha R'
    assert aisha.profile.default_currency == 'USD'


def test_every_user_gets_a_profile(make_user):
    user = make_user('sam')
    assert Profile.objects.get(user=user).display_name == 'sam'


def test_placeholders_cannot_log_in(anon, db):
    dev = create_placeholder('Dev')
    assert dev.profile.is_placeholder
    assert not dev.has_usable_password()
    second = create_placeholder('Dev')
    assert second.username != dev.username
    response = anon.post('/api/auth/login/', {'username': dev.username, 'password': ''}, format='json')
    assert response.status_code in (400, 401)


def test_login_is_throttled(anon, make_user, settings):
    make_user('aisha')
    cache.clear()
    rates = {**settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'], 'auth': '3/min'}
    from rest_framework.throttling import ScopedRateThrottle
    original = ScopedRateThrottle.THROTTLE_RATES
    ScopedRateThrottle.THROTTLE_RATES = rates
    try:
        codes = [
            anon.post('/api/auth/login/', {'username': 'aisha', 'password': 'nope'}, format='json').status_code
            for _ in range(4)
        ]
    finally:
        ScopedRateThrottle.THROTTLE_RATES = original
        cache.clear()
    assert codes[-1] == 429
    assert User.objects.count() == 1
