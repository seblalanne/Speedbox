# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Pure parsing of `mtr -j` reports."""
import json
import re

LOSS_WARN_MAX = 5
LOSS_DEGRADED_MAX = 20
SPIKE_DELTA_MS = 20
SPIKE_FACTOR = 3
# A tripled latency of a few milliseconds is no problem on the path.
SPIKE_FACTOR_MIN_DELTA_MS = 10


def _number(value):
    return value if isinstance(value, (int, float)) else 0


def _loss_class(loss):
    if loss == 0:
        return 'good'
    if loss <= LOSS_WARN_MAX:
        return 'warn'
    if loss <= LOSS_DEGRADED_MAX:
        return 'degraded'
    return 'critical'


def _downstream_floor(values):
    """For each hop, the lowest value from it to the destination (None is skipped).

    What a hop shows but the following ones do not is its own ICMP handling, not the path.
    """
    floors, lowest = [], None
    for value in reversed(values):
        if value is not None:
            lowest = value if lowest is None else min(lowest, value)
        floors.append(None if value is None else lowest)
    return floors[::-1]


def _is_rise(previous, avg):
    if avg is None:
        return False
    delta = avg - previous
    tripled = previous > 0 and avg > previous * SPIKE_FACTOR
    return delta > SPIKE_DELTA_MS or (tripled and delta >= SPIKE_FACTOR_MIN_DELTA_MS)


def classify_hubs(hubs):
    """Copies of the hops with `loss_class` and `spike` limited to what reaches the end."""
    hubs = [hub for hub in hubs if isinstance(hub, dict)]
    losses = _downstream_floor([_number(hub.get('loss')) for hub in hubs])
    latencies = _downstream_floor([_number(hub.get('avg')) or None for hub in hubs])
    classified, previous = [], 0
    for hub, loss, avg in zip(hubs, losses, latencies):
        spike = _is_rise(previous, avg) and _number(hub.get('hop')) > 1
        previous = avg if avg is not None and avg > 0 else previous
        classified.append({**hub, 'loss_class': _loss_class(loss), 'spike': spike})
    return classified


def _parse_hub(hub):
    host_str = hub.get('host', '???')
    m = re.match(r'^(.+?)\s+\((.+)\)$', host_str)
    hostname, ip = (m.group(1), m.group(2)) if m else (host_str, host_str)
    return {
        'hop': hub.get('count', 0),
        'hostname': hostname, 'ip': ip,
        'asn': hub.get('ASN', ''),
        'loss': hub.get('Loss%', 0),
        'snt': hub.get('Snt', 0),
        'last': hub.get('Last', 0), 'avg': hub.get('Avg', 0),
        'best': hub.get('Best', 0), 'wrst': hub.get('Wrst', 0),
        'stdev': hub.get('StDev', 0),
        'mpls': hub.get('MPLS') or hub.get('Mplss'),
    }


def parse_mtr_hubs(hubs_raw):
    return classify_hubs([_parse_hub(hub) for hub in hubs_raw])


def mtr_command(host, cycles, max_hops, interval=None, grace=None):
    """`grace` is how long the last replies are waited for (5 s when not given)."""
    pace = [] if interval is None else ['-i', str(interval)]
    pace += [] if grace is None else ['-G', str(grace)]
    return ['mtr', '-j', '-z', '-e', '-b', '-c', str(cycles), '-m', str(max_hops), *pace, host]


def mtr_timeout(cycles, interval=1):
    """Twice the probing time, with room for the last replies and name resolution."""
    return round(cycles * interval * 2) + 60


def parse_mtr_report(stdout, default_cycles):
    """Parse the JSON output of mtr. Raises json.JSONDecodeError on anything else."""
    report = json.loads(stdout).get('report', {})
    meta = report.get('mtr', {})
    return {
        'src': meta.get('src', ''),
        'dst': meta.get('dst', ''),
        'cycles': meta.get('tests', default_cycles),
        'hubs': parse_mtr_hubs(report.get('hubs', [])),
    }


def mtr_outcome(stdout, stderr, code, cycles):
    """The report of a finished mtr, or `error` when it gave none."""
    if code != 0:
        return {'error': stderr.strip() or 'MTR error'}
    try:
        return parse_mtr_report(stdout, cycles)
    except (ValueError, AttributeError, TypeError):
        # An unknown host: mtr exits 0, prints no report and says why on stderr.
        return {'error': stderr.strip() or 'invalid MTR report'}
