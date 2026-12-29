# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Pure parsing of the summary printed by `ping`."""
import re

_COUNTS = re.compile(
    r'(\d+) packets transmitted, (\d+) received.*?(\d+(?:\.\d+)?)% packet loss')
_RTT = re.compile(r'rtt min/avg/max/mdev = ([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+)')


def parse_ping_summary(output):
    """Packet counts and round-trip times; a value that is not printed is left out."""
    stats = {}
    counts, rtt = _COUNTS.search(output), _RTT.search(output)
    if counts:
        stats['packets_sent'] = int(counts.group(1))
        stats['packets_received'] = int(counts.group(2))
        stats['loss_percent'] = float(counts.group(3))
    if rtt:
        names = ('rtt_min', 'rtt_avg', 'rtt_max', 'rtt_mdev')
        stats.update(zip(names, map(float, rtt.groups())))
    return stats
