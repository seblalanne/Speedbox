"""A file on the card's boot partition changes eth0 when the box can no longer be reached."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

import boot_network

ROOT = Path(__file__).parent.parent
INTERFACES = 'source interfaces.d/*\n\nallow-hotplug wlan0\niface wlan0 inet static\naddress 192.168.10.1\n'
BROKEN = 'allow-hotplug eth0\niface eth0 inet static\naddress 203.0.113.9\nnetmask 255.255.255.254\n'
STATIC = 'mode=static\nip=192.168.1.50\nmask=24\ngateway=192.168.1.1\ndns=192.168.1.1, 9.9.9.9\n'


@pytest.fixture
def card(tmp_path):
    boot = tmp_path / 'firmware'
    boot.mkdir()
    (tmp_path / 'interfaces.d').mkdir()
    (tmp_path / 'interfaces').write_text(INTERFACES)
    (tmp_path / 'interfaces.d' / 'eth0.conf').write_text(BROKEN)
    (tmp_path / 'resolv.conf').write_text('nameserver 203.0.113.1\n')

    class Card:
        folder = boot
        request = boot / 'speedbox-network.txt'
        applied = boot / 'speedbox-network.applied.txt'
        rejected = boot / 'speedbox-network.rejected.txt'
        example = boot / 'speedbox-network.example.txt'

        def run(self, text=None, data=None):
            if text is not None:
                data = text.encode()
            if data is not None:
                self.request.write_bytes(data)
            boot_network.run(str(boot), str(tmp_path / 'interfaces'), str(tmp_path / 'resolv.conf'))

        def eth0(self):
            return (tmp_path / 'interfaces.d' / 'eth0.conf').read_text()

        def resolv(self):
            return (tmp_path / 'resolv.conf').read_text()

    return Card()


def test_a_broken_static_address_goes_back_to_dhcp(card):
    card.run('mode=dhcp\n')

    assert card.eth0() == 'allow-hotplug eth0\niface eth0 inet dhcp\n'
    assert not card.request.exists() and card.applied.read_text() == 'mode=dhcp\n'


def test_a_static_address_is_written_with_its_dns(card):
    card.run(STATIC)

    assert card.eth0() == ('allow-hotplug eth0\niface eth0 inet static\naddress 192.168.1.50\n'
                           'netmask 255.255.255.0\ngateway 192.168.1.1\n'
                           'dns-nameservers 192.168.1.1 9.9.9.9\n')
    assert card.resolv() == 'nameserver 192.168.1.1\nnameserver 9.9.9.9\n'


def test_a_file_from_a_windows_editor_is_understood(card):
    card.run(data='\ufeff# mon reseau\r\n MODE = Static \r\nIP=192.168.1.50\r\n'
                  'mask=255.255.255.0\r\ngateway=\r\n'.encode())

    assert 'address 192.168.1.50\nnetmask 255.255.255.0\n' in card.eth0()
    assert 'gateway' not in card.eth0()


@pytest.mark.parametrize('text', [
    'mode=static\nip=192.168.1.999\nmask=24\n',
    'mode=static\nip=192.168.1.50\nmask=24\ngateway=10.0.0.1\n',
    'mode=static\nip=192.168.1.50\nmask=255.0.255.0\n',
    'mode=static\nip=192.168.1.50\nmask=24\ndns=8.8.8.8 post-up id\n',
    'mode=static\nmask=24\n',
    'ip=192.168.1.50\n',
    'mode=bridge\n',
    'mode=dhcp\nadresse=192.168.1.50\n',
    'mode=dhcp\nmode=static\n',
    'dhcp\n',
])
def test_a_refused_file_changes_nothing_and_says_why(card, text):
    card.run(text)

    assert card.eth0() == BROKEN
    assert card.resolv() == 'nameserver 203.0.113.1\n'
    assert not card.request.exists()
    assert card.rejected.read_text().startswith(text)
    assert '# REFUSE / REJECTED: ' in card.rejected.read_text()


@pytest.mark.parametrize('data', [b'\xff\xfe\x00m', b'#' * 10_000])
def test_a_file_that_is_no_text_or_too_long_is_refused(card, data):
    card.run(data=data)

    assert card.eth0() == BROKEN and card.rejected.exists()


def test_without_a_file_nothing_changes_and_an_example_is_offered(card):
    card.run()

    assert card.eth0() == BROKEN
    assert 'speedbox-network.txt' in card.example.read_text()
    assert not card.applied.exists() and not card.rejected.exists()


def test_the_example_renamed_as_it_is_changes_nothing(card):
    card.run()

    card.run(data=card.example.read_bytes())

    assert card.eth0() == BROKEN and card.request.exists() and not card.rejected.exists()


def test_a_computer_without_that_boot_partition_is_left_alone(tmp_path):
    boot_network.run(str(tmp_path / 'absent'), str(tmp_path / 'interfaces'),
                     str(tmp_path / 'resolv.conf'))

    assert list(tmp_path.iterdir()) == []


def test_it_runs_before_the_network_starts():
    unit = (ROOT / 'speedbox-netfile.service').read_text()

    assert re.search(r'^Before=network-pre\.target', unit, re.MULTILINE)
    assert 'Wants=network-pre.target' in unit
    assert 'RequiresMountsFor=/boot/firmware /opt/speedbox' in unit
    assert 'ExecStart=/opt/speedbox/venv/bin/python boot_network.py' in unit


@pytest.mark.parametrize('script', ['install.sh', 'image/Automation_Custom_Script.sh',
                                    'image/apply-config.sh'])
def test_every_installation_enables_it(script):
    content = (ROOT / script).read_text()

    assert re.search(r'^cp .*speedbox-netfile\.service.* /etc/systemd/system/', content, re.MULTILINE)
    assert re.search(r'^systemctl enable speedbox-netfile', content, re.MULTILINE)


def test_an_interface_networkmanager_runs_is_not_taken_from_it(card, monkeypatch, tmp_path):
    """NetworkManager is not running yet at this point of the boot: being installed is enough."""
    monkeypatch.setattr(boot_network.shutil, 'which', lambda name: '/usr/sbin/NetworkManager')
    (tmp_path / 'interfaces.d' / 'eth0.conf').write_text('')

    card.run('mode=dhcp\n')

    assert card.eth0() == '' and 'eth0' not in (tmp_path / 'interfaces').read_text()
    assert 'NetworkManager' in card.rejected.read_text()


def test_a_stanza_already_written_is_changed_beside_networkmanager(card, monkeypatch):
    monkeypatch.setattr(boot_network.shutil, 'which', lambda name: '/usr/sbin/NetworkManager')

    card.run('mode=dhcp\n')

    assert 'iface eth0 inet dhcp' in card.eth0() and card.applied.exists()


def test_a_boot_partition_that_refuses_the_example_is_still_read(card):
    write = boot_network._write

    def refuse(path, content):
        raise OSError(30, 'Read-only file system')

    boot_network._write = refuse
    try:
        card.run('mode=dhcp\n')
    finally:
        boot_network._write = write

    assert 'iface eth0 inet dhcp' in card.eth0() and card.applied.exists()


def test_a_dns_file_that_cannot_be_written_does_not_replay_the_request(card, tmp_path):
    (tmp_path / 'resolv.conf').unlink()
    (tmp_path / 'resolv.conf').symlink_to(tmp_path / 'run' / 'absent')

    card.run(STATIC)

    assert 'address 192.168.1.50' in card.eth0()
    assert card.applied.exists() and not card.request.exists()


def test_the_boot_script_starts_without_the_web_server():
    """It runs before the network is up: Flask and gevent would only slow it down."""
    done = subprocess.run(
        [sys.executable, '-c', ('import sys, boot_network; '
                                'print([m for m in ("flask", "gevent") if m in sys.modules])')],
        cwd=ROOT, capture_output=True, text=True, check=True)

    assert done.stdout.strip() == '[]'
