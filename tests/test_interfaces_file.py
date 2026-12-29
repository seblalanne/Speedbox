"""The wired address survives a reboot, or the user is told that it was not saved."""
import errno
import os
import stat
import subprocess
import time
from pathlib import Path

import pytest

import core.settings
import netconfig.wired
import web.ftp
from core import jobs
from netconfig import interfaces_file

STATIC = {'mode': 'static', 'ip': '192.168.1.50', 'mask': '24',
          'gateway': '192.168.1.1', 'dns': '8.8.8.8'}
BLOCK = ('iface eth0 inet static\naddress 192.168.1.50\nnetmask 255.255.255.0\n'
         'gateway 192.168.1.1\ndns-nameservers 8.8.8.8\n')
LOOPBACK = 'auto lo\niface lo inet loopback\n'
WIFI = '# WiFi\nallow-hotplug wlan0\niface wlan0 inet static\naddress 192.168.10.1\n'


LEASE = '2: eth0    inet 10.0.0.9/24 scope global eth0\n'


@pytest.fixture
def interfaces(app):
    return Path(core.settings.INTERFACES_FILE)


@pytest.fixture
def commands(app, monkeypatch):
    run = []

    def fake_run(cmd, **kwargs):
        run.append(list(cmd))
        leased = LEASE if cmd[:3] == ['ip', '-o', 'addr'] else ''
        return subprocess.CompletedProcess(cmd, 0, leased, '')

    monkeypatch.setattr(subprocess, 'run', fake_run)
    return run


def apply(app, body=STATIC):
    return app.app.test_client().post('/api/network/apply', json=body)


def config(app):
    return app.app.test_client().get('/api/network/config').get_json()


@pytest.mark.parametrize('before, after', [
    pytest.param(f'auto eth0\niface eth0 inet dhcp\n\n{WIFI}',
                 f'auto eth0\n{BLOCK}\n{WIFI}', id='auto'),
    pytest.param(f'auto lo eth0\niface eth0 inet dhcp\n{WIFI}',
                 f'auto lo eth0\n{BLOCK}{WIFI}', id='shared-auto-line'),
    pytest.param(f'{LOOPBACK}\niface eth0 inet dhcp\n',
                 f'{LOOPBACK}\nallow-hotplug eth0\n{BLOCK}', id='no-boot-line'),
    pytest.param('#allow-hotplug eth0\niface eth0 inet dhcp\n',
                 f'#allow-hotplug eth0\nallow-hotplug eth0\n{BLOCK}', id='commented-boot-line'),
    pytest.param(f'iface eth0 inet dhcp\n\n{WIFI}\nallow-hotplug eth0\n',
                 f'{BLOCK}\n{WIFI}\nallow-hotplug eth0\n', id='boot-line-after'),
    pytest.param(f'{LOOPBACK}{WIFI}',
                 f'{LOOPBACK}{WIFI}\nallow-hotplug eth0\n{BLOCK}', id='no-eth0'),
    pytest.param(f'{LOOPBACK}{WIFI}'.rstrip('\n'),
                 f'{LOOPBACK}{WIFI}\nallow-hotplug eth0\n{BLOCK}', id='no-final-newline'),
    pytest.param('', f'allow-hotplug eth0\n{BLOCK}', id='empty-file'),
    pytest.param('auto eth0\niface eth0 inet dhcp', f'auto eth0\n{BLOCK}', id='header-last'),
    pytest.param('auto eth0\niface eth0 inet6 auto\n',
                 f'auto eth0\niface eth0 inet6 auto\n\n{BLOCK}', id='ipv6-only'),
])
def test_the_static_address_is_saved(app, interfaces, commands, before, after):
    interfaces.write_text(before)

    assert apply(app).get_json()['success'] is True

    assert interfaces.read_text() == after
    assert Path(f'{interfaces}.bak').read_text() == before


def test_indented_options_are_replaced_and_the_others_kept(app, interfaces, commands):
    interfaces.write_text(
        'auto eth0\n  iface eth0 inet static\n    address 10.0.0.2\n    mtu 9000\n'
        '    netmask 255.0.0.0\n    broadcast 10.255.255.255\n    network 10.0.0.0\n'
        '    #gateway 10.9.9.9\n\n    up ip route add 172.16.0.0/12 via 10.0.0.1\n'
        'iface eth0.10 inet static\n    address 10.10.0.2\n')

    assert apply(app).get_json()['success'] is True

    assert interfaces.read_text() == (
        'auto eth0\niface eth0 inet static\n    address 192.168.1.50\n'
        '    netmask 255.255.255.0\n    gateway 192.168.1.1\n    dns-nameservers 8.8.8.8\n'
        '    mtu 9000\n    #gateway 10.9.9.9\n\n'
        '    up ip route add 172.16.0.0/12 via 10.0.0.1\n'
        'iface eth0.10 inet static\n    address 10.10.0.2\n')


def test_saving_twice_changes_nothing(app, interfaces, commands):
    interfaces.write_text(LOOPBACK)
    apply(app)
    first = interfaces.read_text()

    apply(app)

    assert interfaces.read_text() == first


def test_dhcp_removes_the_static_address(app, interfaces, commands):
    interfaces.write_text(f'auto eth0\n{BLOCK}{WIFI}')

    assert apply(app, {'mode': 'dhcp'}).get_json()['success'] is True

    assert interfaces.read_text() == f'auto eth0\niface eth0 inet dhcp\n{WIFI}'


@pytest.mark.parametrize('directive, name', [
    ('source interfaces.d/*', 'eth0.cfg'),
    ('source-directory interfaces.d', 'eth0'),
    ('source-dir interfaces.d', 'eth0'),
])
def test_an_include_without_eth0_does_not_prevent_saving(
        app, interfaces, commands, directive, name):
    (interfaces.parent / 'interfaces.d').mkdir()
    (interfaces.parent / 'interfaces.d' / name).write_text('iface wlan1 inet dhcp\n')
    interfaces.write_text(f'{directive}\nallow-hotplug eth0\niface eth0 inet dhcp\n')

    assert apply(app).get_json()['success'] is True

    assert interfaces.read_text() == f'{directive}\nallow-hotplug eth0\n{BLOCK}'


def test_a_boot_line_in_an_included_file_is_enough(app, interfaces, commands):
    (interfaces.parent / 'boot').write_text('auto eth0\n')
    interfaces.write_text('source boot\niface eth0 inet dhcp\n')

    apply(app)

    assert interfaces.read_text() == f'source boot\n{BLOCK}'


def refused(app, interfaces, commands, content, body=STATIC):
    interfaces.write_text(content)

    response = apply(app, body)

    assert (response.status_code, response.get_json()['message_key']) == (400, 'srv.net_not_saved')
    assert interfaces.read_text() == content
    assert not Path(f'{interfaces}.bak').exists()
    assert commands == []


@pytest.mark.parametrize('content', [
    pytest.param('iface eth0 inet dhcp\niface eth0 inet static\n', id='two-blocks'),
    pytest.param('iface eth0 inet manual\n', id='manual'),
    pytest.param('iface eth0 inet static inherits base\n', id='inherits'),
    pytest.param('iface eth0\n', id='no-family'),
    pytest.param('mapping eth*\nscript /bin/true\niface eth0 inet dhcp\n', id='mapping'),
    pytest.param('iface eth0 inet static\nup echo a \\\n b\n', id='continued-line'),
    pytest.param('source $DIR/*\niface eth0 inet dhcp\n', id='shell-expansion'),
    pytest.param('auto br0\niface br0 inet dhcp\nbridge_ports eth0 eth1\n', id='bridged'),
    pytest.param('auto bond0\niface bond0 inet dhcp\nbond-slaves eth0\n', id='bonded'),
    pytest.param('auto br0\niface br0 inet dhcp\n  bridge_ports all\n', id='bridge-all'),
    pytest.param('auto br0\niface br0 inet dhcp\n  bridge_ports regex eth.*\n', id='bridge-regex'),
    pytest.param('iface eth0 inet static\nup echo a \\  \n b\n', id='continued-spaces'),
    pytest.param('# see \\\niface eth0 inet dhcp\n', id='continued-comment'),
])
@pytest.mark.parametrize('body', [STATIC, {'mode': 'dhcp'}])
def test_an_unsafe_file_is_left_alone(app, interfaces, commands, content, body):
    refused(app, interfaces, commands, content, body)


DIETPI_MAIN = '# Drop-in configs\nsource interfaces.d/*\n'
DIETPI_ETH0 = '# Generated with: dietpi-network\nallow-hotplug eth0\niface eth0 inet dhcp\n'


def dietpi(interfaces, eth0=DIETPI_ETH0):
    included = interfaces.parent / 'interfaces.d'
    included.mkdir()
    (included / 'eth0.conf').write_text(eth0)
    interfaces.write_text(DIETPI_MAIN)
    return included / 'eth0.conf'


def test_eth0_of_an_included_file_is_saved_there(app, interfaces, commands):
    target = dietpi(interfaces)

    assert apply(app).get_json()['success'] is True

    assert interfaces.read_text() == DIETPI_MAIN
    assert target.read_text() == f'# Generated with: dietpi-network\nallow-hotplug eth0\n{BLOCK}'
    assert config(app)['mode'] == 'static'


def test_the_copies_of_an_included_file_are_kept_out_of_the_include(app, interfaces, commands):
    target = dietpi(interfaces)

    apply(app)
    apply(app, {'mode': 'dhcp'})

    assert [entry.name for entry in target.parent.iterdir()] == ['eth0.conf']
    assert Path(f'{interfaces}.eth0.conf.speedbox-orig').read_text() == DIETPI_ETH0
    assert BLOCK in Path(f'{interfaces}.eth0.conf.bak').read_text()


def test_a_failed_application_restores_the_included_file(app, interfaces, breaking):
    target = dietpi(interfaces)
    breaking.on = ['ip', 'addr', 'add']

    assert apply(app).status_code == 500

    assert target.read_text() == DIETPI_ETH0
    assert interfaces.read_text() == DIETPI_MAIN


@pytest.mark.parametrize('main, second', [
    pytest.param('iface eth0 inet dhcp\n', '', id='main-and-include'),
    pytest.param('', 'iface eth0 inet static\n', id='two-includes'),
])
def test_eth0_defined_twice_is_not_saved(app, interfaces, commands, main, second):
    target = dietpi(interfaces)
    (target.parent / 'other').write_text(second)

    refused(app, interfaces, commands, f'{DIETPI_MAIN}{main}')

    assert target.read_text() == DIETPI_ETH0


def test_an_included_file_that_cannot_be_read_is_not_trusted(app, interfaces, commands):
    (interfaces.parent / 'interfaces.d' / 'folder').mkdir(parents=True)

    refused(app, interfaces, commands, 'source interfaces.d/*\niface eth0 inet dhcp\n')


def test_a_missing_file_is_reported(app, interfaces, commands):
    response = apply(app)

    assert response.get_json()['message_key'] == 'srv.net_not_saved'
    assert not interfaces.exists() and commands == []


def test_bytes_that_are_not_utf8_are_kept(app, interfaces, commands):
    interfaces.write_bytes(b'# r\xe9seau\nauto eth0\niface eth0 inet dhcp\n')

    assert apply(app).get_json()['success'] is True

    assert interfaces.read_bytes().startswith(b'# r\xe9seau\nauto eth0\n')


def test_comments_are_not_read_as_settings(app, interfaces):
    interfaces.write_text('#iface eth0 inet static\niface eth0 inet dhcp\n'
                          '#dns-nameservers 9.9.9.9\n\nauto wlan0\n'
                          'iface wlan0 inet static\naddress 10.0.0.1\n')

    assert config(app) == {'mode': 'dhcp', 'ip': '', 'mask': '24', 'gateway': '', 'dns': ''}


def test_the_settings_of_an_included_file_are_shown(app, interfaces):
    (interfaces.parent / 'eth0').write_text(BLOCK)
    interfaces.write_text('source eth0\n')

    assert config(app) == {'mode': 'static', 'ip': '192.168.1.50', 'mask': '24',
                           'gateway': '192.168.1.1', 'dns': '8.8.8.8'}


def test_a_refusal_message_is_translated_in_both_languages():
    script = (Path(__file__).parent.parent / 'static' / 'js' / 'i18n.js').read_text()

    for key in ('net_not_saved', 'gw_outside_subnet', 'apply_failed', 'apply_failed_not_restored',
                'apply_failed_not_reloaded'):
        assert script.count(f"'srv.{key}':") == 2, key


ORIGINAL = f'auto eth0\niface eth0 inet dhcp\n{WIFI}'


@pytest.mark.parametrize('failing', ['fsync', 'replace'])
def test_a_full_disk_leaves_the_file_whole(app, interfaces, commands, monkeypatch, failing):
    interfaces.write_text(ORIGINAL)

    def full(*args):
        raise OSError(errno.ENOSPC, 'No space left on device')

    monkeypatch.setattr(os, failing, full)

    assert apply(app).get_json()['success'] is False

    assert interfaces.read_text() == ORIGINAL
    # The DHCP client was stopped before writing: the lease is asked for again.
    assert ['ifup', 'eth0'] in commands
    assert [p.name for p in interfaces.parent.iterdir() if p.name.endswith('.tmp')] == []


def test_the_mode_the_owner_and_a_link_are_kept(app, interfaces, commands):
    real = interfaces.parent / 'real'
    real.write_text(ORIGINAL)
    real.chmod(0o644)
    interfaces.symlink_to(real)
    owner = (real.stat().st_uid, real.stat().st_gid)

    apply(app)

    assert interfaces.is_symlink() and BLOCK in real.read_text()
    assert stat.S_IMODE(real.stat().st_mode) == 0o644
    assert (real.stat().st_uid, real.stat().st_gid) == owner


def test_the_very_first_file_is_kept_besides_the_last_one(app, interfaces, commands):
    interfaces.write_text(ORIGINAL)
    apply(app)
    first = interfaces.read_text()

    apply(app, {'mode': 'dhcp'})

    assert Path(f'{interfaces}.speedbox-orig').read_text() == ORIGINAL
    assert Path(f'{interfaces}.bak').read_text() == first


@pytest.mark.parametrize('obstacle', ['no-ifup', 'network-manager'])
@pytest.mark.parametrize('body', [STATIC, {'mode': 'dhcp'}])
def test_no_block_is_added_where_ifupdown_does_not_manage_eth0(
        app, interfaces, commands, monkeypatch, tmp_path, obstacle, body):
    if obstacle == 'no-ifup':
        monkeypatch.setattr(interfaces_file, 'IFUP', str(tmp_path / 'absent'))
    else:
        process = tmp_path / 'proc' / '42'
        process.mkdir(parents=True)
        (process / 'comm').write_text('NetworkManager\n')
        monkeypatch.setattr(interfaces_file, 'PROC_DIR', str(tmp_path / 'proc'))

    refused(app, interfaces, commands, LOOPBACK, body)


def test_an_existing_block_is_changed_even_beside_network_manager(
        app, interfaces, commands, monkeypatch, tmp_path):
    monkeypatch.setattr(interfaces_file, 'IFUP', str(tmp_path / 'absent'))
    interfaces.write_text(ORIGINAL)

    assert apply(app).get_json()['success'] is True


@pytest.mark.parametrize('gateway', ['192.168.2.1', '10.0.0.1'])
def test_a_gateway_outside_the_subnet_is_refused_first(app, interfaces, commands, gateway):
    interfaces.write_text(ORIGINAL)

    response = apply(app, {**STATIC, 'gateway': gateway})

    assert response.get_json()['message_key'] == 'srv.gw_outside_subnet'
    assert interfaces.read_text() == ORIGINAL and commands == []


@pytest.fixture
def breaking(app, monkeypatch):
    """Commands run, those starting like `breaking.on` failing once."""
    class Run(list):
        on = None

    run = Run()

    def fake_run(cmd, **kwargs):
        run.append(list(cmd))
        if run.on and cmd[:len(run.on)] == run.on:
            run.on = None
            if kwargs.get('check'):
                raise subprocess.CalledProcessError(2, cmd, '', 'RTNETLINK answers: refused\n')
        return subprocess.CompletedProcess(cmd, 0, '', '')

    monkeypatch.setattr(subprocess, 'run', fake_run)
    return run


@pytest.mark.parametrize('failing, body', [
    (['ip', 'addr', 'add'], STATIC),
    (['ip', 'route', 'add'], STATIC),
    (['ifup'], {'mode': 'dhcp'}),
])
def test_a_failed_application_restores_the_file(app, interfaces, breaking, failing, body):
    before = f'auto eth0\niface eth0 inet static\naddress 10.0.0.2/24\n{WIFI}'
    interfaces.write_text(before)
    breaking.on = failing

    response = apply(app, body)

    answer = response.get_json()
    assert (response.status_code, answer['message_key']) == (500, 'srv.apply_failed')
    assert answer['detail'] == 'RTNETLINK answers: refused'
    assert interfaces.read_text() == before
    assert [c for c in breaking if c[0] != 'ip'][-2:] == [['ifdown', '--force', 'eth0'], ['ifup', 'eth0']]


def test_ifup_is_given_the_time_a_slow_dhcp_server_needs(app, interfaces, monkeypatch):
    interfaces.write_text(ORIGINAL)
    timeouts = {}

    def run(cmd, **kwargs):
        timeouts[cmd[0]] = kwargs.get('timeout')
        return subprocess.CompletedProcess(cmd, 0, '', '')

    monkeypatch.setattr(subprocess, 'run', run)

    apply(app, {'mode': 'dhcp'})

    assert timeouts['ifup'] >= 90


@pytest.mark.parametrize('stderr, detail', [
    (b'no lease \xe9\n', 'no lease \ufffd'),
    (None, "Command '['ifup', 'eth0']' timed out after 90 seconds"),
])
def test_a_timeout_is_told_in_plain_text(app, interfaces, monkeypatch, stderr, detail):
    interfaces.write_text(ORIGINAL)
    late = [True]

    def run(cmd, **kwargs):
        if cmd[0] == 'ifup' and late:
            late.clear()
            raise subprocess.TimeoutExpired(cmd, 90, stderr=stderr)
        return subprocess.CompletedProcess(cmd, 0, '', '')

    monkeypatch.setattr(subprocess, 'run', run)

    assert apply(app, {'mode': 'dhcp'}).get_json()['detail'] == detail


def test_a_reload_that_fails_is_not_announced_as_a_restoration(app, interfaces, wire):
    interfaces.write_text(ORIGINAL)
    wire.refused.append(['ifup'])

    assert apply(app).get_json()['message_key'] == 'srv.apply_failed_not_reloaded'
    assert interfaces.read_text() == ORIGINAL
    assert wire.addresses == ['10.0.0.2/24']


def test_an_interface_left_bare_by_ifup_gets_its_address_back(app, interfaces, wire):
    interfaces.write_text(ORIGINAL)

    assert apply(app).get_json()['message_key'] == 'srv.apply_failed'
    assert wire.addresses == ['10.0.0.2/24']


def test_a_command_too_long_is_killed_with_its_children(tmp_path):
    child = tmp_path / 'child'
    script = f'sleep 30 & echo $! > {child}; echo waiting >&2; wait'

    with pytest.raises(subprocess.TimeoutExpired) as late:
        jobs.run_in_group(['sh', '-c', script], timeout=1)

    assert late.value.stderr == 'waiting\n'
    status = Path(f'/proc/{child.read_text().strip()}/status')
    for _ in range(100):
        if not status.exists() or 'State:\tZ' in status.read_text():
            return
        time.sleep(0.05)
    pytest.fail('the child survived')


def test_a_command_in_a_group_reports_like_run():
    assert jobs.run_in_group(['sh', '-c', 'exit 3'], timeout=5).returncode == 3

    with pytest.raises(subprocess.CalledProcessError) as failed:
        jobs.run_in_group(['sh', '-c', 'echo no >&2; exit 1'], timeout=5, check=True)

    assert failed.value.stderr == 'no\n'


def test_a_file_that_cannot_be_restored_is_said(app, interfaces, breaking, monkeypatch):
    interfaces.write_text(ORIGINAL)
    breaking.on = ['ip', 'addr', 'add']

    def full(*args):
        raise OSError(errno.ENOSPC, 'No space left on device')

    monkeypatch.setattr(interfaces_file, 'restore', full)

    assert apply(app).get_json()['message_key'] == 'srv.apply_failed_not_restored'


@pytest.mark.parametrize('lines, mask', [
    ('address 10.1.0.2/16\n', '16'),
    ('address 10.1.0.2\nnetmask 16\n', '16'),
    ('address 10.1.0.2/16\nnetmask 255.255.0.0\n', '16'),
])
def test_a_prefix_is_read_as_written(app, interfaces, lines, mask):
    interfaces.write_text(f'iface eth0 inet static\n{lines}')

    assert (config(app)['ip'], config(app)['mask']) == ('10.1.0.2', mask)


class Wire:
    """Just enough of eth0 for `ip`, `ifdown` and `ifup`: its addresses and the routes."""

    def __init__(self):
        self.addresses = ['10.0.0.2/24']
        self.routes = ['default via 10.0.0.1 dev eth0 ', 'default via 172.16.0.1 dev wlan0 metric 600 ']
        self.refused = [['ip', 'route', 'add', 'default', 'via', STATIC['gateway']]]

    def run(self, cmd, **kwargs):
        output = ''
        if any(cmd[:len(part)] == part for part in self.refused):
            if kwargs.get('check'):
                raise subprocess.CalledProcessError(2, cmd, '', 'refused\n')
            return subprocess.CompletedProcess(cmd, 2, '', 'refused\n')
        if cmd[:3] == ['ip', '-o', 'addr']:
            output = ''.join(f'2: eth0    inet {a} scope global eth0\n' for a in self.addresses)
        elif cmd[:3] == ['ip', 'route', 'show']:
            output = ''.join(f'{route}\n' for route in self.routes)
        elif cmd[:3] == ['ip', 'addr', 'flush']:
            self.addresses, self.routes = [], [r for r in self.routes if 'eth0' not in r]
        elif cmd[:3] == ['ip', 'addr', 'add']:
            self.addresses.append(cmd[3])
        elif cmd[:3] == ['ip', 'route', 'del']:
            del self.routes[:1]
        elif cmd[:3] in (['ip', 'route', 'add'], ['ip', 'route', 'replace']):
            self.routes.append(' '.join(cmd[3:]) + ' ')
        return subprocess.CompletedProcess(cmd, 0, output, '')


@pytest.fixture
def wire(app, monkeypatch):
    wire = Wire()
    monkeypatch.setattr(subprocess, 'run', wire.run)
    return wire


def test_an_interface_the_file_did_not_describe_keeps_its_address(app, interfaces, wire):
    interfaces.write_text(LOOPBACK)

    answer = apply(app).get_json()

    assert answer['message_key'] == 'srv.apply_failed'
    assert interfaces.read_text() == LOOPBACK
    assert wire.addresses == ['10.0.0.2/24']
    assert sorted(wire.routes) == ['default via 10.0.0.1 dev eth0 ',
                                   'default via 172.16.0.1 dev wlan0 metric 600 ']


@pytest.mark.parametrize('refused', [['ip', 'addr', 'add'], ['ip', '-o', 'addr']])
def test_a_restoration_that_is_not_certain_is_not_announced(app, interfaces, wire, refused):
    interfaces.write_text(LOOPBACK)
    wire.refused.append(refused)

    assert apply(app).get_json()['message_key'] == 'srv.apply_failed_not_reloaded'


def test_the_link_is_raised_even_when_the_network_could_not_be_read(app, interfaces, wire,
                                                                   monkeypatch):
    interfaces.write_text(LOOPBACK)
    wire.refused.append(['ip', '-o', 'addr'])
    ran = []
    monkeypatch.setattr(subprocess, 'run',
                        lambda cmd, **kwargs: ran.append(cmd) or wire.run(cmd, **kwargs))

    key = apply(app).get_json()['message_key']

    assert ['ip', 'link', 'set', 'dev', 'eth0', 'up'] in ran
    assert key == 'srv.apply_failed_not_reloaded'


@pytest.mark.parametrize('link_up', [True, False])
def test_the_link_is_raised_before_anything_is_put_back(app, interfaces, wire, link_up):
    interfaces.write_text(LOOPBACK)
    ran = []
    if not link_up:
        wire.refused.append(['ip', 'link', 'set'])
    run = wire.run

    def recording(cmd, **kwargs):
        ran.append(cmd)
        return run(cmd, **kwargs)

    subprocess.run = recording  # undone by the `wire` patch

    key = apply(app).get_json()['message_key']

    raised = ran.index(['ip', 'link', 'set', 'dev', 'eth0', 'up'])
    assert raised < ran.index(['ip', 'addr', 'add', '10.0.0.2/24', 'dev', 'eth0'])
    assert key == ('srv.apply_failed' if link_up else 'srv.apply_failed_not_reloaded')
    assert wire.addresses == ['10.0.0.2/24']


@pytest.mark.parametrize('left', [[], ['fd00::5/64'], ['169.254.7.7/16']],
                         ids=['nothing', 'ipv6-only', 'self-assigned'])
@pytest.mark.parametrize('before', [
    pytest.param(f'allow-hotplug eth0\n{BLOCK}', id='from-static'),
    pytest.param('allow-hotplug eth0\niface eth0 inet dhcp\n', id='from-dhcp'),
])
def test_dhcp_without_a_lease_puts_the_previous_address_back(app, interfaces, wire,
                                                             monkeypatch, before, left):
    """ifup succeeds although no server answered, as dhclient does on DietPi."""
    interfaces.write_text(before)

    def no_server(cmd, **kwargs):
        done = wire.run(cmd, **kwargs)
        if cmd[0] == 'ifup' and 'dhcp' in interfaces.read_text():
            wire.addresses, wire.routes = list(left), []
        return done

    monkeypatch.setattr(subprocess, 'run', no_server)

    response = apply(app, {'mode': 'dhcp'})

    assert response.status_code == 500
    assert response.get_json()['message_key'] == 'srv.apply_failed'
    assert interfaces.read_text() == before
    assert '10.0.0.2/24' in wire.addresses
    assert 'default via 10.0.0.1 dev eth0 ' in wire.routes


def test_a_lease_that_cannot_be_checked_is_not_announced(app, interfaces, wire):
    interfaces.write_text(f'allow-hotplug eth0\n{BLOCK}')
    wire.refused.append(['ip', '-o', 'addr'])

    assert apply(app, {'mode': 'dhcp'}).status_code == 500


def test_a_second_application_is_refused_while_one_runs(app, interfaces, monkeypatch):
    interfaces.write_text(ORIGINAL)
    second = []

    def run(cmd, **kwargs):
        if cmd[0] == 'ifup' and not second:
            second.append(apply(app).get_json())
        leased = LEASE if cmd[:3] == ['ip', '-o', 'addr'] else ''
        return subprocess.CompletedProcess(cmd, 0, leased, '')

    monkeypatch.setattr(subprocess, 'run', run)

    assert apply(app, {'mode': 'dhcp'}).get_json()['success'] is True

    assert second == [{'success': False, 'message_key': 'srv.apply_running'}]
    assert apply(app).get_json()['success'] is True


def test_a_crashed_application_frees_the_next_one(app, interfaces, commands, monkeypatch):
    interfaces.write_text(ORIGINAL)
    with monkeypatch.context() as patch:
        patch.setattr(netconfig.wired, 'apply_static', lambda *args: 1 / 0)
        assert apply(app).status_code == 500

    assert apply(app).get_json()['success'] is True


def test_the_refusal_of_a_second_application_is_translated():
    script = (Path(__file__).parent.parent / 'static' / 'js' / 'i18n.js').read_text()

    assert script.count("'srv.apply_running':") == 2


def test_only_the_last_line_of_a_long_failure_is_told(app, interfaces, breaking, monkeypatch):
    interfaces.write_text(ORIGINAL)
    log = 'Internet Systems Consortium\n' * 40 + 'x' * 400 + '\n\n'
    late = [True]

    def run(cmd, **kwargs):
        if cmd[0] == 'ifup' and late:
            late.clear()
            raise subprocess.CalledProcessError(1, cmd, '', log)
        return subprocess.CompletedProcess(cmd, 0, '', '')

    monkeypatch.setattr(subprocess, 'run', run)

    assert apply(app, {'mode': 'dhcp'}).get_json()['detail'] == 'x' * 200


DHCP_ETH0 = 'allow-hotplug eth0\niface eth0 inet dhcp\n'


def recorded(wire, interfaces, monkeypatch):
    """Commands run, each with what the file said at that moment."""
    ran = []

    def run(cmd, **kwargs):
        ran.append((cmd, interfaces.read_text()))
        return wire.run(cmd, **kwargs)

    monkeypatch.setattr(subprocess, 'run', run)
    return ran


def test_the_dhcp_client_is_stopped_before_the_file_becomes_static(app, interfaces, wire,
                                                                   monkeypatch):
    interfaces.write_text(DHCP_ETH0)
    wire.refused = []
    ran = recorded(wire, interfaces, monkeypatch)

    assert apply(app).get_json()['success'] is True

    commands = [cmd for cmd, _ in ran]
    assert {cmd[0]: text for cmd, text in ran}['ifdown'] == DHCP_ETH0
    assert (commands.index(['ip', 'link', 'set', 'dev', 'eth0', 'up'])
            < commands.index(['ip', 'addr', 'add', '192.168.1.50/24', 'dev', 'eth0']))


def test_a_static_address_replaced_by_another_needs_no_ifdown(app, interfaces, commands):
    interfaces.write_text(ORIGINAL.replace('dhcp', 'static\naddress 10.0.0.2/24', 1))

    assert apply(app).get_json()['success'] is True

    assert not [cmd for cmd in commands if cmd[0] in ('ifdown', 'ifup')]


def test_the_lease_is_taken_again_when_the_file_cannot_be_written(app, interfaces, wire,
                                                                   monkeypatch):
    interfaces.write_text(DHCP_ETH0)
    ran = recorded(wire, interfaces, monkeypatch)

    def full_disk(*args):
        raise OSError(28, 'No space left on device')

    monkeypatch.setattr(interfaces_file, 'save', full_disk)

    assert apply(app).status_code == 500

    assert ['ifup', 'eth0'] in [cmd for cmd, _ in ran]
    assert wire.addresses == ['10.0.0.2/24']
    assert interfaces.read_text() == DHCP_ETH0


def test_a_password_that_cannot_be_forgotten_leaves_the_interface_alone(app, interfaces,
                                                                        commands, monkeypatch):
    interfaces.write_text(DHCP_ETH0)

    def read_only():
        raise OSError(30, 'Read-only file system')

    monkeypatch.setattr(web.ftp, 'forget_ftp_password', read_only)

    assert apply(app).status_code == 500

    assert commands == []
    assert interfaces.read_text() == DHCP_ETH0


@pytest.mark.parametrize('refused, key', [
    ([], 'srv.apply_failed'),
    ([['ifup']], 'srv.apply_failed_not_reloaded'),
], ids=['lease-back', 'lease-lost'])
def test_a_failed_write_says_whether_the_lease_came_back(app, interfaces, wire, monkeypatch,
                                                        refused, key):
    interfaces.write_text(DHCP_ETH0)
    wire.refused = list(refused)
    ran = recorded(wire, interfaces, monkeypatch)

    def full_disk(*args):
        raise OSError(28, 'No space left on device')

    monkeypatch.setattr(interfaces_file, 'save', full_disk)

    assert apply(app).get_json()['message_key'] == key
    assert [cmd[0] for cmd, _ in ran].count('ifup') == 1
