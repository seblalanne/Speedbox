# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Test matrix, ramp steps and planned durations. Pure values."""
from dataclasses import dataclass
from datetime import timedelta

from core.validation import MAX_BITRATE_MBPS

PAYLOAD_BYTES = 1200
# Seen from the box: each line and TCP test is measured upload first, then download.
DIRECTIONS = ('upload', 'download')
# 1200 useful bytes out of 1266 on the wire.
USABLE_PORT_SHARE = PAYLOAD_BYTES / 1266
_RAMP = ((10, 30), (50, 30), (90, 60), (100, 60))
# kbit/s of one percent of 1 Mbit/s: the steps stay whole numbers, never 0.
_KBPS_PER_PERCENT = 10

POSITIONS = ('lan', 'termination', 'site_b')
SITE_OF_POSITION = {'lan': 'SiteA', 'termination': 'SiteA', 'site_b': 'SiteB'}
CONNECTIONS = ('direct', 'behind_equipment', 'unknown')
TARGET_SLOTS = ('C1', 'C2', 'C3')
SITE_B_TARGET = 'SiteB'

IDLE_MTR_CYCLES = 500
LOAD_MTR_CYCLES = 950
MTR_INTERVAL_SECONDS = 0.2
MTR_MAX_HOPS = 30
TCP_SECONDS = 30
TCP_SESSIONS = (1, 10)
TCP_AFTER_LINE = 'T2'
TCP_MAX_UDP_LOSS_PERCENT = 0.01
LINE_SECONDS = 520
TCP_TOTAL_SECONDS = 120
DAILY_REBOOT_HOUR = 4


@dataclass(frozen=True)
class Line:
    id: str
    position: str
    target: str


@dataclass(frozen=True)
class Step:
    percent: int
    kbps: int
    duration: int


LINES = (
    Line('T1', 'lan', 'C1'),
    Line('T2', 'termination', 'C1'),
    Line('T3', 'termination', 'C2'),
    Line('T4', 'termination', 'C3'),
    Line('T5', 'site_b', 'C1'),
    Line('T6', 'termination', SITE_B_TARGET),
)


def expected_lines(second_site, local_test='yes'):
    """Lines of the matrix: the box stays where it is, unless more was asked for.

    `local_test` adds the line measured from the local network; a campaign recorded
    before this answer existed had it.
    """
    skipped = {'lan'} if local_test == 'no' else set()
    if second_site == 'no':
        skipped |= {'site_b'}
    return tuple(line for line in LINES if line.position not in skipped
                 and (second_site != 'no' or line.target != SITE_B_TARGET))


def ramp_base(subscribed_mbps):
    return min(subscribed_mbps, MAX_BITRATE_MBPS)


def ramp_steps(base_mbps):
    return tuple(Step(percent, base_mbps * percent * _KBPS_PER_PERCENT, duration)
                 for percent, duration in _RAMP)


def estimated_seconds(line_ids):
    # No line at all: only the TCP test left over from T2 is run.
    tcp = TCP_TOTAL_SECONDS if TCP_AFTER_LINE in line_ids or not line_ids else 0
    return LINE_SECONDS * len(line_ids) + tcp


def crosses_daily_reboot(start, seconds):
    """Whether the daily reboot of the installed machines falls inside the run (local time)."""
    reboot = start.replace(hour=DAILY_REBOOT_HOUR, minute=0, second=0, microsecond=0)
    if reboot <= start:
        reboot += timedelta(days=1)
    return start + timedelta(seconds=seconds) >= reboot
