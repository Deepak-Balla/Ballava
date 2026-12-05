"""`python manage.py vapid_keys`: make the key phone alerts need. Put the line it prints in your .env (or your host's settings).

Keep it secret, and keep it: browsers that signed up for alerts are tied to it. A new key means everyone turns alerts on again.
"""
from django.core.management.base import BaseCommand

from kitchen import push


class Command(BaseCommand):
    help = 'Print a new VAPID key for phone alerts (Web Push).'

    def handle(self, *args, **options):
        private, public = push.new_keys()
        self.stdout.write('Add this to your .env (keep it secret):\n')
        self.stdout.write(f'VAPID_PRIVATE_KEY={private}\n')
        self.stdout.write(f'(Its public key, which browsers get from /api/push/key: {public})')
