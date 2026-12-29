# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""A test lost while it opens, as on a lossy line: what may be run again, and how often.

iperf3 sends a single datagram to open a UDP stream and waits for a single answer: losing
either fails the run before anything is emitted. A run that has started is never replayed,
whatever its error: a cut or an exceeded rate is a result.
"""
import json

from measure.iperf_ports import is_port_unavailable

# Runs of one test, the first included.
ATTEMPTS = 3
PAUSE_SECONDS = 2
# iperf3 3.18 gives up on a lost UDP opening after 30 s: a command must be given longer,
# or it is killed before it says why (a probe lasts 1 s).
LOST_OPENING_SECONDS = 30
# Echo requests sent to tell a lossy path from a target that is gone.
REACH_PINGS = 10
# Seen under random loss, the last one only when no SYN of the control connection passed.
_OPENING_ERRORS = ('unable to read from stream socket', 'unable to receive control message')
_NO_ANSWER = ('unable to connect to server', 'timed out')


def _is_lost_message(error, has_range):
    """In an announced range a silent port is walked over, not tried again."""
    if is_port_unavailable(error, has_range):
        return False
    message = str(error)
    return (any(known in message for known in _OPENING_ERRORS)
            or all(part in message.lower() for part in _NO_ANSWER))


def is_opening_failure(stdout, error, has_range):
    """Whether this run failed while opening, without having started the test."""
    if not _is_lost_message(error, has_range):
        return False
    try:
        report = json.loads(stdout)
        return 'test_start' not in report['start'] and not report['intervals']
    except (ValueError, KeyError, TypeError):
        return False
