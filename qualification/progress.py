# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Where a running campaign is, for the browsers."""
import time

from qualification import plan

EVENT = 'qualification_state'
INTERVAL_EVENT = 'qualification_interval'
MTR_EVENT = 'qualification_mtr'
# What the current command asks for; unknown outside a measure.
_DETAILS = {'mbps': None, 'duration': None, 'sessions': None, 'step_elapsed': 0,
            'closing': False}


def idle(campaign_id, status):
    return {'id': campaign_id, 'status': status, 'position': None, 'line': None,
            'phase': None, 'percent': None, 'elapsed_s': 0, 'remaining_s': 0,
            'server': None, **_DETAILS}


class Progress:
    """Broadcasts the state at each change and remembers the latest one."""

    def __init__(self, emit, campaign_id, position, line_ids):
        self._emit = emit
        self._planned = plan.estimated_seconds(line_ids)
        self._started = time.monotonic()
        self._line_started = self._started
        self.current = {**idle(campaign_id, 'running'), 'position': position,
                        'remaining_s': self._planned}
        # Replaced, never changed in place: they are read from other greenlets.
        self._intervals, self._mtr = (), None

    def publish(self, **changes):
        now = time.monotonic()
        line = changes.get('line', self.current['line'])
        if line != self.current['line']:
            self._line_started = now
        if self._differs(changes, 'line', 'phase'):
            self._mtr = None
        if self._differs(changes, 'line', 'phase', 'percent', 'sessions'):
            self._intervals = ()
            changes = {**_DETAILS, **changes}
        self.current = {**self.current, **changes,
                        'elapsed_s': int(now - self._line_started),
                        'remaining_s': max(0, int(self._planned - (now - self._started)))}
        self._emit(EVENT, self.current)

    def _differs(self, changes, *names):
        return any(name in changes and changes[name] != self.current[name] for name in names)

    def tick(self, elapsed):
        """Called each second while a command runs."""
        self.publish(step_elapsed=elapsed)

    def _about(self):
        return {name: self.current[name] for name in ('id', 'line', 'phase', 'percent')}

    def interval(self, value):
        """The rate of one second, as iperf3 measured it."""
        # A second already seen belongs to a new try of the same step.
        if self._intervals and value['second'] <= self._intervals[-1]['second']:
            self._intervals = ()
        self._intervals = (*self._intervals, value)
        self._emit(INTERVAL_EVENT, {**self._about(), **value})

    def mtr(self, kind, message):
        """Where the running MTR is."""
        self._mtr = {**message, 'kind': kind}
        self._emit(MTR_EVENT, {**self._about(), **self._mtr})

    def snapshot(self):
        """The state with what a browser arriving now needs to draw the current step."""
        return {**self.current, 'intervals': list(self._intervals), 'mtr': self._mtr}
