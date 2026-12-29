"""A change of network or DNS could redirect the FTP host: the password is typed again."""
import json
import os
import subprocess

import pytest

import core.settings

SAVED = {'protocol': 'ftp', 'host': 'files.lan', 'port': 21, 'username': 'u',
         'password': 's3cret', 'save_password': True}
CHANGES = [
    ('/api/network/apply', {'mode': 'dhcp'}),
    ('/api/network/apply', {'mode': 'static', 'ip': '192.0.2.5', 'mask': '24',
                            'dns': '192.0.2.53'}),
    ('/api/network/vlan', {'interface': 'eth0', 'vlan_id': 10}),
    ('/api/network/vlan/delete', {'interface': 'eth0', 'vlan_id': 10}),
]


@pytest.fixture
def commands(app, monkeypatch):
    """The system commands run; those listed in `failing` answer with an error."""
    failing = []

    def run(cmd, **kwargs):
        code = 1 if any(cmd[:len(part)] == part for part in failing) else 0
        if code and kwargs.get('check'):
            raise subprocess.CalledProcessError(code, cmd)
        output = ''
        if cmd[:3] == ['ip', '-o', 'addr']:  # a DHCP lease was obtained
            output = '2: eth0    inet 10.0.0.9/24 scope global eth0\n'
        return subprocess.CompletedProcess(cmd, code, output, 'refused' if code else '')

    monkeypatch.setattr(subprocess, 'run', run)
    with open(core.settings.INTERFACES_FILE, 'w') as handle:
        handle.write('allow-hotplug eth0\niface eth0 inet dhcp\n')
    return failing


@pytest.fixture
def client(app, commands):
    client = app.app.test_client()
    client.post('/api/ftp/config', json=SAVED)
    return client


def stored(app):
    with open(core.settings.FTP_CONFIG_FILE) as handle:
        return json.load(handle)


@pytest.mark.parametrize('url, body', CHANGES)
def test_the_password_is_forgotten(app, client, url, body):
    assert client.post(url, json=body).get_json()['success'] is True

    config = client.get('/api/ftp/config').get_json()
    assert config['has_password'] is False and config['password_forgotten'] is True
    assert config['host'] == 'files.lan'
    assert not {'password_enc', 'password_b64'} & set(stored(app))


@pytest.mark.parametrize('body', [{'mode': 'other'}, {'mode': 'static', 'ip': 'x'}])
def test_a_refused_change_keeps_it(client, body):
    client.post('/api/network/apply', json=body)

    assert client.get('/api/ftp/config').get_json()['has_password'] is True


def test_the_notice_stays_until_the_password_is_typed_again(client):
    client.post(*CHANGES[0][:1], json=CHANGES[0][1])
    client.post('/api/ftp/config', json={**SAVED, 'password': ''})
    assert client.get('/api/ftp/config').get_json()['password_forgotten'] is True

    client.post('/api/ftp/config', json=SAVED)

    config = client.get('/api/ftp/config').get_json()
    assert config['has_password'] is True and 'password_forgotten' not in config


def test_without_saved_password_nothing_is_announced(app, client):
    client.post('/api/ftp/config', json={**SAVED, 'password': '', 'save_password': False})

    client.post('/api/network/apply', json={'mode': 'dhcp'})

    assert 'password_forgotten' not in stored(app)


@pytest.mark.parametrize('flag, word', [('password_forgotten', 'ressaisissez'),
                                        ('password_lost', 'ressaisissez')])
def test_the_network_page_asks_for_it(flag, word):
    from pages import run_page

    responses = {'/api/ftp/config': {'host': 'files.lan', flag: True, 'has_password': False}}
    probe = 'document.getElementById("ftpStatus").textContent'

    assert word in run_page('network.html', responses=responses, probe=probe)['probe'].lower()


@pytest.mark.parametrize('url, body, command', [
    (*CHANGES[2], ['ip', 'link', 'add']),
    (*CHANGES[3], ['ip', 'link', 'delete']),
])
def test_an_operation_that_changed_nothing_keeps_the_password(client, commands, url, body,
                                                              command):
    commands.append(command)

    assert client.post(url, json=body).get_json()['success'] is False

    assert client.get('/api/ftp/config').get_json()['has_password'] is True


def test_an_unreadable_network_file_keeps_the_password(app, client):
    os.remove(core.settings.INTERFACES_FILE)

    assert client.post(*CHANGES[0][:1], json=CHANGES[0][1]).get_json()['success'] is False

    assert client.get('/api/ftp/config').get_json()['has_password'] is True


@pytest.mark.parametrize('url, body, command', [
    (*CHANGES[1], ['ip', 'addr', 'add']),
    (*CHANGES[2], ['ip', 'link', 'set']),
])
def test_a_change_stopped_half_way_forgets_it(client, commands, url, body, command):
    commands.append(command)

    assert client.post(url, json=body).get_json()['success'] is False

    assert client.get('/api/ftp/config').get_json()['has_password'] is False


@pytest.mark.parametrize('action', ['applyIP()', 'addVlan()', 'delVlan()'])
def test_the_network_page_reads_the_ftp_settings_again(action):
    from pages import run_page

    before = {'host': 'files.lan', 'has_password': True}
    after = {'host': 'files.lan', 'has_password': False, 'password_forgotten': True}
    responses = {'GET /api/ftp/config': {'__sequence': [before, after]},
                 'POST /api/network/apply': {'success': True},
                 'POST /api/network/vlan': {'success': True},
                 'POST /api/network/vlan/delete': {'success': True}}
    probe = 'document.getElementById("ftpStatus").textContent'

    page = run_page('network.html', action, responses=responses, probe=probe)

    assert 'ressaisissez' in page['probe']
