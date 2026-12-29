# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""The text report of an iperf3 server, read only as far as it is whole.

A 3.18 client needs it against an older server, and `-R` runs need it for what was sent.
A figure computed from a part of it would be made up: a line that cannot be read, a stream
missing from an interval, a hole in time or totals that disagree give None.

Lines are those of the receiving side (jitter and lost/total) or of the sending side
(datagrams). Two-way tests tag them `RX` and `TX`; `[SUM]` lines are never read.
"""
import re
from typing import NamedTuple

_UNITS_TO_MBPS = {'': 1e-6, 'K': 1e-3, 'M': 1.0, 'G': 1e3}
# Rounding of the bounds printed by the server.
MAX_GAP_SECONDS = 0.02
# Reordered datagrams make the intervals and the summary count the holes a little apart.
MIN_LOST_TOLERANCE_PER_STREAM = 2
LOST_TOLERANCE_SHARE = 0.001

_STREAM_LINE = re.compile(r'^\[\s*\d')
_CONNECTED = re.compile(r'^\[\s*(?P<stream>\d+)\]\s+local\s.+\sconnected to\s')
_DATA = re.compile(r'^\[\s*(?P<stream>\d+)\](?:\[[RT]X-[SC]\])?\s+(?P<start>\d+\.\d+)-\s*'
                   r'(?P<end>\d+\.\d+)\s+sec\s+(?P<rest>.*)$')
# The lengths are bounded: a damaged line must not make a number no real test can print.
_RATE = (r'^[\d.]+\s+[KMGT]?Bytes\s+(?P<rate>\d{1,12}(?:\.\d{1,6})?)\s+'
         r'(?P<unit>[KMG]?)bits/sec\s+')
_RECEIVED = re.compile(_RATE + r'(?P<jitter>\d{1,12}(?:\.\d{1,6})?)\s+ms\s+'
                       r'(?P<lost>-?\d{1,15})\s*/\s*(?P<total>\d{1,15})\s+\([^)]*\)\s*(?:\(omitted\))?'
                       r'\s*(?P<end_of>receiver|sender)?\s*$')
_SENT = re.compile(_RATE + r'(?P<datagrams>\d{1,15})\s*(?:\(omitted\))?\s*$')
_OUT_OF_ORDER = 'datagrams received out-of-order'


class ServerText(NamedTuple):
    """`received` and `sent` hold one entry per interval, all streams added up; `lost` and
    `sent_total` come from the summaries. None for whatever is not whole."""
    received: list | None = None
    sent: list | None = None
    lost: int | None = None
    sent_total: int | None = None


def _entry(line):
    """(kind, stream, values) of a data line; None when it cannot be read."""
    data = _DATA.match(line)
    if not data:
        return None
    stream, rest = int(data['stream']), data['rest']
    interval = {'start': float(data['start']), 'end': float(data['end'])}
    received = _RECEIVED.match(rest)
    found = received or _SENT.match(rest)
    if not found:
        return None
    interval['mbps'] = float(found['rate']) * _UNITS_TO_MBPS[found['unit']]
    if not received:
        return 'sent', stream, {**interval, 'total': int(found['datagrams'])}
    values = {**interval, 'jitter_ms': float(found['jitter']), 'lost': int(found['lost']),
              'total': int(found['total'])}
    if found['end_of'] is None:
        return 'received', stream, values
    return ('received' if found['end_of'] == 'receiver' else 'sent') + '_summary', stream, values


def _entries(text):
    """(entries, connected streams), or None when a line of a stream cannot be read."""
    entries, connected = [], set()
    for line in text.splitlines():
        if not _STREAM_LINE.match(line) or line.rstrip().endswith(_OUT_OF_ORDER):
            continue
        link = _CONNECTED.match(line)
        if link:
            connected.add(int(link['stream']))
            continue
        entry = _entry(line)
        if entry is None:
            return None
        entries.append(entry)
    return entries, connected


def _add_up(rows):
    """The figures of all the streams of one interval; the jitter is their mean."""
    added = {'start': rows[0]['start'], 'end': rows[0]['end'],
             'mbps': round(sum(r['mbps'] for r in rows), 3),
             'total': sum(r['total'] for r in rows)}
    if 'lost' in rows[0]:
        added['lost'] = sum(r['lost'] for r in rows)
        added['jitter_ms'] = round(sum(r['jitter_ms'] for r in rows) / len(rows), 3)
    return added


def _intervals(rows, expected):
    """Added up intervals, or None when a stream or a moment is missing."""
    grouped = {}
    for stream, values in rows:
        grouped.setdefault((values['start'], values['end']), []).append((stream, values))
    reached = 0.0
    for start, end in sorted(grouped):
        if (abs(start - reached) > MAX_GAP_SECONDS
                or {stream for stream, _ in grouped[start, end]} != expected):
            return None
        reached = end
    return [_add_up([values for _, values in grouped[key]]) for key in sorted(grouped)] or None


def _agree(intervals, totals, streams, name, share):
    """Whether the intervals add up to what the summaries say."""
    listed = sum(interval[name] for interval in intervals)
    summed = sum(total[name] for total in totals)
    allowed = streams if share is None else max(MIN_LOST_TOLERANCE_PER_STREAM * streams,
                                                 share * sum(t['total'] for t in totals))
    return abs(listed - summed) <= allowed


def _side(entries, connected, kind, other, streams):
    """(intervals, summaries of every stream) of one side, each None when not whole.

    `streams` is the number the client opened each way: a stream may be missing entirely.
    """
    rows = [(stream, values) for found, stream, values in entries if found == kind]
    totals = {stream: values for found, stream, values in entries if found == f'{kind}_summary'}
    own = {stream for stream, _ in rows} | set(totals)
    if not own:
        return None, None
    elsewhere = {stream for found, stream, _ in entries if found.startswith(other)}
    expected = own | (connected - (elsewhere - own))
    if streams and len(expected) != streams:
        return None, None
    intervals = _intervals(rows, expected) if rows else None
    summaries = list(totals.values()) if set(totals) == expected else None
    if intervals and summaries:
        names = [('total', None)] + ([('lost', LOST_TOLERANCE_SHARE)] if kind == 'received'
                                     else [])
        if not all(_agree(intervals, summaries, len(expected), *name) for name in names):
            return None, None
    return intervals, summaries


def stream_count(report):
    """Streams the client opened in each direction, or None."""
    try:
        return int(report['start']['test_start']['num_streams'])
    except (KeyError, TypeError, ValueError):
        return None


def read_report(report):
    """`read` for the server text held by an iperf3 client report."""
    return read(report.get('server_output_text', ''), stream_count(report))


def read(text, streams=None):
    found = _entries(text) if isinstance(text, str) else None
    if found is None:
        return ServerText()
    received, received_totals = _side(*found, 'received', 'sent', streams)
    sent, sent_totals = _side(*found, 'sent', 'received', streams)
    lost = sum(t['lost'] for t in received_totals) if received_totals else None
    sent_total = sum(t['total'] for t in sent_totals) if sent_totals else None
    return ServerText(received, sent, lost, sent_total)
