"""Lot 5, step 4: interface, MTU, ping, versions and clock."""
import socket
import subprocess

import pytest

from core.jobs import JobRegistry
from measure import link_info
from qualification import SPEEDBOX_VERSION, preflight
from qualification.measures import Recorder

HOST = '192.0.2.10'
PING = ('100 packets transmitted, 100 received, 0% packet loss, time 19800ms\n'
        'rtt min/avg/max/mdev = 1.0/2.0/3.0/0.5 ms\n')
COUNTERS = dict.fromkeys(link_info.COUNTER_NAMES, 0)


def snapshot(**changes):
    return {'name': 'eth0', 'wireless': False, 'speed_mbps': 1000, 'duplex': 'full',
            'counters': COUNTERS, **changes}


def test_snapshot_of_the_default_route_interface(monkeypatch):
    monkeypatch.setattr(link_info, 'default_route_interface', lambda: None)

    assert preflight.interface_snapshot() == snapshot(
        name=None, speed_mbps=None, duplex=None,
        counters=dict.fromkeys(link_info.COUNTER_NAMES))


@pytest.mark.parametrize('changes, blockers', [
    ({}, []), ({'duplex': 'half'}, ['duplex_not_full']), ({'wireless': True}, ['wifi']),
    ({'duplex': None, 'speed_mbps': None}, []),
])
def test_only_half_duplex_and_wifi_block(changes, blockers):
    assert preflight.blockers(snapshot(**changes)) == blockers


@pytest.mark.parametrize('changes, warnings', [
    ({}, []),
    ({'counters': {**COUNTERS, 'rx_crc_errors': 12}}, ['interface_errors_present']),
    ({'counters': {**COUNTERS, 'rx_dropped': 12}}, []),
    ({'duplex': None}, ['duplex_unknown']),
    ({'name': None, 'duplex': None}, ['interface_unknown']),
])
def test_old_errors_only_warn(changes, warnings):
    assert preflight.warnings(snapshot(**changes)) == warnings
    assert preflight.blockers(snapshot(**changes)) == []


@pytest.mark.parametrize('counter, before, after, increased', [
    ('rx_errors', 1, 2, True), ('tx_errors', 0, 1, True), ('rx_crc_errors', 5, 9, True),
    ('rx_errors', 7, 7, False), ('rx_dropped', 0, 50, False), ('rx_errors', None, 3, False),
])
def test_errors_increasing_during_the_checks(counter, before, after, increased):
    first = snapshot(counters={**COUNTERS, counter: before})
    last = snapshot(counters={**COUNTERS, counter: after})

    assert preflight.errors_increased(first, last) is increased


@pytest.mark.parametrize('speed, subscribed, codes', [
    (1000, 100, []), (1000, 1000, ['port']), (None, 1000, []), (100, 100, ['port']),
    (10_000, 2000, ['software_cap']), (1000, 2000, ['software_cap', 'port']),
])
def test_machine_alerts_name_the_cause(monkeypatch, speed, subscribed, codes):
    monkeypatch.setattr(link_info, 'is_raspberry_pi', lambda: False)

    alerts = preflight.machine_alerts(snapshot(speed_mbps=speed), subscribed)

    assert [a['code'] for a in alerts] == codes


def test_raspberry_pi_is_an_alert(monkeypatch):
    monkeypatch.setattr(link_info, 'is_raspberry_pi', lambda: True)

    assert preflight.machine_alerts(snapshot(), 100) == [{'code': 'raspberry_pi'}]


@pytest.fixture
def recorder():
    files = {}

    def write(name, content):
        files[name] = content
        return f'raw/{name}'

    return Recorder(JobRegistry().add('q', 'iperf3'), 'T2-a1_R_SiteA_C1', write), files


@pytest.mark.parametrize('largest, expected', [(1500, 1500), (1492, 1492), (1300, 1280),
                                               (100, None)])
def test_path_mtu(recorder, fake_popen, largest, expected):
    commands = fake_popen(
        lambda cmd: {'returncode': 0 if int(cmd[-2]) + 28 <= largest else 1, 'stdout': 'x'})

    mtu = preflight.path_mtu(recorder[0], HOST)

    assert mtu == expected
    assert commands[0] == ['ping', '-M', 'do', '-c', '3', '-i', '0.2', '-W', '2',
                           '-s', '1472', HOST]
    assert len(recorder[1]) == 1


def test_reference_ping(recorder, fake_popen):
    commands = fake_popen(lambda cmd: {'stdout': PING})

    result = preflight.reference_ping(recorder[0], HOST)

    assert commands == [['ping', '-c', '100', '-i', '0.2', '-W', '2', HOST]]
    assert (result['rtt_avg'], result['rtt_mdev'], result['loss_percent']) == (2.0, 0.5, 0.0)
    assert recorder[1][result['raw_file'][4:]] == PING


def test_a_ping_without_answer_has_unknown_times(recorder, fake_popen):
    fake_popen(lambda cmd: {'returncode': 1, 'stdout': ''})

    result = preflight.reference_ping(recorder[0], HOST)

    assert result['rtt_avg'] is None and result['loss_percent'] is None


def versions_answer(cmd):
    return {'iperf3': {'stdout': 'iperf 3.12 (cJSON 1.7.15)\nLinux\n'},
            'mtr': {'stdout': 'mtr 0.95\n'},
            'timedatectl': {'stdout': 'no\n'}}[cmd[0]]


def test_versions_and_clock(recorder, fake_popen):
    fake_popen(versions_answer)
    job = recorder[0].job

    versions = preflight.versions(job)

    assert versions == {'speedbox': SPEEDBOX_VERSION, 'iperf3': '3.12', 'mtr': '0.95',
                        'machine': versions['machine']}
    assert versions['machine']
    assert preflight.clock_synchronized(job) is False


def test_missing_tools_give_unknown_values(recorder, monkeypatch, app):
    def missing(cmd, **kwargs):
        raise FileNotFoundError(cmd[0])

    monkeypatch.setattr(subprocess, 'Popen', missing)

    assert preflight.versions(recorder[0].job)['iperf3'] is None
    assert preflight.clock_synchronized(recorder[0].job) is None


@pytest.mark.parametrize('version, old', [('3.12', True), ('3.16', False), ('3.17.1', False),
                                          (None, False), ('x', False)])
def test_old_iperf3_is_flagged(version, old):
    assert preflight.is_old_iperf3(version) is old


def test_names_are_resolved_to_ipv4(monkeypatch):
    seen = []

    def getaddrinfo(host, port, family):
        seen.append((host, family))
        return [(family, 1, 6, '', ('198.51.100.1', 0))]

    monkeypatch.setattr(socket, 'getaddrinfo', getaddrinfo)

    assert preflight.resolve_ipv4('a.example') == '198.51.100.1'
    assert seen == [('a.example', socket.AF_INET)]


def test_an_unresolved_name_gives_none(monkeypatch):
    def fail(*args):
        raise socket.gaierror('no')

    monkeypatch.setattr(socket, 'getaddrinfo', fail)

    assert preflight.resolve_ipv4('a.example') is None
