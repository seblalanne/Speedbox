"""Keys and the FTP configuration are replaced in one step and readable by their owner only."""
import logging
import os
import stat

import pytest
from cryptography.fernet import Fernet

import core.settings
import web.ftp
from core import private_files

SAVED = {'protocol': 'ftp', 'host': 'files.lan', 'port': 21, 'username': 'u',
         'password': 's3cret', 'save_password': True}


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def test_the_file_is_private_from_its_creation(tmp_path):
    target = tmp_path / 'key'
    target.write_bytes(b'old')
    target.chmod(0o644)

    private_files.write_private(str(target), b'new')

    assert target.read_bytes() == b'new' and mode(target) == 0o600
    assert os.listdir(tmp_path) == ['key']


def test_a_failed_write_keeps_the_previous_content(tmp_path, monkeypatch):
    target = tmp_path / 'key'
    target.write_bytes(b'old')

    def fail(*args):
        raise OSError('disk full')

    monkeypatch.setattr(os, 'replace', fail)
    with pytest.raises(OSError):
        private_files.write_private(str(target), b'new')

    assert target.read_bytes() == b'old' and os.listdir(tmp_path) == ['key']


@pytest.mark.parametrize('content', [b'', b'\n', b'truncated'])
def test_an_unusable_fernet_key_is_replaced_and_reported(tmp_path, caplog, content):
    path = tmp_path / '.fernet_key'
    path.write_bytes(content)

    with caplog.at_level(logging.WARNING):
        key = private_files.fernet_key(str(path))

    Fernet(key)
    assert path.read_bytes() == key and mode(path) == 0o600
    assert 'FTP password' in caplog.text


def test_a_valid_key_is_kept_and_a_first_one_is_silent(tmp_path, caplog):
    path = str(tmp_path / '.fernet_key')

    with caplog.at_level(logging.WARNING):
        first = private_files.fernet_key(path)

    assert private_files.fernet_key(path) == first and not caplog.text


@pytest.mark.parametrize('content', [b'', b'0f3a', b'\xff' * 64])
def test_an_unusable_secret_key_is_replaced(tmp_path, content):
    path = tmp_path / '.secret_key'
    path.write_bytes(content)

    key = private_files.secret_key(str(path))

    assert len(key) == 64 and private_files.secret_key(str(path)) == key
    assert mode(path) == 0o600


def test_the_ftp_configuration_is_private(app):
    app.app.test_client().post('/api/ftp/config', json=SAVED)

    assert mode(core.settings.FTP_CONFIG_FILE) == 0o600


def test_a_password_that_cannot_be_read_any_more_is_announced(app, monkeypatch):
    client = app.app.test_client()
    client.post('/api/ftp/config', json=SAVED)
    other = Fernet(Fernet.generate_key())
    monkeypatch.setattr(web.ftp, 'cipher', lambda: other)

    config = client.get('/api/ftp/config').get_json()

    assert config['has_password'] is False and config['password_lost'] is True
