# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Secret files: replaced in one step, readable by their owner only."""
import logging
import os
import secrets
import tempfile

from cryptography.fernet import Fernet

PRIVATE_MODE = 0o600
SECRET_KEY_BYTES = 32
_log = logging.getLogger(__name__)


def write_private(path, content):
    """Replace `path` with `content` (bytes): the old or the new content, never a part."""
    target = os.path.realpath(path)
    # mkstemp creates the file in 0600: the secret is never readable by others.
    handle, temporary = tempfile.mkstemp(dir=os.path.dirname(target), prefix='private-',
                                         suffix='.tmp')
    try:
        with os.fdopen(handle, 'wb') as out:
            out.write(content)
            os.fchmod(out.fileno(), PRIVATE_MODE)
            _keep_owner(out.fileno(), target)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, target)
    except BaseException:
        os.unlink(temporary)
        raise


def _keep_owner(descriptor, target):
    if os.geteuid() != 0:
        return
    try:
        previous = os.stat(target)
    except FileNotFoundError:
        return
    os.fchown(descriptor, previous.st_uid, previous.st_gid)


def _load_or_create(path, generate, is_usable, lost):
    try:
        with open(path, 'rb') as handle:
            key = handle.read().strip()
    except FileNotFoundError:
        key = None
    if key is not None:
        if is_usable(key):
            return key
        _log.warning('%s is empty or damaged, a new key is created: %s', path, lost)
    key = generate()
    write_private(path, key)
    return key


def _is_fernet_key(key):
    try:
        Fernet(key)
    except ValueError:
        return False
    return True


def fernet_key(path):
    return _load_or_create(path, Fernet.generate_key, _is_fernet_key,
                           'the saved FTP password is lost and must be typed again')


def secret_key(path):
    return _load_or_create(path, _new_secret_key, _is_secret_key,
                           'open sessions are closed').decode()


def _is_secret_key(key):
    """At least as long as a generated one: a shorter one was cut off."""
    return key.isascii() and len(key) >= SECRET_KEY_BYTES * 2


def _new_secret_key():
    return secrets.token_hex(SECRET_KEY_BYTES).encode()
