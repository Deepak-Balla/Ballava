"""python manage.py backup_data: the whole database in one locked file (see kitchen/backup.py).

Set BACKUP_PASSPHRASE first (20 characters or more). The weekly GitHub backup (.github/workflows/backup.yml) runs this; you can
run it yourself too, with DATABASE_URL set as in DEPLOY.md. To open one: manage.py restore_backup <file>."""
import io
import json
import os
from datetime import date
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from kitchen import backup
from kitchen.management.commands.export_data import LEFT_OUT


class Command(BaseCommand):
    help = 'Saves the whole database to one file locked with BACKUP_PASSPHRASE.'

    def add_arguments(self, parser):
        parser.add_argument('--out', help='Where to save it (default: ballava-<date>.backup in this folder).')

    def handle(self, *args, out=None, **options):
        passphrase = os.environ.get('BACKUP_PASSPHRASE', '')
        try:
            backup.check_passphrase(passphrase)
        except backup.BackupError as err:
            raise CommandError(str(err)) from None
        dump = io.StringIO()
        call_command('dumpdata', exclude=LEFT_OUT, use_natural_foreign_keys=True, stdout=dump, verbosity=0)
        data = dump.getvalue().encode('utf-8')
        rows = json.loads(data)
        locked = backup.lock(data, passphrase)
        if backup.unlock(locked, passphrase) != data:  # never leave a backup that doesn't open
            raise CommandError('The backup did not open again after locking it, so it was not saved.')
        path = Path(out or f'ballava-{date.today().isoformat()}.backup')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(locked)
        kinds = {}
        for row in rows:
            kinds[row['model']] = kinds.get(row['model'], 0) + 1
        self.stdout.write(self.style.SUCCESS(
            f'Saved {path} ({len(locked) // 1024 + 1} KB): {kinds.get("auth.user", 0)} accounts, '
            f'{kinds.get("kitchen.household", 0)} families, {len(rows)} rows in all. Only your passphrase opens it.'))
