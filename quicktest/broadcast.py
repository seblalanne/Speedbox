# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""The running QuickTest, told to every browser and replayed to one that arrives later.

Only what is needed to draw the screen again is kept: every step, and the countdown, port
change and rate of each second of the current one.
"""
_CURRENT_STEP_ONLY = ('quicktest_countdown', 'quicktest_interval', 'quicktest_port_retry',
                      'quicktest_mtr')
# Each of these says everything: only the latest is kept.
_LAST_ONLY = ('quicktest_countdown', 'quicktest_mtr')
_STEP = 'quicktest_step'


def _record(events, name, payload):
    if name == _STEP:
        events = tuple(e for e in events if e[0] not in _CURRENT_STEP_ONLY)
    elif name in _LAST_ONLY:
        events = tuple(e for e in events if e[0] != name)
    return (*events, (name, payload))


class QuickTestBroadcast:
    """`send(name, payload)` reaches every browser."""

    def __init__(self, send):
        self._send = send
        self._events = ()
        self.running = False

    def begin(self):
        self._events, self.running = (), True

    def emit(self, name, payload):
        self._events = _record(self._events, name, payload)
        self._send(name, payload)

    def end(self):
        self._events, self.running = (), False

    def state(self):
        return {'running': self.running, 'events': [list(event) for event in self._events]}
