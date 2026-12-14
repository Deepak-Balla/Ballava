"""Ballava's database tables.

Users sign in with Django's own User model (username = email, or a placeholder for phone-only users).
Everything a family keeps (kitchen, members, plan, diary...) is stored in FamilyData, one row per kind.
Admins never see FamilyData: it is deliberately not shown in the admin portal. (Only kitchen items Ballava doesn't
know are counted, without saying whose: MissingIngredient.)
"""
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone

from .data.ingredients import CATEGORIES

INVITE_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'


def new_invite_code():
    return ''.join(secrets.choice(INVITE_ALPHABET) for _ in range(8))


class Household(models.Model):
    name = models.CharField(max_length=80)
    invite_code = models.CharField(max_length=8, unique=True, default=new_invite_code)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    household = models.ForeignKey(Household, null=True, blank=True, on_delete=models.SET_NULL, related_name='people')
    phone = models.CharField(max_length=20, unique=True, null=True, blank=True)
    supabase_id = models.UUIDField(unique=True, null=True, blank=True, editable=False)  # who they are at Supabase Auth, if it's used
    consent_at = models.DateTimeField(null=True, blank=True)
    last_seen = models.DateTimeField(null=True, blank=True)


class FamilyData(models.Model):
    """One piece of a family's data, e.g. key='pantry'. `version` goes up on every save, so two phones
    editing at once can be detected and merged instead of one overwriting the other."""
    KEYS = ['pantry', 'members', 'shopping', 'history', 'aiRecipes', 'filters', 'plan', 'pins', 'prefs', 'savedDishes', 'occasions', 'spending']
    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name='data')
    key = models.CharField(max_length=20)
    value = models.JSONField()
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['household', 'key'], name='one_value_per_key')]


class ChatThread(models.Model):
    """One conversation with Ballava Chef. Private to the person who had it: not shared with the family,
    and not shown in the admin portal. Deleted with their account."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='chats')
    chat_id = models.CharField(max_length=40)
    title = models.CharField(max_length=80, blank=True)
    at = models.BigIntegerField(default=0, help_text='Last message time, in milliseconds (as the phone counts it).')
    messages = models.JSONField(default=list)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'chat_id'], name='one_row_per_chat')]
        ordering = ['-at']


class PhoneCode(models.Model):
    phone = models.CharField(max_length=20, primary_key=True)
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)


class Attempt(models.Model):
    """Counts recent attempts (sign-ins, codes, votes) so guessing and spamming can be slowed down."""
    key = models.CharField(max_length=200, db_index=True)
    at = models.DateTimeField(auto_now_add=True, db_index=True)


class Poll(models.Model):
    token = models.CharField(max_length=32, primary_key=True)
    # Meals shared together (a day, or a week of dinners) are one ballot: the same `group`, in `position` order.
    group = models.CharField(max_length=32, blank=True, db_index=True)
    position = models.PositiveSmallIntegerField(default=0)
    note = models.CharField(max_length=200, blank=True)  # what the sender wants to say, e.g. "Guests on Sunday!"
    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name='polls')
    title = models.CharField(max_length=100)
    date = models.CharField(max_length=10, blank=True)
    slot = models.CharField(max_length=20, default='dinner')
    options = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
    closes_at = models.DateTimeField()


class Vote(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name='votes')
    voter = models.CharField(max_length=64)
    option_id = models.CharField(max_length=40)
    name = models.CharField(max_length=60, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['poll', 'voter'], name='one_vote_per_person')]


class AiUsage(models.Model):
    day = models.DateField()
    who = models.CharField(max_length=64)
    calls = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['day', 'who'], name='one_row_per_day')]


# ---------------------------------------------------------------- admin-managed content
class Recipe(models.Model):
    """A recipe added (or a built-in one changed) by an admin. Users only see it once it is published.
    Editing a published recipe does not change what users see until it is published again."""
    DRAFT, REVIEW, PUBLISHED = 'draft', 'review', 'published'
    STATUS = [(DRAFT, 'Draft'), (REVIEW, 'Waiting for review'), (PUBLISHED, 'Published')]

    recipe_id = models.SlugField('Id', max_length=40, unique=True, help_text='Lowercase letters, numbers and _ only. Use a built-in id to replace that recipe.')
    name = models.CharField(max_length=80)
    alt = models.CharField('Other name', max_length=60, blank=True)
    cuisine = models.CharField(max_length=40, blank=True)
    meal = models.CharField(max_length=80, default='lunch, dinner', help_text='Comma separated: breakfast, lunch, dinner, snack, side, dessert')
    time = models.PositiveIntegerField('Minutes', default=30)
    serves = models.PositiveIntegerField(default=3)
    spice = models.PositiveSmallIntegerField(default=2, choices=[(1, 'Mild'), (2, 'Medium'), (3, 'Hot')])
    tags = models.CharField(max_length=200, blank=True, help_text='Comma separated: gluten-free, diabetic-friendly, high-protein, kid-friendly, tiffin, vrat, quick, sweet, one-pot, leftover')
    ingredients = models.TextField(help_text='One per line, as id:quantity. Add ? after the id for optional, and | between ids for "any of". Example: moong_dal|masoor_dal:1/2 cup')
    steps = models.TextField(help_text='One per line. End a step with |5m for a 5-minute timer, or |3w for 3 cooker whistles.')
    prep = models.CharField('Plan ahead (night before)', max_length=200, blank=True)
    safety = models.CharField('Food safety note', max_length=400, blank=True)
    tip = models.CharField(max_length=400, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default=DRAFT)
    live = models.JSONField(null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    @staticmethod
    def _list(text, sep=','):
        return [x.strip() for x in text.split(sep) if x.strip()]

    def to_raw(self):
        """The same compact format as the built-in recipe book."""
        raw = {'id': self.recipe_id, 'name': self.name, 'cuisine': self.cuisine or 'Home style', 'meal': self._list(self.meal),
               'time': self.time, 'serves': self.serves, 'spice': self.spice, 'tags': self._list(self.tags),
               'ing': self._list(self.ingredients, '\n'), 'steps': self._list(self.steps, '\n')}
        for field in ('alt', 'prep', 'safety', 'tip'):
            if getattr(self, field):
                raw[field] = getattr(self, field)
        return raw


class HiddenRecipe(models.Model):
    recipe_id = models.CharField('Recipe', max_length=40, unique=True)
    reason = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return self.recipe_id


class Ingredient(models.Model):
    ingredient_id = models.SlugField('Id', max_length=40, unique=True)
    name = models.CharField(max_length=60)
    category = models.CharField(max_length=30, choices=[(c, c) for c in CATEGORIES])
    shelf_days = models.PositiveIntegerField('Keeps for (days)', null=True, blank=True, help_text='Leave empty if it keeps for months.')
    aliases = models.TextField('Other names', blank=True, help_text='Comma separated, in any language people type.')
    allergens = models.CharField(max_length=100, blank=True, help_text='Comma separated: dairy, gluten, nuts, egg, seafood')
    diet = models.CharField(max_length=6, default='veg', choices=[('veg', 'Vegetarian'), ('egg', 'Egg'), ('nonveg', 'Meat or fish')])
    # Nutrition per 100 g (optional). With these filled in, recipes that use this ingredient count its calories.
    kcal = models.FloatField('Calories (kcal)', null=True, blank=True, help_text='Per 100 g, as it goes into the pot (dry for dals and flours).')
    protein = models.FloatField('Protein (g)', null=True, blank=True)
    carbs = models.FloatField('Carbs (g)', null=True, blank=True)
    fat = models.FloatField('Fat (g)', null=True, blank=True)
    fibre = models.FloatField('Fibre (g)', null=True, blank=True)
    grams_per_cup = models.FloatField('Grams in 1 cup', null=True, blank=True, help_text='A 240 ml cup, filled as usual (chopped, grated, loose).')
    grams_per_piece = models.FloatField('Grams in 1 piece', null=True, blank=True, help_text='One medium item, if it is counted in pieces.')
    # When a family adds something Ballava doesn't know, the AI fills this in and saves it by itself (kitchen/learn.py).
    added_by_ai = models.BooleanField('Added by AI', default=False,
                                      help_text='The AI added it when a family put it in their kitchen. Check the details, then untick this.')
    dish_ideas = models.CharField(max_length=300, blank=True, help_text='Comma separated. Dishes that use it, offered to families '
                                  'while no recipe in the book does.')

    def __str__(self):
        return self.name

    def to_raw(self):
        split = lambda s: [x.strip() for x in s.split(',') if x.strip()]  # noqa: E731
        raw = {'id': self.ingredient_id, 'name': self.name, 'category': self.category, 'shelfDays': self.shelf_days,
               'aliases': split(self.aliases), 'allergens': split(self.allergens), 'diet': self.diet}
        if self.kcal is not None:
            raw['nutrition'] = {'kcal': self.kcal, 'protein': self.protein or 0, 'carbs': self.carbs or 0, 'fat': self.fat or 0, 'fibre': self.fibre or 0}
        raw['measures'] = {k: v for k, v in {'cup': self.grams_per_cup, 'piece': self.grams_per_piece}.items() if v}
        if self.dish_ideas.strip():
            raw['dishIdeas'] = split(self.dish_ideas)
        return raw


class RecipePhoto(models.Model):
    """A dish photo an admin uploaded (kitchen/photos.py). It replaces the dish's built-in photo, if it has one. Kept in the
    database, already resized, so it survives redeploys and is in backups."""
    recipe_id = models.CharField('Recipe', max_length=40, unique=True)
    large = models.BinaryField(editable=False)  # 1200 x 900 WebP, for the recipe page
    small = models.BinaryField(editable=False)  # 480 x 360 WebP, for dish cards
    credit = models.CharField(max_length=120, blank=True, help_text='Who took it, if they should be credited.')
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Photo of {self.recipe_id}'

    @property
    def version(self):
        return int(self.updated_at.timestamp())


class WebPhoto(models.Model):
    """A real photo of a dish that isn't in the recipe book ('bhel puri' from Chef's AI), found on Wikimedia Commons or Openverse
    (kitchen/webphotos.py). Freely licensed, kept resized like RecipePhoto, with who to credit. A search that found nothing is
    kept too (no large/small), so it isn't repeated every time."""
    key = models.CharField(max_length=24, unique=True, editable=False)  # from the dish's name
    name = models.CharField(max_length=120)
    large = models.BinaryField(null=True, editable=False)  # 1200 x 900 WebP
    small = models.BinaryField(null=True, editable=False)  # 480 x 360 WebP
    credit = models.JSONField(null=True, blank=True)  # {'by', 'license', 'licenseUrl', 'link', 'source', 'title'}
    checked_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Photo of {self.name}' if self.credit else f'No photo found for {self.name}'

    @property
    def version(self):
        return int(self.checked_at.timestamp())


class MissingIngredient(models.Model):
    """Something families put in their kitchen that isn't in Ballava's ingredient list yet ('kohlrabi'), so admins can
    add it (kitchen/missing.py). Admins see how many families added it, never which ones."""
    NEW, ADDED, DISMISSED = 'new', 'added', 'dismissed'
    STATUS = [(NEW, 'To add'), (ADDED, 'Added to Ballava'), (DISMISSED, 'Not needed')]

    item_id = models.CharField('Id', max_length=40, unique=True, help_text="The id families' items have. Add the ingredient with it, and they link up.")
    name = models.CharField(max_length=60)
    category = models.CharField('Best guess', max_length=30, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default=NEW, db_index=True)
    added_as = models.CharField('Added as', max_length=40, blank=True, help_text='The ingredient that covers it now.')
    households = models.ManyToManyField(Household, blank=True, related_name='+', editable=False)  # for counting, never shown
    first_seen = models.DateTimeField('First added', auto_now_add=True)
    last_seen = models.DateTimeField('Last added', default=timezone.now)

    class Meta:
        verbose_name = 'missing ingredient'

    def __str__(self):
        return self.name


class Rescue(models.Model):
    rescue_id = models.SlugField('Id', max_length=40, unique=True)
    title = models.CharField('Problem', max_length=80)
    keywords = models.CharField('Search words', max_length=300, blank=True)
    fixes = models.TextField(help_text='One fix per line.')
    myth = models.CharField('Myth check', max_length=400, blank=True)

    def __str__(self):
        return self.title

    def to_raw(self):
        raw = {'id': self.rescue_id, 'title': self.title, 'keywords': self.keywords,
               'fixes': [x.strip() for x in self.fixes.splitlines() if x.strip()]}
        if self.myth:
            raw['myth'] = self.myth
        return raw


class Announcement(models.Model):
    text = models.CharField(max_length=240)
    active = models.BooleanField('Show to users', default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.text


class Festival(models.Model):
    name = models.CharField(max_length=80)
    date = models.DateField(help_text='Dates change every year and vary by region. Check your panchang.')
    fast = models.BooleanField('Fasting day', default=False)

    class Meta:
        ordering = ['date']

    def __str__(self):
        return f'{self.name} ({self.date})'


# ---------------------------------------------------------------- help & support
class SupportRequest(models.Model):
    """A problem or question someone sent to the Ballava team from the app (More, Help & support).
    Only that person and admins see it: not their family. Admins answer it in the admin portal.
    Deleted with their account, and 6 months after it was resolved."""
    OPEN, IN_PROGRESS, RESOLVED = 'open', 'in_progress', 'resolved'
    STATUS = [(OPEN, 'Open'), (IN_PROGRESS, 'In progress'), (RESOLVED, 'Resolved')]
    CATEGORIES = [('problem', "Something isn't working"), ('account', 'Sign-in or account'),
                  ('recipe', 'A recipe or ingredient is wrong'), ('idea', 'Idea or suggestion'), ('other', 'Something else')]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='support_requests')
    category = models.CharField('About', max_length=10, choices=CATEGORIES, default='problem')
    subject = models.CharField(max_length=100)
    status = models.CharField(max_length=12, choices=STATUS, default=OPEN, db_index=True)
    device = models.CharField('Browser', max_length=300, blank=True, help_text='The browser it was sent from, to help find the problem.')
    created_at = models.DateTimeField('Sent', auto_now_add=True)
    updated_at = models.DateTimeField('Last update', auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    user_seen_at = models.DateTimeField(null=True, blank=True, editable=False)  # replies after this are "new" for them

    class Meta:
        verbose_name = 'support request'

    def __str__(self):
        return f'#{self.pk} {self.subject}'


class SupportMessage(models.Model):
    """One message in a support request: from the person who sent it, or a reply from the team."""
    ticket = models.ForeignKey(SupportRequest, on_delete=models.CASCADE, related_name='messages')
    from_team = models.BooleanField(default=False)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    text = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'pk']


class Housekeeping(models.Model):
    """When a regular clean-up job last ran, and what it did (shown on the admin dashboard)."""
    name = models.CharField(max_length=40, primary_key=True)
    last_run = models.DateField()
    details = models.JSONField(default=dict)


class CatalogStamp(models.Model):
    """Goes up whenever admins change content, so every server process reloads the recipe book."""
    value = models.PositiveIntegerField(default=0)


class PushSubscription(models.Model):
    """A phone or browser that asked for Ballava's alerts (Settings -> Phone alerts). `endpoint`, `p256dh` and `auth` are
    what the browser gave (Web Push); `lang` and `tz` say how and when to word and send them. `told` remembers what was
    already said ({'low:atta': '2026-12-05'}), so the same thing isn't repeated every day."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='push_subscriptions')
    endpoint = models.URLField(max_length=1000, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    lang = models.CharField(max_length=5, default='en')
    tz = models.IntegerField(default=-330)  # minutes, as the browser's getTimezoneOffset() gives: India is -330
    told = models.JSONField(default=dict, blank=True)
    last_sent_on = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
