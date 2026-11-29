"""Kitchen items Ballava doesn't know yet, for the admins to add.

When a family adds something that isn't in the ingredient list ('kohlrabi'), it's still kept in their kitchen, as an
item of their own (engine.kitchen_items). When their kitchen is saved to their account, the admins are told: the admin
portal shows it, with how many families added it (never which), and a button that adds it with the same id. Then the
families' items link up with the new ingredient by themselves, and recipes count it.
"""
import logging
import re
from urllib.parse import urlencode

from django.db.models import Count
from django.urls import reverse
from django.utils import timezone

from . import catalog, engine, recipe_editor
from .models import MissingIngredient

log = logging.getLogger(__name__)
MOST = 30  # new items looked at from one save


def _ids(pantry):
    return {p['id'] for p in pantry if isinstance(p, dict) and isinstance(p.get('id'), str)} if isinstance(pantry, list) else set()


def own_item(id_):
    """{id, name, category} when this id is an item of a family's own: not an ingredient Ballava knows (by any of its
    names), and it looks like a food. None otherwise."""
    found, new, _ = engine.kitchen_items([id_.replace('_', ' ')])
    return None if found else next((n for n in new if n['id'] == id_), None)


def noticed(household, before, after):
    """A family saved their kitchen (`before` and `after`): count the items in it that Ballava doesn't know, once per family."""
    fresh = sorted(_ids(after) - _ids(before))
    if not fresh:
        return
    try:
        catalog.live()  # include ingredients that admins added
        for id_ in [i for i in fresh if i not in engine.BY_ID][:MOST]:
            item = own_item(id_)
            if not item:
                continue
            row, _ = MissingIngredient.objects.get_or_create(item_id=id_, defaults={'name': item['name'], 'category': item['category']})
            row.households.add(household)
            row.last_seen = timezone.now()
            if row.status == MissingIngredient.ADDED:
                row.status, row.added_as = MissingIngredient.NEW, ''  # what covered it is gone
            row.save(update_fields=['last_seen', 'status', 'added_as'])
    except Exception:  # their kitchen is already saved; this is only a note for the admins
        log.exception('Could not note new kitchen items')


def covered_by(row):
    """The ingredient that now covers this item (its id, or another name of it), or None."""
    if row.item_id in engine.BY_ID:
        return row.item_id
    found, _, _ = engine.kitchen_items([row.name])
    return found[0] if len(found) == 1 else None


def settle():
    """After admins change ingredients: items that are in Ballava now come off the list."""
    catalog.live()
    for row in MissingIngredient.objects.filter(status=MissingIngredient.NEW):
        hit = covered_by(row)
        if hit:
            MissingIngredient.objects.filter(pk=row.pk).update(status=MissingIngredient.ADDED, added_as=hit)


def with_families(qs=None):
    return (qs if qs is not None else MissingIngredient.objects.all()).annotate(families=Count('households'))


def waiting():
    """Items to add, the ones most families have first. Families who have since left Ballava don't count."""
    return with_families(MissingIngredient.objects.filter(status=MissingIngredient.NEW)).filter(families__gt=0).order_by('-families', '-last_seen')


def add_url(row):
    """The Add ingredient form, filled in with a first guess from the name, and the id the families' items have."""
    guess = recipe_editor.guess_ingredient(row.name)
    initial = {'name': guess['name'], 'category': row.category or guess['category'], 'diet': guess['diet'],
               'allergens': ', '.join(guess['allergens']), 'shelf_days': engine.SHELF_BY_CATEGORY.get(row.category or guess['category'])}
    if re.fullmatch(r'[a-z0-9_]{2,40}', row.item_id):
        initial['ingredient_id'] = row.item_id
    else:  # written in another script: an id can't be, but it can be another name
        initial['aliases'] = row.name
    return reverse('admin:kitchen_ingredient_add') + '?' + urlencode({k: v for k, v in initial.items() if v})
