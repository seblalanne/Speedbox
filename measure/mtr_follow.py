# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""One MTR read line by line while it runs, and told as it goes."""
import socket
import time

from measure import hop_lookup, mtr_live
from measure.mtr_tools import mtr_command, mtr_outcome, parse_mtr_hubs

MTR_MAX_HOPS = 20
_LIVE_FIELDS = ('hop', 'hostname', 'ip', 'asn', 'loss', 'loss_class', 'snt', 'last', 'avg',
                'best', 'wrst')
_ERROR_KEYS = {'timeout': 'qtp.mtr_timeout', 'invalid MTR report': 'qtp.mtr_invalid',
               'MTR error': 'qtp.mtr_silent'}


def translatable(result):
    """An MTR result whose `error`, if any, comes with the key that says it on screen."""
    if 'error' not in result:
        return result
    return {**result, 'error_key': _ERROR_KEYS.get(result['error'], 'qtp.mtr_failed')}


def raw_command(host, cycles, grace=None, max_hops=MTR_MAX_HOPS, interval=None):
    command = mtr_command(host, cycles, max_hops, interval, grace=grace)
    # Same options, one line per probe; -z has no effect in this mode.
    return ['mtr', '--raw', *(option for option in command[1:] if option not in ('-j', '-z'))]


class Follower:
    """Reads the lines of one MTR and tells the browser about once a second.

    `job` is the QuickTest: once it is stopped nothing more is told.
    """

    def __init__(self, job, emit, step_num, cycles, rest_avg=None, max_hops=MTR_MAX_HOPS,
                 min_interval=0):
        """`min_interval` seconds at least between two messages of a running MTR."""
        self._job, self._emit = job, emit
        self._max_hops, self._min_interval, self._told_at = max_hops, min_interval, None
        self._message = {'step': step_num, 'cycles': cycles, 'rest_avg': rest_avg}
        self.state = mtr_live.empty()
        self._lookups = hop_lookup.Lookups()
        # The hubs of the report: the last message tells exactly what is recorded.
        self._reported = None

    def _hubs(self, settled, wait=0):
        looked_up = self._lookups.results(wait)
        hubs = parse_mtr_hubs(mtr_live.hubs(self.state, self._max_hops, settled, looked_up))
        return hop_lookup.with_known_owners(hubs)

    def _too_soon(self):
        now = time.monotonic()
        if self._told_at is not None and now - self._told_at < self._min_interval:
            return True
        self._told_at = now
        return False

    def read(self, line):
        line = line.strip()
        # A new round starts: the previous one is as complete as it will be while running.
        if mtr_live.starts_cycle(line) and self.state['cycle']:
            self.tell('running')
        self.state = mtr_live.feed(self.state, line)
        # Asked as soon as an address shows up: the answers are there when mtr ends.
        for address in mtr_live.addresses(self.state):
            self._lookups.want(address)

    def tell(self, status, **failure):
        if self._job.stopped or (status == 'running' and self._too_soon()):
            return
        settled = status != 'running'
        found = self._reported if status == 'done' and self._reported is not None \
            else self._hubs(settled)
        self._emit('quicktest_mtr', {
            **self._message, 'state': status, 'cycle': self.state['cycle'],
            'hops': [{**{key: hub[key] for key in _LIVE_FIELDS}, 'as_name': hub.get('as_name')}
                     for hub in found],
            'samples': mtr_live.samples(self.state, self._max_hops, settled), **failure})

    def report(self, host, stderr, code):
        """The report of the finished MTR, or `error` when it gave none."""
        cycles = self._message['cycles']
        if code != 0 or not self.state['cycle']:
            # No probe at all: mtr_outcome words the failure as for a JSON report.
            return mtr_outcome('', stderr, code, cycles)
        self._reported = self._hubs(settled=True, wait=hop_lookup.WAIT_SECONDS)
        return {'src': socket.gethostname(), 'dst': host, 'cycles': cycles,
                'hubs': self._reported}

    def conclude(self, result):
        """Tell the end of the MTR and hand over its result, error key included."""
        result = translatable(result)
        if 'error' in result:
            self.tell('failed', error=result['error'], error_key=result['error_key'])
        else:
            self.tell('done')
        return result
