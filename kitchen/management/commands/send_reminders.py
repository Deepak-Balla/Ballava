"""`python manage.py send_reminders`: send the daily phone alerts that are due now (see kitchen/reminders.py).

The app also sends them by itself when someone opens it. Use this from a scheduler, or add --now to send today's alert
to every phone that hasn't had it yet, whatever the time.
"""
from django.core.management.base import BaseCommand

from kitchen import push, reminders


class Command(BaseCommand):
    help = "Send the daily phone alerts that are due (--now: don't wait for REMINDER_HOUR)."

    def add_arguments(self, parser):
        parser.add_argument('--now', action='store_true', help="Send today's alert now, whatever the time.")

    def handle(self, *args, now=False, **options):
        if not push.public_key():
            self.stdout.write('Phone alerts are off: set VAPID_PRIVATE_KEY (python manage.py vapid_keys makes one).')
            return
        counts = reminders.send_due(force=now)
        self.stdout.write(self.style.SUCCESS(', '.join(f'{v} {k}' for k, v in counts.items())))
