"""Several family accounts signed in on one browser (each tab uses its own), and an admin beside them."""
import pytest
from django.contrib.auth.models import User
from django.test import Client

from kitchen.api import new_family_user
from .conftest import ADMIN, Api

pytestmark = pytest.mark.django_db
PW = 'kadai-masala-42'


def sign_in(c, n):
    """Signs family account n in on browser c (making it first if needed). Returns its id."""
    email = f'user{n}@ballava.test'
    if not User.objects.filter(username=email).exists():
        new_family_user(f'User {n}', email=email, password=PW)
    status, data = c.post_json('auth/login', {'email': email, 'password': PW})
    assert status == 200, data
    return data['user']['id']


def tab(account):
    return {'HTTP_X_BALLAVA_ACCOUNT': str(account)}


def me(c, account=None):
    return c.get('/api/me', **(tab(account) if account else {})).json()


def test_two_people_stay_signed_in_on_one_browser():
    c = Api()
    a, b = sign_in(c, 1), sign_in(c, 2)
    assert me(c, a)['user']['name'] == 'User 1' and me(c, b)['user']['name'] == 'User 2', 'signing in B did not sign A out'
    assert me(c)['user']['id'] == b, 'a new tab uses whoever signed in last'
    assert [x['id'] for x in me(c, a)['accounts']] == [b, a], 'the "Continue as" list, most recent first'


def test_each_tab_sees_only_its_own_family():
    c = Api()
    a, b = sign_in(c, 1), sign_in(c, 2)
    assert c.post_json('state', {'key': 'pantry', 'value': [{'id': 'paneer'}], 'baseVersion': 0}, **tab(a))[0] == 200
    assert c.get('/api/state', **tab(b)).json()['items'] == {}, "B's tab never sees A's kitchen"
    assert c.get('/api/state', **tab(a)).json()['items']['pantry']['value'] == [{'id': 'paneer'}]


def test_a_tab_is_never_given_another_account_instead():
    c, elsewhere = Api(), Api()
    sign_in(c, 1)
    stranger = sign_in(elsewhere, 2)
    assert me(c, stranger)['user'] is None, 'not signed in on this browser'
    assert c.post_json('state', {'key': 'pantry', 'value': [], 'baseVersion': 0}, **tab(stranger))[0] == 401
    shown = me(c, 'none')
    assert shown['user'] is None and len(shown['accounts']) == 1, 'the sign-in page lists who can continue'


def test_signing_out_one_account_keeps_the_others():
    c = Api()
    a, b = sign_in(c, 1), sign_in(c, 2)
    status, data = c.post_json('auth/logout', **tab(a))
    assert status == 200 and [x['id'] for x in data['accounts']] == [b]
    assert me(c, a)['user'] is None and me(c, b)['user']['id'] == b
    c.post_json('auth/logout', {'all': True})
    assert me(c) == {'user': None}


def test_admin_and_family_accounts_are_signed_in_side_by_side():
    User.objects.create_superuser(ADMIN['username'], ADMIN['username'], ADMIN['password'])
    c = Api()
    a = sign_in(c, 1)
    r = c.post('/admin/login/', {**ADMIN, 'next': '/admin/'})
    assert r.status_code == 302 and r['Location'] == '/admin/'
    assert c.get('/admin/').status_code == 200 and me(c, a)['user']['id'] == a, 'the admin signing in did not sign the family out'
    assert me(c, a)['admin'] == ADMIN['username']
    b = sign_in(c, 2)
    assert c.get('/admin/').status_code == 200, 'a family sign-in did not sign the admin out'

    r = c.post('/admin/logout/')
    assert r.status_code == 302 and r['Location'] == '/#/login', 'back to the one sign-in page'
    assert c.get('/admin/').status_code == 302
    assert me(c, a)['user']['id'] == a and me(c, b)['user']['id'] == b, 'the family accounts are still signed in'
    assert 'admin' not in me(c, a)


def test_there_is_one_sign_in_page_for_everyone():
    User.objects.create_superuser(ADMIN['username'], ADMIN['username'], ADMIN['password'])
    page = Client().get('/admin/kitchen/recipe/')
    assert page['Location'] == '/admin/login/?next=/admin/kitchen/recipe/'
    assert Client().get(page['Location'])['Location'] == '/?next=%2Fadmin%2Fkitchen%2Frecipe%2F#/login/admin', 'the Admin tab, remembering the page'
    wrong = Client().post('/admin/login/', {'username': ADMIN['username'], 'password': 'nope', 'next': '/admin/kitchen/recipe/'})
    assert wrong['Location'] == '/?next=%2Fadmin%2Fkitchen%2Frecipe%2F#/login/admin/wrong'
    away = Client().post('/admin/login/', {'username': ADMIN['username'], 'password': 'nope', 'next': 'https://evil.example/'})
    assert away['Location'] == '/#/login/admin/wrong', 'never sends anyone to another website'
    admin = Client()
    admin.post('/admin/login/', ADMIN)
    assert admin.get('/admin/logout/').status_code == 405 and admin.get('/admin/').status_code == 200, 'signing out needs the button (a POST)'


def test_a_new_password_or_a_switched_off_account_signs_out_everywhere():
    c = Api()
    a, b = sign_in(c, 1), sign_in(c, 2)
    User.objects.filter(pk=a).update(is_active=False)
    assert me(c, a)['user'] is None and [x['id'] for x in me(c, b)['accounts']] == [b]
    user = User.objects.get(pk=b)
    user.set_password('a-whole-new-password')
    user.save()
    assert me(c, b)['user'] is None


def test_people_signed_in_before_this_update_stay_signed_in():
    user = new_family_user('Old', email='old@ballava.test', password=PW)
    c = Client()
    c.force_login(user)  # the old way: Django's own sign-in
    assert c.get('/api/me').json()['user']['name'] == 'Old'
    assert '_auth_user_id' not in c.session, 'moved over to the new list'
    User.objects.create_superuser(ADMIN['username'], ADMIN['username'], ADMIN['password'])
    c.post('/admin/login/', ADMIN)
    assert c.get('/api/me').json()['user']['name'] == 'Old', 'and an admin can sign in beside them'


def test_every_sign_in_gets_a_new_session_id_and_last_login():
    c = Api()
    sign_in(c, 1)
    first = c.cookies['sessionid'].value
    sign_in(c, 2)
    assert c.cookies['sessionid'].value != first
    assert User.objects.get(username='user2@ballava.test').last_login is not None


def test_at_most_six_accounts_per_browser():
    c = Api()
    ids = [sign_in(c, n) for n in range(1, 8)]
    assert [x['id'] for x in me(c)['accounts']] == ids[:0:-1], 'the oldest one was signed out'
