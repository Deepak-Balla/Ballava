"""Locked backups (kitchen/backup.py, manage.py backup_data / restore_backup)."""
import json

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from kitchen import backup

PASS = 'pressure cooker whistles thrice'


def test_lock_and_unlock():
    data = '{"pantry": ["dal", "चावल"]}'.encode()
    locked = backup.lock(data, PASS)
    assert locked.startswith(backup.MAGIC) and b'pantry' not in locked and 'चावल'.encode() not in locked
    assert backup.unlock(locked, PASS) == data
    assert backup.lock(data, PASS) != locked, 'a fresh salt and nonce every time'


def test_wrong_passphrase_short_passphrase_and_tampering_are_refused():
    locked = backup.lock(b'family data', PASS)
    with pytest.raises(backup.BackupError, match='Wrong passphrase'):
        backup.unlock(locked, PASS + '!')
    tampered = locked[:-1] + bytes([locked[-1] ^ 1])
    with pytest.raises(backup.BackupError, match='changed'):
        backup.unlock(tampered, PASS)
    with pytest.raises(backup.BackupError, match='changed'):
        backup.unlock(locked[:-5], PASS)
    with pytest.raises(backup.BackupError, match='not a Ballava backup'):
        backup.unlock(b'{"plain": "json"}', PASS)
    with pytest.raises(backup.BackupError, match='at least 20'):
        backup.lock(b'x', 'short')


@pytest.mark.django_db
def test_backup_and_restore_commands(make_user, tmp_path, monkeypatch, capsys):
    make_user()
    monkeypatch.delenv('BACKUP_PASSPHRASE', raising=False)
    with pytest.raises(CommandError, match='BACKUP_PASSPHRASE'):
        call_command('backup_data', out=str(tmp_path / 'x.backup'))
    monkeypatch.setenv('BACKUP_PASSPHRASE', PASS)
    target = tmp_path / 'week' / 'ballava.backup'
    call_command('backup_data', out=str(target))
    said = capsys.readouterr().out
    assert '1 accounts, 1 families' in said and PASS not in said
    assert b'user1@ballava.test' not in target.read_bytes()

    call_command('restore_backup', str(target))
    rows = json.loads((tmp_path / 'week' / 'ballava.json').read_text(encoding='utf-8'))
    assert any(r['model'] == 'auth.user' and r['fields']['email'] == 'user1@ballava.test' for r in rows)
    assert not any(r['model'] in ('kitchen.attempt', 'sessions.session') for r in rows)
    with pytest.raises(CommandError, match='already exists'):
        call_command('restore_backup', str(target))
    monkeypatch.setenv('BACKUP_PASSPHRASE', 'not the passphrase at all, sorry')
    with pytest.raises(CommandError, match='Wrong passphrase'):
        call_command('restore_backup', str(target), out=str(tmp_path / 'other.json'))
