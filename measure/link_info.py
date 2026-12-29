# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Can this machine validate a 1 Gbit/s link? Reads system files only, runs nothing."""
import os

MODEL_FILE = '/proc/device-tree/model'
ROUTE_FILE = '/proc/net/route'
SYS_NET = '/sys/class/net'
LIMITING_SPEED_MBPS = 1000
# Some drivers report "unknown" as the largest 32-bit value instead of -1.
_UNKNOWN_SPEED = 2 ** 32 - 1
_ROUTE_UP = 0x1
_NO_ADDRESS = '00000000'
DUPLEX_VALUES = ('full', 'half')
COUNTER_NAMES = ('rx_errors', 'tx_errors', 'rx_crc_errors', 'rx_dropped', 'tx_dropped')


def _read(path):
    try:
        with open(path, 'r', errors='replace') as f:
            return f.read()
    except OSError:
        return ''


def is_raspberry_pi():
    return 'Raspberry Pi' in _read(MODEL_FILE)


def model_name():
    """Board model announced by the device tree, or ''."""
    return _read(MODEL_FILE).replace('\0', '').strip()


def _default_route(line):
    """(metric, interface) of an active IPv4 default route, or None."""
    fields = line.split()
    if len(fields) < 8 or fields[1] != _NO_ADDRESS or fields[7] != _NO_ADDRESS:
        return None
    try:
        flags, metric = int(fields[3], 16), int(fields[6])
    except ValueError:
        return None
    return (metric, fields[0]) if flags & _ROUTE_UP else None


def default_route_interface():
    """Interface of the default route with the lowest metric, or None."""
    routes = filter(None, map(_default_route, _read(ROUTE_FILE).splitlines()))
    best = min(routes, default=None)
    return None if best is None else best[1]


def link_speed_mbps(interface):
    """Negotiated speed, or None when unknown (virtual interface, WiFi, link down)."""
    if not interface:
        return None
    try:
        speed = int(_read(f'{SYS_NET}/{interface}/speed').strip())
    except ValueError:
        return None
    return speed if 0 < speed < _UNKNOWN_SPEED else None


def duplex(interface):
    """'full' or 'half', or None when the interface does not tell."""
    if not interface:
        return None
    value = _read(f'{SYS_NET}/{interface}/duplex').strip()
    return value if value in DUPLEX_VALUES else None


def _counter(interface, name):
    try:
        return int(_read(f'{SYS_NET}/{interface}/statistics/{name}').strip())
    except ValueError:
        return None


def counters(interface):
    """Cumulated error and drop counters since boot; None for an unreadable one."""
    return {name: _counter(interface, name) for name in COUNTER_NAMES}


def is_wireless(interface):
    if not interface:
        return False
    return any(os.path.isdir(f'{SYS_NET}/{interface}/{marker}')
               for marker in ('wireless', 'phy80211'))


def detect_alert():
    """What makes a 1 Gbit/s result doubtful on this machine, or None."""
    raspberry = is_raspberry_pi()
    interface = default_route_interface()
    speed = link_speed_mbps(interface)
    if not raspberry and (speed is None or speed > LIMITING_SPEED_MBPS):
        return None
    return {'raspberry_pi': raspberry, 'interface': interface, 'speed_mbps': speed}
