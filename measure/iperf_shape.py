# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""An iperf3 report with only what has the expected type.

A report cut short or damaged may hold anything anywhere. What is not of the right type is
left out, so that every reader only has to handle what is missing: unknown, never 0.
"""
import math

# No counter of a real test gets near this; beyond it, arithmetic overflows.
_MAX_FIGURE = 1e18
_FIGURES = frozenset((
    'bits_per_second', 'bytes', 'seconds', 'packets', 'lost_percent', 'retransmits',
    'blksize', 'num_streams', 'out_of_order'))
# Figures iperf3 may print below 0: a reordered datagram fills a hole counted before.
_SIGNED_FIGURES = frozenset(('lost_packets', 'jitter_ms'))
_OBJECTS = frozenset((
    'sum', 'sum_sent', 'sum_received', 'sum_bidir_reverse', 'sum_sent_bidir_reverse',
    'sum_received_bidir_reverse', 'udp', 'sender', 'receiver', 'test_start',
    'server_output_json'))
_LISTS_OF_OBJECTS = frozenset(('intervals', 'streams'))
# Objects at the top of a report, numbers anywhere else.
_BOUNDS = frozenset(('start', 'end'))
# `sender` is also a flag of the totals.
_FLAGS = frozenset(('sender',))
_DROPPED = object()


def _is_number(value, lowest=-_MAX_FIGURE):
    return (type(value) in (int, float) and math.isfinite(value)
            and lowest <= value <= _MAX_FIGURE)


def _any_value(value):
    """A value no reader computes with: kept, as long as it stays valid JSON."""
    if isinstance(value, dict):
        return {key: kept for key, item in value.items()
                if (kept := _any_value(item)) is not _DROPPED}
    if isinstance(value, list):
        return [kept for item in value if (kept := _any_value(item)) is not _DROPPED]
    if isinstance(value, float) and not math.isfinite(value):
        return _DROPPED
    return value


def _field(key, value, is_report):
    """The value of `key` if it has the expected type, else `_DROPPED`."""
    if key in _BOUNDS and not is_report:
        return value if _is_number(value, 0) else _DROPPED
    if key in _FIGURES:
        return value if _is_number(value, 0) else _DROPPED
    if key in _SIGNED_FIGURES:
        return value if _is_number(value) else _DROPPED
    if key in _FLAGS and isinstance(value, (bool, int)):
        return value
    if key in _OBJECTS or key in _BOUNDS:
        if not isinstance(value, dict):
            return _DROPPED
        return _object(value, is_report=key == 'server_output_json')
    if key in _LISTS_OF_OBJECTS:
        if not isinstance(value, list):
            return _DROPPED
        return [_object(item) for item in value if isinstance(item, dict)]
    if key == 'server_output_text' and not isinstance(value, str):
        return _DROPPED
    return _any_value(value)


def _object(data, is_report=False):
    return {key: kept for key, value in data.items()
            if (kept := _field(key, value, is_report)) is not _DROPPED}


def clean_report(report):
    """A new report without what has the wrong type; None when it is not a report."""
    return _object(report, is_report=True) if isinstance(report, dict) else None


def clean_interval(interval):
    """The same for one interval, as streamed; empty when it is not one."""
    return _object(interval) if isinstance(interval, dict) else {}
