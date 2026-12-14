"""python manage.py restore_backup ballava-2026-12-14.backup: opens a locked backup (see backup_data) into a JSON file.

It asks for the passphrase (or reads BACKUP_PASSPHRASE). Then put it into a new, empty database with
manage.py import_data <the .json file>, and delete the .json afterwards: it holds families' private data."""
import getpass
import json
import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from kitchen import backup


class Command(BaseCommand):
    help = 'Opens a file made by backup_data into a JSON file that import_data loads.'

    def add_arguments(self, parser):
        parser.add_argument('file')
        parser.add_argument('--out', help='The JSON file to write (default: the backup\'s name with .json).')

    def handle(self, *args, file, out=None, **options):
        source = Path(file)
        if not source.is_file():
            raise CommandError(f'No file at {source}.')
        passphrase = os.environ.get('BACKUP_PASSPHRASE') or getpass.getpass('Backup passphrase: ')
        try:
            data = backup.unlock(source.read_bytes(), passphrase)
        except backup.BackupError as err:
            raise CommandError(str(err)) from None
        target = Path(out or source.with_suffix('.json'))
        if target.exists():
            raise CommandError(f'{target} already exists: move it away or choose another name with --out.')
        target.write_bytes(data)
        self.stdout.write(self.style.SUCCESS(
            f'Opened {len(json.loads(data))} rows into {target}. Next: manage.py import_data {target} (into a new, empty database), '
            'then delete the .json file.'))
