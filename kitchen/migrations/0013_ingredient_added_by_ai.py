from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('kitchen', '0012_push_subscription'),
    ]

    operations = [
        migrations.AddField(
            model_name='ingredient',
            name='added_by_ai',
            field=models.BooleanField(default=False, help_text='The AI added it when a family put it in their kitchen. Check the details, then untick this.', verbose_name='Added by AI'),
        ),
        migrations.AddField(
            model_name='ingredient',
            name='dish_ideas',
            field=models.CharField(blank=True, help_text='Comma separated. Dishes that use it, offered to families while no recipe in the book does.', max_length=300),
        ),
    ]
