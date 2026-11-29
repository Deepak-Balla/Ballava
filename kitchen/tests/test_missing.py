"""Tests for new kitchen items: when a family adds something Ballava doesn't know ('kohlrabi'), the admins are told,
so they can add it to the ingredient list. They see how many families added it, never which."""
import html

import pytest

from kitchen import missing
from kitchen.models import Ingredient, MissingIngredient
from .conftest import Api

pytestmark = pytest.mark.django_db


def save_kitchen(c, *ids):
    """What the app does when a family's kitchen changes: it's saved to their account."""
    items = c.get_json('state')[1]['items']
    status, data = c.post_json('state', {'key': 'pantry', 'value': [{'id': i, 'addedAt': 1} for i in ids],
                                         'baseVersion': items.get('pantry', {}).get('version', 0)})
    assert status == 200, data


def waiting():
    return {m.item_id: m.families for m in missing.waiting()}


def test_new_items_in_a_kitchen_are_noted_once_per_family(make_user):
    a, b = make_user(), make_user()
    save_kitchen(a, 'tomato', 'kohlrabi', 'pak_choi')
    assert waiting() == {'kohlrabi': 1, 'pak_choi': 1}, "known ingredients aren't noted"
    row = MissingIngredient.objects.get(item_id='pak_choi')
    assert row.name == 'Pak choi' and row.category == 'Vegetables' and row.status == 'new'

    save_kitchen(a, 'tomato')
    save_kitchen(a, 'tomato', 'kohlrabi')  # taken out and put back: still one family
    save_kitchen(b, 'kohlrabi', 'dragon_fruit')
    assert waiting() == {'kohlrabi': 2, 'pak_choi': 1, 'dragon_fruit': 1}
    assert [m.item_id for m in missing.waiting()][0] == 'kohlrabi', 'the one most families have comes first'


def test_only_things_that_look_like_food_are_noted(make_user):
    save_kitchen(make_user(), 'xyz123', 'please', 'a_b_c_d_e', 'x' * 60, '')
    assert not MissingIngredient.objects.exists()
    c = make_user()
    assert c.post_json('state', {'key': 'pantry', 'value': ['kohlrabi', 5, None, {'id': 7}], 'baseVersion': 0})[0] == 200
    assert not MissingIngredient.objects.exists(), 'odd data is saved as before and noted for nobody'


def test_guests_are_not_counted():
    guest = Api()
    assert guest.post_json('parse', {'text': 'kohlrabi'})[1]['extra'][0]['id'] == 'kohlrabi'  # still kept in their kitchen
    assert guest.post_json('state', {'key': 'pantry', 'value': [{'id': 'kohlrabi'}], 'baseVersion': 0})[0] == 401
    assert not MissingIngredient.objects.exists()


def test_admins_are_told_and_add_it_in_one_go(make_user, admin_client):
    family = make_user()
    save_kitchen(family, 'kohlrabi', 'onion')
    page = admin_client.get('/admin/').content.decode()
    assert 'Kohlrabi' in page and "isn't in Ballava yet" in page and 'class="b-count"' in page
    assert 'User 1' not in page and family.email not in page, 'never which family'
    book = admin_client.get('/admin/ingredient-book/').content.decode()
    assert "Ballava doesn't know these yet" in book and 'ingredient_id=kohlrabi' in book

    form = admin_client.get(missing.add_url(MissingIngredient.objects.get())).content.decode()
    assert 'value="kohlrabi"' in form and 'value="Kohlrabi"' in form, 'the form is filled in with the id their items have'
    r = admin_client.post('/admin/kitchen/ingredient/add/', {'ingredient_id': 'kohlrabi', 'name': 'Kohlrabi', 'category': 'Vegetables',
                                                             'shelf_days': 7, 'diet': 'veg', 'kcal': 27, 'protein': 1.7}, follow=True)
    assert "was in 1 family's kitchen, and is off the list" in html.unescape(r.content.decode())
    row = MissingIngredient.objects.get()
    assert row.status == 'added' and row.added_as == 'kohlrabi' and waiting() == {}
    assert 'class="b-count"' not in admin_client.get('/admin/').content.decode()
    kitchen = {i['id']: i for i in Api().get_json('catalog')[1]['ingredients']}
    assert kitchen['kohlrabi']['nutrition']['kcal'] == 27, "the family's item is a Ballava ingredient now, with calories"


def test_added_under_another_name_counts_too(make_user, admin_client):
    save_kitchen(make_user(), 'knol_khol')
    admin_client.post('/admin/kitchen/ingredient/add/', {'ingredient_id': 'kohlrabi', 'name': 'Kohlrabi', 'category': 'Vegetables',
                                                         'aliases': 'knol khol, nookal', 'diet': 'veg'})
    assert MissingIngredient.objects.get().added_as == 'kohlrabi' and waiting() == {}


def test_not_needed_ones_stay_off_the_list(make_user, admin_client):
    save_kitchen(make_user(), 'kohlrabi')
    row = MissingIngredient.objects.get()
    admin_client.post('/admin/kitchen/missingingredient/', {'action': 'not_needed', '_selected_action': [row.pk]})
    assert waiting() == {}
    save_kitchen(make_user(), 'kohlrabi')
    row.refresh_from_db()
    assert row.status == 'dismissed' and row.households.count() == 2, 'still counted, but nobody is asked again'
    admin_client.post('/admin/kitchen/missingingredient/', {'action': 'add_later', '_selected_action': [row.pk]})
    assert waiting() == {'kohlrabi': 2}


def test_if_the_ingredient_goes_away_it_is_asked_for_again(make_user, admin_client):
    save_kitchen(make_user(), 'kohlrabi')
    Ingredient.objects.create(ingredient_id='kohlrabi', name='Kohlrabi', category='Vegetables')
    assert waiting() == {}
    Ingredient.objects.all().delete()
    save_kitchen(make_user(), 'kohlrabi')
    assert waiting() == {'kohlrabi': 2}


def test_families_that_leave_are_not_counted(make_user):
    a, b = make_user(), make_user()
    save_kitchen(a, 'kohlrabi')
    save_kitchen(b, 'kohlrabi')
    assert a.post_json('account/delete', {'confirm': 'DELETE'})[0] == 200
    assert waiting() == {'kohlrabi': 1}
    assert b.post_json('account/delete', {'confirm': 'DELETE'})[0] == 200
    assert waiting() == {}


def test_the_list_in_the_portal(make_user, admin_client):
    save_kitchen(make_user(), 'kohlrabi', 'gongura')
    save_kitchen(make_user(), 'kohlrabi')
    page = html.unescape(admin_client.get('/admin/kitchen/missingingredient/').content.decode())
    assert "Ballava doesn't know them yet" in page and 'Add to Ballava' in page
    assert page.index('Kohlrabi') < page.index('Gongura'), 'most families first'
    assert 'Add missing ingredient' not in page, 'they come from kitchens, not from admins'
