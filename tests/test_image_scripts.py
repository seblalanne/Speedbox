"""Wi-Fi clients reach the SpeedBox interface but never the wired LAN."""
import re
import subprocess
from pathlib import Path

import pytest

IMAGE = Path(__file__).parent.parent / 'image'
SCRIPTS = ['Automation_Custom_Script.sh', 'apply-config.sh']


@pytest.fixture(params=SCRIPTS)
def script(request):
    return (IMAGE / request.param).read_text()


def rules(script, path):
    return re.search(rf"cat > {re.escape(path)} << 'EOF'\n(.*?)\nEOF\n", script, re.DOTALL)[1]


def test_the_embedded_script_is_the_shipped_one():
    embedded = (IMAGE / 'apply-config.sh').read_text()
    body = re.search(r"<< 'INSTALL_SCRIPT'\n(.*?)^INSTALL_SCRIPT$", embedded, re.DOTALL | re.MULTILINE)[1]

    assert body == (IMAGE / 'Automation_Custom_Script.sh').read_text()


@pytest.mark.parametrize('path', ['/etc/iptables.ipv4.nat', '/etc/iptables.ipv6.nat'])
def test_nothing_is_forwarded_or_masqueraded(script, path):
    content = rules(script, path)

    assert ':FORWARD DROP [0:0]' in content
    assert '-A FORWARD' not in content
    assert 'MASQUERADE' not in content


def test_ip_forwarding_is_disabled(script):
    assert 'ip_forward=1' not in script
    assert "echo 'net.ipv4.ip_forward=0' > /etc/sysctl.d/99-speedbox-forward.conf" in script


def test_the_interface_stays_reachable_on_port_80(script):
    content = rules(script, '/etc/iptables.ipv4.nat')

    assert '-A PREROUTING -i wlan0+ -p tcp --dport 80 -j REDIRECT --to-port 5000' in content
    assert ':INPUT ACCEPT [0:0]' in content


def wifi_input(script, path):
    content = rules(script, path).split('*nat')[0]
    return [line.removeprefix('-A INPUT -i wlan0+ ') for line in content.splitlines()
            if line.startswith('-A INPUT')]


def test_wifi_clients_reach_nothing_but_the_interface_dhcp_and_dns(script):
    assert wifi_input(script, '/etc/iptables.ipv4.nat') == [
        '-m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT',
        '-p udp --dport 67 -j ACCEPT',
        '-p udp --dport 53 -j ACCEPT',
        '-p tcp --dport 53 -j ACCEPT',
        '-p tcp --dport 80 -j ACCEPT',
        '-p tcp --dport 5000 -j ACCEPT',
        '-p icmp -j ACCEPT',
        # Refused at once: a phone would otherwise wait on every HTTPS page.
        '-p tcp -j REJECT --reject-with tcp-reset',
        '-j REJECT',
    ]


def test_wifi_clients_reach_no_service_over_ipv6(script):
    assert wifi_input(script, '/etc/iptables.ipv6.nat') == [
        '-p ipv6-icmp -j ACCEPT',
        '-p tcp -j REJECT --reject-with tcp-reset',
        '-j REJECT',
    ]


def test_the_rules_are_loaded_before_the_network_and_the_access_point_needs_them(script):
    unit = rules(script, '/etc/systemd/system/speedbox-firewall.service')
    needed = rules(script, '/etc/systemd/system/hostapd.service.d/speedbox-firewall.conf')

    assert 'Before=network-pre.target' in unit
    assert 'ExecStart=/usr/sbin/iptables-restore /etc/iptables.ipv4.nat' in unit
    assert 'ExecStart=/usr/sbin/ip6tables-restore /etc/iptables.ipv6.nat' in unit
    assert 'Requires=speedbox-firewall.service' in needed
    assert 'After=speedbox-firewall.service' in needed
    assert re.search(r'^systemctl enable speedbox-firewall$', script, re.MULTILINE)


def test_the_ssid_is_broadcast(script):
    assert re.findall(r'^ignore_broadcast_ssid=(.*)$', script, re.MULTILINE) == ['0']


def test_the_onboard_wifi_dietpi_switched_off_comes_back(script, tmp_path):
    command = re.search(r'^\s*(sed .*disable-wifi.*) /boot/firmware/config\.txt$', script, re.MULTILINE)[1]
    config = tmp_path / 'config.txt'
    config.write_text('enable_uart=1\ndtoverlay=disable-wifi\ndtoverlay=disable-bt\n#dtoverlay=disable-wifi\n')

    subprocess.run(['bash', '-c', f'{command} "$1"', 'bash', str(config)], check=True)

    assert config.read_text() == 'enable_uart=1\ndtoverlay=disable-bt\n#dtoverlay=disable-wifi\n'


def test_time_zone_and_keyboard_are_written_without_the_system_bus(script, tmp_path):
    keyboard = tmp_path / 'keyboard'
    keyboard.write_text('XKBMODEL="pc105"\nXKBLAYOUT="gb"\n')
    command = re.search(r'^(sed .*XKBLAYOUT.*) /etc/default/keyboard', script, re.MULTILINE)[1]

    subprocess.run(['bash', '-c', f'{command} "$1"', 'bash', str(keyboard)], check=True)

    assert keyboard.read_text() == 'XKBMODEL="pc105"\nXKBLAYOUT="fr"\n'
    assert re.search(r'^ln -sf /usr/share/zoneinfo/Europe/Paris /etc/localtime$', script, re.MULTILINE)
    # Neither answers during DietPi's first boot, and their failure went unnoticed.
    assert not re.search(r'^(timedatectl|localectl) ', script, re.MULTILINE)


@pytest.mark.parametrize('name', SCRIPTS)
def test_scripts_are_valid_shell(name):
    subprocess.run(['bash', '-n', str(IMAGE / name)], check=True)
