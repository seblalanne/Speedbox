# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Pure iperf3 helpers: command construction and JSON output analysis.

The manual test and QuickTest differ in small ways (options order, UDP loss percent).
Those differences are intentional here: this module mirrors the existing behaviour.

Directions are seen from the SpeedBox: upload is box to server. In a bidirectional test
iperf3 reports the download in the keys ending with `_bidir_reverse`.
"""
import json

from measure import server_text
from measure.iperf_shape import clean_report
from measure.server_report import parse_client_intervals, parse_server_intervals

# Highest rate a test may ask for, all streams together, in each tested direction.
MAX_TOTAL_BPS = 1_000_000_000
_RATE_UNITS = {'K': 1_000, 'M': 1_000_000, 'G': 1_000_000_000}
_BPS_PER_MBPS = 1_000_000
# A UDP run that emitted less than this share of the requested rate proves nothing.
MIN_EMITTED_RATIO = 0.98
# A second above this share of the requested rate was not sent at the requested rate: after
# a stall of its sender, iperf3 catches up in a burst (197 Mbit/s for 50 after 3 s). Normal
# seconds were measured up to +1.5 % (TCP x4 at 1 Mbit/s), +1.05 % in UDP.
MAX_INTERVAL_RATIO = 1.05
# At a low rate one datagram is several percent: the excess must also be of a few of them.
MAX_EXCESS_DATAGRAMS = 2
# What is received also bunches up in the network (4G, Wi-Fi): a quarter of a second late
# makes +25 %, a stalled sender several times the rate.
MAX_RECEIVED_RATIO = 1.25
# A shorter interval, the tail of a test, holds too few datagrams to make a rate.
MIN_JUDGED_SECONDS = 0.5
# Twice the rounding of the bounds in the text of the server.
MAX_GAP_SECONDS = 0.02
# When a test ends, the last datagrams are still queued and are not counted: up to 0.4 ms of
# them on captures. A cut shorter than this at the very end of a run goes unseen.
END_RACE_SECONDS = 0.001
# Rounding of the durations when comparing the two ends of a `-R` run.
END_TOLERANCE_SECONDS = 0.05
# A 3.18 client is told 0 lost by a 3.12 server: its bytes still tell what arrived. Beyond
# these shares of the datagrams, the loss and the bytes contradict each other.
MAX_UNDERSTATED_SHARE = 0.001
MAX_OVERSTATED_SHARE = 0.01
UDP_PAYLOAD_BYTES = 1200
# What only a loss that can be trusted gives.
_NO_QUALITY = ('jitter_ms', 'lost_packets', 'total_packets', 'lost_percent')
UDP_OPTIONS = ['-u', '-l', str(UDP_PAYLOAD_BYTES), '--get-server-output']


def _rate_bps(bandwidth):
    """Bits per second of a validated `-b` value without unit meaning Mbit/s; 0 for "Max"."""
    unit = bandwidth[-1:].upper()
    if unit in _RATE_UNITS:
        return int(float(bandwidth[:-1]) * _RATE_UNITS[unit])
    return int(float(bandwidth or 0) * _BPS_PER_MBPS)


def total_requested_bps(bandwidth, threads):
    """Rate asked for by all streams together; "Max" means the highest allowed."""
    rate = _rate_bps(bandwidth)
    return rate * threads if rate else MAX_TOTAL_BPS


def rate_label(kbps):
    """'900M', or '1500K' when the rate is not a whole number of Mbit/s."""
    return f'{kbps // 1000}M' if kbps % 1000 == 0 else f'{kbps}K'


def _stream_rate(bandwidth, threads):
    """Value of `-b`, which iperf3 applies to each stream; "Max" shares the bounded total."""
    if not _rate_bps(bandwidth):
        return str(MAX_TOTAL_BPS // threads)
    return bandwidth + 'M' if bandwidth[-1].isdigit() else bandwidth


def judge_udp_rate(result, requested_bps):
    """Tell whether every tested direction emitted what was asked for."""
    requested = round(requested_bps / _BPS_PER_MBPS, 2)
    emitted = [result.get('sent_mbps')]
    if 'download_sent_mbps' in result:
        emitted = [*emitted, result['download_sent_mbps']]
    # An unknown emission proves nothing either.
    return {'requested_mbps': requested,
            'inconclusive': any(mbps is None or mbps < requested * MIN_EMITTED_RATIO
                                for mbps in emitted)}


def _client_intervals(report):
    """(bits per second, seconds) of each interval seen by the box."""
    totals = [interval.get('sum', {}) for interval in report.get('intervals', [])]
    return [(total.get('bits_per_second', 0), total.get('seconds', 0))
            for total in totals if not total.get('omitted')]


def _server_rows(report, emitted=None, is_whole_required=False):
    """(start, bits per second, seconds, datagrams) of each interval sent by the server
    (`-R` or two-way test); empty unless they account for all it says it sent.

    To count datagrams (`is_whole_required`), a total must confirm that none is missing."""
    try:
        structured = report.get('server_output_json')
        if structured:
            totals = [interval['sum'] for interval in structured['intervals']]
            rows = [(total.get('start', 0), total['bits_per_second'], total['seconds'],
                     total.get('packets', 0)) for total in totals if not total.get('omitted')]
            claimed = None
        else:
            text = server_text.read_report(report)
            rows = [(i['start'], i['mbps'] * _BPS_PER_MBPS, i['end'] - i['start'], i['total'])
                    for i in text.sent or ()]
            claimed = text.sent_total
    except (KeyError, TypeError, ValueError, AttributeError):
        return []
    if is_whole_required and not (claimed or emitted):
        return []
    listed = sum(row[3] for row in rows)
    # Both the summaries of the server and the total the client was told.
    if any(expected and abs(listed - expected) > expected * MAX_UNDERSTATED_SHARE
           for expected in (claimed, emitted)):
        return []
    return rows


def _server_intervals(report):
    """(bits per second, seconds) of each interval sent by the server."""
    emitted = _datagrams(report.get('end', {}).get('sum', {}).get('packets'))
    return [(bps, seconds) for _, bps, seconds, _ in _server_rows(report, emitted)]


def _peak_above(intervals, requested_bps, ratio):
    """Highest rate beyond `ratio` and by more than a few datagrams, else None."""
    peaks = [bps for bps, seconds in intervals
             if seconds >= MIN_JUDGED_SECONDS and bps > requested_bps * ratio
             and (bps - requested_bps) * seconds / 8 > MAX_EXCESS_DATAGRAMS * UDP_PAYLOAD_BYTES]
    return max(peaks, default=None)


def _server_received(report):
    """What the server received in each interval of an upload; empty when unreadable."""
    return [(i['mbps'] * _BPS_PER_MBPS, i['end'] - i['start'])
            for i in parse_server_intervals(report) or []]


def _server_holes(report):
    """Holes counted by a receiving server (upload), or None when it does not say it all.

    A 3.18 client gets 0 from a 3.12 server in the totals; only the server report holds them.
    """
    try:
        structured = report.get('server_output_json')
        if structured:
            return _datagrams(structured['end']['sum']['lost_packets'])
        text = server_text.read_report(report)
        if text.lost is not None:
            return max(text.lost, 0)
        seconds = report['end']['sum_received']['seconds']
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    if not text.received or not _cover(text.received, seconds):
        return None
    return max(sum(interval['lost'] for interval in text.received), 0)


def _highest_peak(report, requested_bps, direction):
    """(bits per second, 'sent' or 'received') of the worst interval of either end, or None."""
    box = _client_intervals(report)
    if direction == 'download':
        sent, received = _server_intervals(report), box
    else:
        sent, received = box, _server_received(report)
    peaks = [(_peak_above(sent, requested_bps, MAX_INTERVAL_RATIO), 'sent'),
             (_peak_above(received, requested_bps, MAX_RECEIVED_RATIO), 'received')]
    return max((peak for peak in peaks if peak[0] is not None),
               key=lambda peak: peak[0], default=None)


def judge_udp_step(result, report, requested_bps, direction='upload'):
    """`judge_udp_rate`, and whether an interval went above the requested rate.

    Both ends are judged: after a stall, iperf3 may print at its sender one long flat
    interval, and the burst only shows at the receiver. What is received gets the margin
    that network jitter needs.
    """
    judged = judge_udp_rate(result, requested_bps)
    found = _highest_peak(report, requested_bps, direction)
    if found is None:
        return judged
    peak, source = found
    # The average may be right after a catch-up: the peak is kept and shown.
    return {**judged, 'inconclusive': True, 'rate_exceeded': True, 'peak_source': source,
            'peak_mbps': round(peak / _BPS_PER_MBPS, 2),
            'under_emitted': judged['inconclusive']}


# A silent port must not hold a test: the next one of the range is tried instead.
_CONNECT_OPTIONS = ('--connect-timeout', '3000')


def build_manual_command(server, port, duration, direction, bandwidth, threads, protocol):
    cmd = ['iperf3', '-c', server, '-p', str(port), '-t', str(duration), '-J', '--forceflush',
           *_CONNECT_OPTIONS]

    if direction == 'bidir':
        cmd.append('--bidir')
    elif direction == 'download':
        cmd.append('-R')
    if protocol == 'udp':
        cmd.extend(UDP_OPTIONS)
    cmd.extend(['-b', _stream_rate(bandwidth, threads)])
    if threads > 1:
        cmd.extend(['-P', str(threads)])
    return cmd


# iperf3 writes TCP by blocks: the default 128 KB overshoots the rate by 5% in a second.
_MIN_TCP_BLOCK_BYTES = 512
_MAX_TCP_BLOCK_BYTES = 65536
_TCP_BLOCKS_PER_SECOND = 400


def _strict_tcp_options(rate):
    """Hold each TCP stream under `rate`: small blocks, and pacing by the system too."""
    block = _rate_bps(rate) // 8 // _TCP_BLOCKS_PER_SECOND
    block = max(_MIN_TCP_BLOCK_BYTES, min(_MAX_TCP_BLOCK_BYTES, block))
    return ['-b', rate, '--fq-rate', rate, '-l', str(block)]


def build_quicktest_command(host, port, step, stream=False):
    """`stream` asks for one JSON event per line, flushed as the test runs (3.17+)."""
    output = ['--json-stream', '--forceflush'] if stream else ['-J']
    cmd = ['iperf3', '-c', host, '-p', str(port), '-t', str(step['duration']), *output,
           *_CONNECT_OPTIONS]

    if step.get('direction') == 'bidir':
        cmd.append('--bidir')
    elif step.get('direction') == 'download':
        cmd.append('-R')
    if step['protocol'] == 'udp':
        cmd += [*UDP_OPTIONS, '-b', step['bitrate']]
    else:
        if step['streams'] > 1:
            cmd += ['-P', str(step['streams'])]
        if step['bitrate'] != '0':
            cmd += _strict_tcp_options(step['bitrate'])
    return cmd


def decode_output(stdout, stderr, returncode, invalid_json_message, failure_message):
    """Return (data, None) on success, (None, error message) otherwise.

    The JSON may carry the error even when the return code is not 0.
    """
    err_msg = stderr.strip()
    try:
        data = clean_report(json.loads(stdout))
    except (ValueError, RecursionError):  # also a number too long to be read
        data = None
    if data is None:
        return None, err_msg or invalid_json_message
    return judge_report(data, err_msg, returncode, failure_message)


def judge_report(data, err_msg, returncode, failure_message):
    """(data, None), or (None, error message) when the report or the process failed.

    `data` went through `clean_report`.
    """
    if data.get('error'):
        return None, str(data['error'])
    if returncode != 0:
        return None, err_msg or failure_message
    return data, None


def _rounded(value, digits, scale=1):
    """None stays None: a value that is missing is never a 0."""
    return None if value is None else round(value / scale, digits)


def _mbps(summary):
    return _rounded(summary.get('bits_per_second'), 2, _BPS_PER_MBPS)


def _interval_values(summary, protocol):
    result = {
        'seconds': _rounded(summary.get('end'), 1),
        'mbps': _mbps(summary),
        'bytes': summary.get('bytes'),
        'retransmits': summary.get('retransmits'),
        'sender': summary.get('sender', True)
    }
    if protocol != 'udp':
        return result
    lost, packets = summary.get('lost_packets'), summary.get('packets')
    unknown = lost is None or packets is None
    return {
        **result,
        'jitter_ms': _rounded(summary.get('jitter_ms'), 3),
        'lost_packets': lost,
        'packets': packets,
        'lost_percent': None if unknown else _loss_percent(lost, packets),
    }


def summarize_manual_interval(interval, protocol):
    streams = interval.get('streams', [])
    # One stream of several would pass for the whole rate.
    only = streams[0] if len(streams) == 1 else {}
    return _interval_values(interval.get('sum', only), protocol)


def summarize_reverse_interval(interval, protocol):
    """Download part of a bidirectional interval, or None."""
    summary = interval.get('sum_bidir_reverse')
    return None if summary is None else _interval_values(summary, protocol)


def _loss_percent(lost, packets):
    return round((lost / max(packets, 1)) * 100, 3)


def _datagrams(value):
    """A datagram counter of the report, or None when it holds none."""
    return value if type(value) is int and value >= 0 else None


def _receiver_intervals(report, direction):
    """What the receiving end lists for each interval, or None."""
    if report is None or direction == 'bidir':
        return None
    parse = parse_client_intervals if direction == 'download' else parse_server_intervals
    return parse(report)


def _cover(intervals, seconds):
    """Whether the intervals follow each other from the start to the end of the run."""
    reached = 0.0
    for interval in intervals or ():
        if abs(interval['start'] - reached) > MAX_GAP_SECONDS:
            return False
        reached = interval['end']
    return bool(intervals) and reached >= seconds - MIN_JUDGED_SECONDS


def _counted(received, emitted, intervals):
    """Datagrams up to the last one the receiver saw, or None when it did not say.

    Never `end.sum.packets`: it holds what the sender emitted, so a line cut until the end
    would lose nothing. The counter is checked against the intervals of the receiver.
    """
    seen = _datagrams(received.get('packets'))
    seconds = received.get('seconds', 0)
    if seen is None or not seconds or not _cover(intervals, seconds):
        return seen
    listed = sum(interval['total'] for interval in intervals)
    return listed if seen - listed > emitted / seconds * MIN_JUDGED_SECONDS else seen


LATE_SLACK_SECONDS = 0.01


def _late_of(rows, emitted, heard, lasted):
    """Datagrams of the lines of the server that the box did not wait for."""
    late = [(seconds, datagrams) for start, _, seconds, datagrams in rows
            if start >= heard - END_TOLERANCE_SECONDS]
    # A line of no printed duration is what the server flushes as it stops.
    flushed = sum(datagrams for seconds, datagrams in late if seconds <= 0)
    # Of the others, never more than it had time to send once the box stopped listening.
    after = round(emitted / lasted * (lasted - heard + END_RACE_SECONDS))
    rest = sum(d for _, d in late) - flushed
    # An excess within 10 ms of traffic is the uneven pacing of the sender, not a loss.
    return flushed + (rest if rest - after <= emitted / lasted * LATE_SLACK_SECONDS else after)


def _sent_in_time(emitted, sent, received, rows):
    """Datagrams of a `-R` run emitted before the receiver stopped counting.

    The server only stops when the end of the test reaches it: on a link 300 ms away it
    sends 0.6 s more, which the box never meant to receive.
    """
    durations = [d for d in (sent.get('seconds'), received.get('seconds')) if d]
    if not durations:
        return emitted
    if len(durations) == 1:  # how much was sent too late cannot be told
        return None
    # A two-way test swaps the two durations: the box stopped listening at the shorter one.
    heard, lasted = min(durations), max(durations)
    if rows:
        return emitted - _late_of(rows, emitted, heard, lasted)
    return round(emitted * heard / lasted)


def _missing_at_the_end(emitted, sent, received, counted, rows):
    """(datagrams lost after the last one seen, datagrams that count as emitted)."""
    seconds = received.get('seconds') or sent.get('seconds')
    race = emitted / seconds * END_RACE_SECONDS if seconds else 0
    allowance = max(MAX_EXCESS_DATAGRAMS, race)
    if emitted - counted <= allowance:
        return 0, emitted
    if rows is not None:  # the server sends: see `_sent_in_time`
        emitted = _sent_in_time(emitted, sent, received, rows)
        if emitted is None:
            return None, None
    missing = emitted - counted
    return (missing if missing > allowance else 0), emitted


def _emitted(total, sent, server_rows):
    """Datagrams emitted. A 3.12 server tells a 3.18 client that it sent 0: its lines, or
    else the total, say what really left."""
    return (_datagrams(sent.get('packets'))
            or sum(datagrams for _, _, _, datagrams in server_rows or ())
            or _datagrams(total.get('packets')))


def _contradicts_bytes(counted, holes, received, emitted, payload):
    """Whether the loss disagrees with the bytes received, the one figure always right."""
    size = received.get('bytes')
    if not payload or size is None:
        return False
    # Datagrams seen and not reported as holes, which the bytes do not hold (or the reverse).
    gap = counted - holes - size / payload
    return (gap > max(MAX_EXCESS_DATAGRAMS, emitted * MAX_UNDERSTATED_SHARE)
            or -gap > max(MAX_EXCESS_DATAGRAMS, emitted * MAX_OVERSTATED_SHARE))


def _udp_quality(total, sent, received, intervals=None, server_rows=None, server_holes=None,
                 payload=None):
    """Loss and jitter; None, never 0, for what the report cannot tell.

    Lost are the holes the receiver counted and everything after the last one it saw.
    `server_rows` is given when the server sends (`-R`), even empty.
    """
    emitted = _emitted(total, sent, server_rows)
    holes = _datagrams(total.get('lost_packets', received.get('lost_packets')))
    if server_holes is not None:
        holes = max(holes or 0, server_holes)
    counted = _counted(received, emitted, intervals) if emitted else None
    if (counted is None or holes is None
            or _contradicts_bytes(counted, holes, received, emitted, payload)):
        return dict.fromkeys(_NO_QUALITY)
    missing, emitted = _missing_at_the_end(emitted, sent, received, counted, server_rows)
    if missing is None:
        return dict.fromkeys(_NO_QUALITY)
    lost = min(missing + holes, emitted)
    jitter = total.get('jitter_ms', received.get('jitter_ms'))
    return {
        'jitter_ms': None if jitter is None or lost == emitted else round(jitter, 3),
        'lost_packets': lost,
        'total_packets': emitted,
        'lost_percent': _loss_percent(lost, emitted),
    }


def _one_way(end, protocol):
    sent = end.get('sum_sent', {})
    received = end.get('sum_received', {})
    total = end.get('sum', {}) if protocol == 'udp' else {}
    # An old UDP report may only hold `sum`, which then tells what was sent.
    return {
        'sent_mbps': _mbps({**total, **sent}),
        'sent_bytes': sent.get('bytes', total.get('bytes')),
        **_reception(received),
        'retransmits': 0 if protocol == 'udp' else sent.get('retransmits'),
    }


def _reception(received):
    """Rate and volume received: what was sent never stands in for them."""
    return {'received_mbps': _mbps(received), 'received_bytes': received.get('bytes')}


def _payload(report):
    """Size of the datagrams of the run, or None."""
    try:
        return _datagrams(report['start']['test_start']['blksize'])
    except (KeyError, TypeError):
        return None


def _is_uncheckable(report, received, server_holes):
    """Whether nothing confirms the loss of an upload: the server report does not give it and
    the bytes cannot be checked. A 3.12 server may then tell a 3.18 client that nothing was
    lost. Without a report, only the totals were asked for."""
    return (report is not None and server_holes is None
            and (_payload(report) is None or received.get('bytes') is None))


def _download_of_bidir(end, protocol, report):
    sent = end.get('sum_sent_bidir_reverse', {})
    received = end.get('sum_received_bidir_reverse', {})
    reception = _reception(received)
    result = {**reception, 'download_mbps': reception['received_mbps'],
              'download_sent_mbps': _mbps(sent)}
    if protocol != 'udp':
        return {**result, 'download_retransmits': sent.get('retransmits')}
    total = end.get('sum_bidir_reverse', {})
    rows = _server_rows(report or {}, _datagrams(total.get('packets')), is_whole_required=True)
    quality = _udp_quality(total, sent, received, server_rows=rows, payload=_payload(report))
    return {**result, **{f'download_{key}': value for key, value in quality.items()}}


def summarize_manual_end(end, protocol, direction='upload', report=None):
    """`sent_*` is what the box (or, in download, the server) emitted.

    `upload_mbps` and `download_mbps` are the rates received in each tested direction.
    With the whole `report`, the UDP loss is checked against the intervals of the receiver.
    """
    result = _one_way(end, protocol)
    if protocol == 'udp':
        is_download = direction == 'download'
        emitted = _datagrams(end.get('sum', {}).get('packets'))
        server_rows = None
        if is_download:
            server_rows = _server_rows(report or {}, emitted, is_whole_required=True)
        holes = None if is_download else _server_holes(report or {})
        quality = _udp_quality(end.get('sum', {}), end.get('sum_sent', {}),
                               end.get('sum_received', {}),
                               _receiver_intervals(report, direction), server_rows, holes,
                               _payload(report))
        if not is_download and _is_uncheckable(report, end.get('sum_received', {}), holes):
            quality = dict.fromkeys(_NO_QUALITY)
        result.update(quality)
    key = 'download_mbps' if direction == 'download' else 'upload_mbps'
    result = {**result, key: result['received_mbps']}
    if direction != 'bidir':
        return result
    return {**result, **_download_of_bidir(end, protocol, report)}


def summarize_quicktest_end(end, protocol, direction='upload', report=None):
    result = summarize_manual_end(end, protocol, direction, report)
    if protocol == 'udp':
        del result['retransmits']
    return result


def _compact_interval(interval):
    """Per-stream values are dropped when the interval has its totals."""
    if 'sum' not in interval:
        return interval
    return {key: value for key, value in interval.items() if key != 'streams'}


def extract_raw(data):
    """What is kept of the iperf3 report for later analysis."""
    start = data.get('start', {})
    raw = {key: start[key] for key in ('version', 'timestamp', 'test_start') if key in start}
    raw['intervals'] = [_compact_interval(i) for i in data.get('intervals', [])]
    raw['end'] = data.get('end', {})
    server = {key: data[key] for key in ('server_output_json', 'server_output_text')
              if key in data}
    return {**raw, **server}


def _misordered(report):
    """Out-of-order datagrams counted by the receiving side of `report`, or None."""
    streams = [s.get('udp', {}) for s in report.get('end', {}).get('streams', [])]
    counts = [s['out_of_order'] for s in streams
              if s.get('sender') is False and 'out_of_order' in s]
    return sum(counts) if counts else None


def out_of_order(data, direction):
    """Only the receiver counts them: the server for an upload, the box for a download."""
    server = _misordered(data.get('server_output_json', {}))
    local = _misordered(data)
    if direction == 'upload':
        values = {'out_of_order': server}
    elif direction == 'download':
        values = {'out_of_order': local}
    else:
        values = {'out_of_order': server, 'download_out_of_order': local}
    return {key: value for key, value in values.items() if value is not None}
