# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Per-second UDP figures, as printed or returned by the receiving server.

The client intervals of an upload do not hold the loss. Anything unreadable gives None:
an unknown value must never look like "no loss".
"""
from measure import server_text


def _json_interval(interval):
    total = interval['sum']
    return {
        'start': total['start'], 'end': total['end'],
        'mbps': round(total['bits_per_second'] / 1e6, 2),
        'jitter_ms': round(total['jitter_ms'], 3),
        'lost': total['lost_packets'], 'total': total['packets'],
    }


def parse_client_intervals(report):
    """Intervals measured by the client when it is the receiver (`-R`), or None."""
    try:
        intervals = [_json_interval(i) for i in report['intervals']]
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    return [i for i in intervals if i['end'] > i['start']] or None


def parse_server_intervals(report):
    """List of intervals of an iperf3 client report, or None."""
    try:
        structured = report.get('server_output_json')
        if structured:
            intervals = [_json_interval(i) for i in structured['intervals']]
        else:
            intervals = server_text.read_report(report).received or []
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    # A trailing interval of no duration holds a few datagrams: its ratio means nothing.
    return [i for i in intervals if i['end'] > i['start']] or None
