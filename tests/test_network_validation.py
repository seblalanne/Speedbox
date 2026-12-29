"""Network configuration: nothing is written or executed before every value is validated."""
import subprocess
from pathlib import Path

import pytest

import core.settings
import netconfig.wired

INTERFACES = """auto lo
iface lo inet loopback

allow-hotplug eth0
iface eth0 inet dhcp

# WiFi AP
allow-hotplug wlan0
iface wlan0 inet static
address 192.168.10.1
"""

STATIC = {'mode': 'static', 'ip': '192.168.1.50', 'mask': '24',
          'gateway': '192.168.1.1', 'dns': '8.8.8.8'}


@pytest.fixture
def interfaces(app):
    path = Path(core.settings.INTERFACES_FILE)
    path.write_text(INTERFACES)
    return path


@pytest.fixture
def commands(app, monkeypatch):
    run = []

    def fake_run(cmd, **kwargs):
        run.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, '', '')

    monkeypatch.setattr(subprocess, 'run', fake_run)
    return run


def post(app, url, body):
    return app.app.test_client().post(url, json=body)


@pytest.mark.parametrize('field, value, key', [
    ('ip', '192.168.1.999', 'srv.ip_invalid'),
    ('ip', '192.168.1.5\npost-up id', 'srv.ip_invalid'),
    ('ip', 1234, 'srv.ip_invalid'),
    ('ip', '', 'srv.ip_required'),
    ('mask', '0', 'srv.cidr_invalid'),
    ('mask', '33', 'srv.cidr_invalid'),
    ('mask', '255.255.255.0', 'srv.cidr_invalid'),
    ('mask', '24\nx', 'srv.cidr_invalid'),
    ('mask', '\u00b2', 'srv.cidr_invalid'),
    ('gateway', '999.1.1.1', 'srv.gw_invalid'),
    ('gateway', '192.168.1.1\npost-up id', 'srv.gw_invalid'),
    ('dns', '8.8.8.8\npost-up touch /tmp/x', 'srv.dns_invalid'),
    ('dns', '8.8.8.8, evil', 'srv.dns_invalid'),
    ('dns', '8.8.8.8\n1.1.1.1', 'srv.dns_invalid'),
    ('dns', 'fe80::1%eth0\nx', 'srv.dns_invalid'),
])
def test_rejects_an_invalid_static_value_before_any_change(
        app, interfaces, commands, field, value, key):
    response = post(app, '/api/network/apply', {**STATIC, field: value})

    assert (response.status_code, response.get_json()['message_key']) == (400, key)
    assert interfaces.read_text() == INTERFACES
    assert not Path(str(interfaces) + '.bak').exists()
    assert commands == []


@pytest.mark.parametrize('dns', ['8.8.8.8,1.1.1.1', '8.8.8.8 1.1.1.1', ' 8.8.8.8, 1.1.1.1 '])
def test_applies_a_valid_static_configuration(app, interfaces, commands, dns):
    response = post(app, '/api/network/apply', {**STATIC, 'dns': dns})

    assert response.get_json()['success'] is True
    assert ('iface eth0 inet static\naddress 192.168.1.50\nnetmask 255.255.255.0\n'
            'gateway 192.168.1.1\ndns-nameservers 8.8.8.8 1.1.1.1\n') in interfaces.read_text()
    assert Path(core.settings.RESOLV_CONF).read_text() == 'nameserver 8.8.8.8\nnameserver 1.1.1.1\n'
    assert ['ip', 'addr', 'add', '192.168.1.50/24', 'dev', 'eth0'] in commands


def test_the_writer_itself_refuses_an_injected_value(app, interfaces):
    with pytest.raises(ValueError):
        netconfig.wired.write_eth0_config('static', '10.0.0.2', '24', '', '8.8.8.8\npost-up id')

    assert interfaces.read_text() == INTERFACES


@pytest.mark.parametrize('body, key', [
    ({'vlan_id': '0'}, 'srv.vlan_invalid'),
    ({'vlan_id': '4095'}, 'srv.vlan_invalid'),
    ({'vlan_id': '\u00b2'}, 'srv.vlan_invalid'),
    ({'vlan_id': '10\n'  'x'}, 'srv.vlan_invalid'),
    ({'vlan_id': '10', 'interface': '-all'}, 'srv.iface_invalid'),
    # A VLAN over the access point would leave the Wi-Fi firewall rules behind.
    ({'vlan_id': '10', 'interface': 'wlan0', 'ip': '10.9.9.1/24'}, 'srv.iface_invalid'),
    ({'vlan_id': '10', 'ip': 'nonsense'}, 'srv.ip_invalid'),
    ({'vlan_id': '10', 'ip': '10.0.0.1/33'}, 'srv.ip_invalid'),
    ({'vlan_id': '10', 'ip': '10.0.0.1/0'}, 'srv.ip_invalid'),
    ({'vlan_id': '10', 'ip': '10.0.0.1\n/24'}, 'srv.ip_invalid'),
])
def test_rejects_an_invalid_vlan_before_any_command(app, commands, body, key):
    response = post(app, '/api/network/vlan', body)

    assert (response.status_code, response.get_json()['message_key']) == (400, key)
    assert commands == []


@pytest.mark.parametrize('body, key', [
    ({'vlan_id': '5000'}, 'srv.vlan_invalid'),
    ({'vlan_id': '10', 'interface': '-all'}, 'srv.iface_invalid'),
])
def test_rejects_an_invalid_vlan_deletion(app, commands, body, key):
    response = post(app, '/api/network/vlan/delete', body)

    assert (response.status_code, response.get_json()['message_key']) == (400, key)
    assert commands == []


@pytest.mark.parametrize('ip, expected', [('10.0.0.1', '10.0.0.1/24'),
                                          ('10.0.0.1/16', '10.0.0.1/16')])
def test_creates_a_valid_vlan(app, commands, ip, expected):
    response = post(app, '/api/network/vlan', {'vlan_id': '100', 'ip': ip})

    assert response.get_json()['success'] is True
    assert commands[-1] == ['ip', 'addr', 'add', expected, 'dev', 'eth0.100']
