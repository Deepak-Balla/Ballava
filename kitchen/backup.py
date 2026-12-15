"""Locked backups: the whole database in one file that only your passphrase opens (manage.py backup_data / restore_backup).

The file is the same data export_data makes, squeezed (gzip) and then locked with AES-256-GCM, using a key made from your
passphrase with scrypt (slow on purpose, so guessing passphrases is impractically slow). Anyone can download a file GitHub keeps
for a public project; without the passphrase it is noise, and any change to it is noticed when it's opened.

Layout: MAGIC, then 16 bytes of salt, 12 bytes of nonce, then the locked data (its last 16 bytes are the GCM tag).
"""
import gzip
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b'BALLAVA-BACKUP-1\n'
SHORTEST = 20  # characters: a long passphrase is what keeps a backup on a public page safe
_SCRYPT = {'length': 32, 'n': 2 ** 15, 'r': 8, 'p': 1}  # about 32 MB of memory and a fraction of a second per try


class BackupError(Exception):
    pass


def check_passphrase(passphrase):
    if len(passphrase or '') < SHORTEST:
        raise BackupError(f'BACKUP_PASSPHRASE must be at least {SHORTEST} characters (a few random words works well).')


def _key(passphrase, salt):
    return Scrypt(salt=salt, **_SCRYPT).derive(passphrase.encode('utf-8'))


def lock(data, passphrase):
    """bytes -> a locked backup (bytes)."""
    check_passphrase(passphrase)
    salt, nonce = os.urandom(16), os.urandom(12)
    return MAGIC + salt + nonce + AESGCM(_key(passphrase, salt)).encrypt(nonce, gzip.compress(data, 9), MAGIC)


def unlock(blob, passphrase):
    """A locked backup -> the bytes that went in. BackupError when it isn't one, or the passphrase is wrong."""
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 28 + 16:
        raise BackupError('This is not a Ballava backup file.')
    salt, nonce, locked = blob[len(MAGIC):len(MAGIC) + 16], blob[len(MAGIC) + 16:len(MAGIC) + 28], blob[len(MAGIC) + 28:]
    try:
        return gzip.decompress(AESGCM(_key(passphrase or '', salt)).decrypt(nonce, locked, MAGIC))
    except InvalidTag:
        raise BackupError('Wrong passphrase, or the file was changed or cut short.') from None
