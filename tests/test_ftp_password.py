"""The FTP password is never sent back, and never reused towards another host."""
import base64
import ftplib
import json
from pathlib import Path

import paramiko
import pytest

import core.settings
import web.runtime

SAVED = {'protocol': 'ftp', 'host': 'files.lan', 'port': 21, 'username': 'u',
         'password': 's3cret', 'save_password': True}


@pytest.fixture
def client(app):
    return app.app.test_client()


@pytest.fixture
def logins(app, monkeypatch):
    seen = []

    class FakeFtp:
        def connect(self, host, port, timeout=None):
            self.host = host

        def login(self, user, password):
            seen.append((self.host, password))

        def prot_p(self):
            pass

        def pwd(self):
            return '/'

        def cwd(self, path):
            pass

        def nlst(self, path):
            return []

        def close(self):
            pass

        def storbinary(self, command, stream):
            pass

        def quit(self):
            pass

    class FakeSsh:
        def set_missing_host_key_policy(self, policy):
            pass

        def connect(self, host, password=None, **kwargs):
            seen.append((host, password))
            raise OSError('stop here')

    monkeypatch.setattr(ftplib, 'FTP', FakeFtp)
    monkeypatch.setattr(ftplib, 'FTP_TLS', FakeFtp)
    monkeypatch.setattr(paramiko, 'SSHClient', FakeSsh)
    return seen


def save(client, **changes):
    return client.post('/api/ftp/config', json={**SAVED, **changes})


def test_get_never_returns_the_password(client):
    save(client)

    response = client.get('/api/ftp/config')

    assert b's3cret' not in response.data
    config = response.get_json()
    assert config['has_password'] is True
    assert not {'password', 'password_enc', 'password_b64'} & set(config)


def test_get_hides_a_legacy_base64_password(app, client):
    legacy = {'host': 'files.lan', 'password_b64': base64.b64encode(b's3cret').decode()}
    with open(core.settings.FTP_CONFIG_FILE, 'w') as f:
        json.dump(legacy, f)

    assert client.get('/api/ftp/config').get_json() == {'host': 'files.lan', 'has_password': True}


def test_get_reports_no_password(client):
    save(client, password='')

    assert client.get('/api/ftp/config').get_json()['has_password'] is False


@pytest.mark.parametrize('url', ['/api/ftp/test', '/api/ftp/send'])
@pytest.mark.parametrize('protocol', ['ftp', 'sftp'])
@pytest.mark.parametrize('host, expected', [
    ('files.lan', 's3cret'), ('FILES.lan', 's3cret'), ('evil.example', ''),
])
def test_empty_password_reuses_the_stored_one_only_for_its_host(
        app, client, logins, url, protocol, host, expected):
    save(client, protocol=protocol)
    web.runtime.save_result('ping', {'target': 'x'})

    client.post(url, json={**SAVED, 'protocol': protocol, 'host': host, 'password': ''})

    assert logins == [(host, expected)]


def test_a_typed_password_wins(client, logins):
    save(client)

    client.post('/api/ftp/test', json={**SAVED, 'password': 'typed'})

    assert logins == [('files.lan', 'typed')]


@pytest.mark.parametrize('host, expected', [('files.lan', 's3cret'), ('evil.example', '')])
def test_saving_an_empty_password_keeps_it_only_for_the_same_host(client, logins, host, expected):
    save(client)

    save(client, host=host, password='')
    client.post('/api/ftp/test', json={**SAVED, 'host': host, 'password': ''})

    assert logins == [(host, expected)]


def test_unchecking_save_password_forgets_it(client):
    save(client)

    save(client, password='', save_password=False)

    assert client.get('/api/ftp/config').get_json()['has_password'] is False


@pytest.mark.parametrize('url', ['/api/ftp/test', '/api/ftp/send'])
def test_a_bad_port_is_refused(client, logins, url):
    response = client.post(url, json={**SAVED, 'port': 'abc'})

    assert response.get_json()['success'] is False
    assert logins == []


@pytest.mark.parametrize('change', [
    {'port': 2121}, {'protocol': 'sftp'}, {'tls': True}, {'username': 'other'},
])
def test_the_stored_password_needs_the_same_connection(client, logins, change):
    save(client)

    client.post('/api/ftp/test', json={**SAVED, 'password': '', **change})

    assert [password for _, password in logins] == ['']


@pytest.mark.parametrize('change', [
    {'port': 2121}, {'protocol': 'sftp'}, {'tls': True}, {'username': 'other'},
])
def test_saving_another_connection_drops_the_stored_password(client, change):
    save(client)

    save(client, password='', **change)

    assert client.get('/api/ftp/config').get_json()['has_password'] is False


def test_a_port_sent_as_text_is_the_same_port(client, logins):
    save(client)

    client.post('/api/ftp/test', json={**SAVED, 'port': '21', 'password': ''})

    assert logins == [('files.lan', 's3cret')]


@pytest.mark.parametrize('route', ['/api/ftp/test', '/api/ftp/send'])
def test_sftp_never_tries_the_keys_of_the_box(app, client, monkeypatch, route):
    # Nothing to send, nothing connected
    Path(core.settings.RESULTS_DIR, 'one.json').write_text('{}')
    asked = []

    class KeyWatchingSsh:
        def set_missing_host_key_policy(self, policy):
            pass

        def connect(self, host, **kwargs):
            asked.append(kwargs)
            raise OSError('stop here')

    monkeypatch.setattr(paramiko, 'SSHClient', KeyWatchingSsh)

    client.post(route, json={'protocol': 'sftp', 'host': 'files.lan', 'port': 22,
                             'username': 'root', 'password': ''})

    assert [(k['look_for_keys'], k['allow_agent']) for k in asked] == [(False, False)]


def test_a_sending_that_fails_closes_its_connection(app, client, logins, monkeypatch):
    closed = []

    def refuse(self, command, stream):
        raise ftplib.error_perm('553 read-only')

    monkeypatch.setattr(ftplib.FTP, 'storbinary', refuse)
    monkeypatch.setattr(ftplib.FTP, 'close', lambda self: closed.append(True))
    web.runtime.save_result('ping', {'target': 'gw'})

    answer = client.post('/api/ftp/send', json={**SAVED, 'remote_path': '/in'}).get_json()

    assert answer['message_key'] == 'srv.send_error'
    assert closed == [True]
