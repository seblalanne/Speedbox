"""VLANs made in the interface are kept in config/ and made again when SpeedBox starts."""
import json
import subprocess
from pathlib import Path

import pytest

import netconfig.vlan
import web.ftp

CREATE = '/api/network/vlan'
DELETE = '/api/network/vlan/delete'


@pytest.fixture
def saved(tmp_path):
    path = tmp_path / 'vlans.json'

    def read():
        return json.loads(path.read_text()) if path.exists() else []

    read.path = path
    return read


def post(app, url, **body):
    return app.app.test_client().post(url, json=body).get_json()


@pytest.fixture
def commands_run(monkeypatch):
    run, failing = [], {}

    def fake_run(cmd, **kwargs):
        run.append(list(cmd))
        error = next((text for prefix, text in failing.items()
                      if ' '.join(cmd).startswith(prefix)), '')
        if error and kwargs.get('check'):
            raise subprocess.CalledProcessError(1, cmd, '', error)
        return subprocess.CompletedProcess(cmd, 1 if error else 0, '', error)

    monkeypatch.setattr(subprocess, 'run', fake_run)
    return run, failing


def test_a_created_vlan_is_saved(app, commands_run, saved):
    assert post(app, CREATE, interface='eth0', vlan_id='10', ip='10.0.0.2')['success'] is True

    assert saved() == [{'interface': 'eth0', 'vlan_id': 10, 'ip': '10.0.0.2/24'}]


def test_creating_it_again_replaces_the_address_and_no_address_keeps_it(app, commands_run, saved):
    post(app, CREATE, vlan_id='10', ip='10.0.0.2/24')
    post(app, CREATE, vlan_id='10', ip='10.0.0.3/24')
    post(app, CREATE, vlan_id='10')

    assert saved() == [{'interface': 'eth0', 'vlan_id': 10, 'ip': '10.0.0.3/24'}]


def test_a_vlan_that_failed_is_not_saved(app, commands_run, saved):
    commands_run[1]['ip link add'] = 'Operation not permitted'

    assert post(app, CREATE, vlan_id='10')['success'] is False
    assert saved() == []


def test_a_deleted_vlan_is_forgotten_and_the_others_stay(app, commands_run, saved):
    post(app, CREATE, vlan_id='10')
    post(app, CREATE, vlan_id='20')

    assert post(app, DELETE, vlan_id='10')['success'] is True
    assert [entry['vlan_id'] for entry in saved()] == [20]


def test_a_saved_vlan_that_no_longer_exists_can_still_be_forgotten(app, commands_run, saved):
    post(app, CREATE, vlan_id='10')
    commands_run[1]['ip link delete'] = 'Cannot find device "eth0.10"'

    assert post(app, DELETE, vlan_id='10')['success'] is True
    assert saved() == []


def test_a_vlan_that_could_not_be_deleted_stays_saved(app, commands_run, saved):
    post(app, CREATE, vlan_id='10')
    commands_run[1]['ip link delete'] = 'Operation not permitted'

    assert post(app, DELETE, vlan_id='10')['success'] is False
    assert [entry['vlan_id'] for entry in saved()] == [10]


def test_saved_vlans_are_made_again_with_the_parent_up(app, commands_run, saved):
    saved.path.write_text(json.dumps([{'interface': 'eth0', 'vlan_id': 10, 'ip': '10.0.0.2/24'},
                                      {'interface': 'eth0', 'vlan_id': 20, 'ip': None}]))

    netconfig.vlan.restore_vlans()

    run = commands_run[0]
    assert run.index(['ip', 'link', 'set', 'dev', 'eth0', 'up']) < run.index(
        ['ip', 'link', 'add', 'link', 'eth0', 'name', 'eth0.10', 'type', 'vlan', 'id', '10'])
    assert ['ip', 'addr', 'add', '10.0.0.2/24', 'dev', 'eth0.10'] in run
    assert ['ip', 'link', 'set', 'eth0.20', 'up'] in run


def test_one_vlan_that_fails_does_not_stop_the_others(app, commands_run, saved):
    saved.path.write_text(json.dumps([{'interface': 'eth0', 'vlan_id': 10, 'ip': None},
                                      {'interface': 'eth0', 'vlan_id': 20, 'ip': None}]))
    commands_run[1]['ip link add link eth0 name eth0.10'] = 'refused'

    netconfig.vlan.restore_vlans()

    assert ['ip', 'link', 'set', 'eth0.20', 'up'] in commands_run[0]


@pytest.mark.parametrize('entry', [
    {'interface': 'wlan0', 'vlan_id': 10},
    {'interface': '-all', 'vlan_id': 10},
    {'interface': 'eth0', 'vlan_id': 4095},
    {'interface': 'eth0', 'vlan_id': 10, 'ip': 'nonsense'},
    'eth0.10',
])
def test_an_invalid_saved_entry_runs_nothing(app, commands_run, saved, entry):
    saved.path.write_text(json.dumps([entry]))

    netconfig.vlan.restore_vlans()

    assert commands_run[0] == []


def test_an_unreadable_list_is_left_alone(app, commands_run, saved):
    saved.path.write_text('{broken')

    netconfig.vlan.restore_vlans()
    reply = post(app, CREATE, vlan_id='10')

    assert reply['success'] is False and 'vlans.json' in reply['message']
    assert saved.path.read_text() == '{broken'


def test_the_ftp_password_survives_a_restart(app, commands_run, saved, monkeypatch):
    forgotten = []
    monkeypatch.setattr(web.ftp, 'forget_ftp_password', lambda: forgotten.append(True))
    saved.path.write_text(json.dumps([{'interface': 'eth0', 'vlan_id': 10, 'ip': None}]))

    netconfig.vlan.restore_vlans()

    assert forgotten == []


def test_speedbox_restores_the_vlans_when_it_starts(app):
    start = Path(app.__file__).read_text().split("if __name__ == '__main__':")[1]

    assert 'restore_vlans()' in start.split('socketio.run(')[0]
