"""When admins change recipes, ingredients, fixes, announcements, festivals or dish photos, tell every server process (and phone)."""
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Announcement, Festival, HiddenRecipe, Ingredient, Recipe, RecipePhoto, Rescue

WATCHED = (Recipe, HiddenRecipe, Ingredient, Rescue, Announcement, Festival, RecipePhoto)


@receiver(post_save)
@receiver(post_delete)
def content_changed(sender, **kwargs):
    if sender in WATCHED:
        from .catalog import bump
        bump()
    if sender is Ingredient and kwargs.get('signal') is post_save:
        from .missing import settle
        settle()  # items families asked for that Ballava has now come off the admins' list
