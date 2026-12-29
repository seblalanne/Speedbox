# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""The `--json-stream` output of iperf3 (3.17+): one JSON event per line.

The events carry the same objects as the single document of `-J`, which is rebuilt here
so that what is recorded does not depend on the way iperf3 was read.
"""
import json
import subprocess
from functools import lru_cache

from measure.iperf_shape import clean_interval, clean_report
from measure.iperf_tools import judge_report

STREAM_OPTION = '--json-stream'
HELP_TIMEOUT_SECONDS = 5
# iperf3 may close a test with a few milliseconds: too short to be a rate of one second.
MIN_LIVE_SECONDS = 0.5
_REPEATED = 'interval'
_SINGLE = ('start', 'end', 'error', 'server_output_text', 'server_output_json')


def detect_support():
    """Ask the installed iperf3 whether it can stream; False when it cannot be asked."""
    try:
        answer = subprocess.run(['iperf3', '--help'], capture_output=True, text=True,
                                timeout=HELP_TIMEOUT_SECONDS, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return STREAM_OPTION in answer.stdout + answer.stderr


@lru_cache(maxsize=1)
def supported():
    """`detect_support`, asked once: iperf3 does not change while the service runs."""
    return detect_support()


def parse_line(line):
    """(event, data) of one line, or None when it is not an event."""
    try:
        event = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(event, dict) or 'event' not in event:
        return None
    return event['event'], event.get('data')


def _assemble(events):
    """The `-J` document; the last value of a repeated key wins, as when JSON is read."""
    single = {name: data for name, data in events if name in _SINGLE}
    intervals = [data for name, data in events if name == _REPEATED]
    if 'start' not in single and 'error' not in single:
        return None
    return {**single, 'intervals': intervals}


def as_document(stdout):
    """A streamed output as the text `-J` would have printed; anything else unchanged."""
    events = [parse_line(line) for line in stdout.splitlines() if line.strip()]
    report = None if None in events else _assemble(events)
    if report is None:
        return stdout
    # A test refused before it started has no `start` event; `-J` still writes the key.
    return json.dumps({'start': {}, **report})


def decode_stream(stdout, stderr, returncode, invalid_json_message, failure_message):
    """Same contract as `decode_output`, for a streamed output."""
    err_msg = stderr.strip()
    lines = [line for line in stdout.splitlines() if line.strip()]
    events = [parse_line(line) for line in lines]
    report = None if None in events else _assemble(events)
    # Without its end, the document of -J would not be valid JSON.
    if report is None or ('end' not in report and 'error' not in report):
        return None, err_msg or invalid_json_message
    return judge_report(clean_report(report), err_msg, returncode, failure_message)


def live_from_line(line):
    """`live_value` of a streamed line, or None when the line is not an interval."""
    event = parse_line(line)
    return live_value(event[1]) if event and event[0] == _REPEATED else None


def live_value(interval):
    """Rate of one interval as measured by this side, or None when there is none to show."""
    total = clean_interval(interval).get('sum', {})
    if total.get('omitted') or total.get('seconds', 0) < MIN_LIVE_SECONDS:
        return None
    if 'bits_per_second' not in total or 'end' not in total:
        return None
    return {'second': round(total['end'], 1),
            'mbps': round(total['bits_per_second'] / 1_000_000, 2),
            'sender': bool(total.get('sender', True))}
