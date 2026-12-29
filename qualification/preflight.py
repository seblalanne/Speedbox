# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Checks made before a ramp: interface, MTU, reference ping, versions and clock."""
import platform
import re
import socket

from core.jobs import launch
from measure import link_info
from measure.ping_tools import parse_ping_summary
from qualification import SPEEDBOX_VERSION, opening, plan
from qualification.measures import run_command

ERROR_COUNTERS = ('rx_errors', 'tx_errors', 'rx_crc_errors')
MTU_CANDIDATES = (1500, 1492, 1480, 1460, 1450, 1400, 1280)
_IP_ICMP_HEADERS = 28
PING_COUNT = 100
PING_FIELDS = ('packets_sent', 'packets_received', 'loss_percent', 'rtt_min', 'rtt_avg',
               'rtt_max', 'rtt_mdev')
RECOMMENDED_IPERF3 = (3, 16)
COMMAND_TIMEOUT_SECONDS = 10
PING_TIMEOUT_SECONDS = 90


def interface_snapshot():
    """State of the interface of the default route; unknown values are None."""
    name = link_info.default_route_interface()
    return {'name': name, 'wireless': link_info.is_wireless(name),
            'speed_mbps': link_info.link_speed_mbps(name), 'duplex': link_info.duplex(name),
            'counters': link_info.counters(name) if name else
            dict.fromkeys(link_info.COUNTER_NAMES)}


def blockers(snapshot):
    """What forbids a ramp. A virtual interface tells nothing, so it does not block."""
    found = []
    if snapshot['wireless']:
        found.append('wifi')
    if snapshot['duplex'] == 'half':
        found.append('duplex_not_full')
    return found


def warnings(snapshot):
    if snapshot['name'] is None:
        return ['interface_unknown']
    found = []
    if snapshot['duplex'] is None:
        found.append('duplex_unknown')
    if any(snapshot['counters'][name] for name in ERROR_COUNTERS):
        found.append('interface_errors_present')
    return found


def errors_increased(before, after):
    """Errors counted between two snapshots; drops are recorded but never judged."""
    pairs = ((before['counters'][name], after['counters'][name]) for name in ERROR_COUNTERS)
    return any(first is not None and last is not None and last > first
               for first, last in pairs)


def usable_port_mbps(speed_mbps):
    return speed_mbps * plan.USABLE_PORT_SHARE


def machine_alerts(snapshot, subscribed_mbps):
    """Why this machine may not validate the subscribed rate: causes, not a diagnosis."""
    alerts = []
    base = plan.ramp_base(subscribed_mbps)
    if subscribed_mbps > base:
        alerts.append({'code': 'software_cap', 'max_mbps': base})
    speed = snapshot['speed_mbps']
    if speed is not None and base > usable_port_mbps(speed):
        alerts.append({'code': 'port', 'speed_mbps': speed})
    if link_info.is_raspberry_pi():
        alerts.append({'code': 'raspberry_pi'})
    return alerts


def resolve_ipv4(host):
    try:
        return socket.getaddrinfo(host, None, socket.AF_INET)[0][4][0]
    except (OSError, IndexError, UnicodeError):
        return None


def _mtu_command(ip, mtu):
    return ['ping', '-M', 'do', '-c', '3', '-i', '0.2', '-W', '2',
            '-s', str(mtu - _IP_ICMP_HEADERS), ip]


def path_mtu(recorder, ip):
    """Largest candidate that goes through without fragmentation, or None."""
    outputs, found = [], None
    for mtu in MTU_CANDIDATES:
        if recorder.job.stopped:
            break
        stdout, stderr, code = launch(recorder.job, _mtu_command(ip, mtu),
                                      COMMAND_TIMEOUT_SECONDS, lambda elapsed: None, text=True)
        outputs.append(f'# MTU {mtu}\n{stdout}{stderr}')
        if code == 0:
            found = mtu
            break
    recorder.save('mtu', '\n'.join(outputs), 'txt')
    return found


def reachable(recorder, ip):
    """Whether at least one of a few echo requests is answered."""
    cmd = ['ping', '-c', str(opening.REACH_PINGS), '-i', '0.2', '-W', '2', ip]
    stdout, _, _, _ = run_command(recorder, 'ping-reach', 'txt', cmd, PING_TIMEOUT_SECONDS,
                                  lambda elapsed: None)
    return bool(parse_ping_summary(stdout).get('packets_received'))


def reference_ping(recorder, ip, on_tick=lambda elapsed: None):
    cmd = ['ping', '-c', str(PING_COUNT), '-i', '0.2', '-W', '2', ip]
    stdout, _, _, raw_file = run_command(recorder, 'ping', 'txt', cmd, PING_TIMEOUT_SECONDS,
                                         on_tick)
    stats = parse_ping_summary(stdout)
    return {**{name: stats.get(name) for name in PING_FIELDS}, 'raw_file': raw_file}


def _output(job, cmd):
    """Standard output of a short command, or '' when it cannot run."""
    try:
        stdout, _, code = launch(job, cmd, COMMAND_TIMEOUT_SECONDS, lambda elapsed: None,
                                 text=True)
    except OSError:
        return ''
    return stdout if code == 0 else ''


def _version(job, tool, pattern):
    match = re.search(pattern, _output(job, [tool, '--version']))
    return match.group(1) if match else None


def versions(job):
    return {
        'speedbox': SPEEDBOX_VERSION,
        'iperf3': _version(job, 'iperf3', r'iperf (\d+(?:\.\d+)+)'),
        'mtr': _version(job, 'mtr', r'mtr (\d+(?:\.\d+)+)'),
        'machine': link_info.model_name() or platform.machine(),
    }


def is_old_iperf3(version):
    try:
        return tuple(int(part) for part in version.split('.')[:2]) < RECOMMENDED_IPERF3
    except (AttributeError, ValueError):
        return False


def clock_synchronized(job):
    """NTP state, or None when the system cannot tell."""
    answer = _output(job, ['timedatectl', 'show', '-p', 'NTPSynchronized', '--value']).strip()
    return {'yes': True, 'no': False}.get(answer)
