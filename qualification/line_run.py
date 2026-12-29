# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""One line of the matrix: server, checks, idle MTR, then the ramp with a loaded MTR."""
import subprocess
from functools import partial

from core.validation import PortRange
from measure import loaded_mtr
from measure.iperf_ports import PortsUnavailable
from qualification import measures, model, plan, preflight, retarget

PROBE = plan.Step(percent=0, kbps=1000, duration=1)
SINGLE_PORT_RETRIES = 3
RETRY_PAUSE_SECONDS = 3


class LineFailure(Exception):
    def __init__(self, message_key):
        super().__init__(message_key)
        self.message_key = message_key


class LocalProblem(LineFailure):
    """The problem is on this side: the following lines would suffer from it too."""

    def __init__(self):
        super().__init__('srv.qualif_local_problem')


class Stopped(Exception):
    pass


_FAILURES = (measures.MeasureError, subprocess.TimeoutExpired, OSError)


def _error(error):
    if isinstance(error, PortsUnavailable):
        return {'message_key': error.message_key, 'ports': error.ports}
    if isinstance(error, LineFailure):
        return {'message_key': error.message_key}
    return {'message_key': 'srv.qualif_step_failed', 'detail': str(error)}


def _new_attempt(snapshot, connection):
    return {'status': 'running', 'connection': connection, 'started_at': measures.now(), 'ended_at': None,
            'server': None, 'interface_before': snapshot, 'interface_after': None,
            'path_mtu': None, 'reference_ping': None, 'mtr': {'idle': None, 'load': None, 'load_download': None},
            'steps': [], 'error': None}


class LineRun:
    def __init__(self, session, line_id):
        self.session, self.id = session, line_id
        self.line = model.line(session.campaign, line_id)
        number = len(self.line['attempts']) + 1
        context = session.campaign['context']
        stem = '_'.join([f'{line_id}-a{number}', context['circuit_ref'],
                         plan.SITE_OF_POSITION[session.position], self.line['target']])
        self.recorder = measures.Recorder(session.job, stem, session.write_raw,
                                          session.env.sleep, session.progress.interval)
        connection = session.campaign['positions'][session.position]['connection']
        self.attempt = _new_attempt(preflight.interface_snapshot(), connection)
        # What was aimed at: the line may be given another server afterwards.
        aimed = retarget.host(session.campaign, self.line, session.catalog)
        self.attempt = {**self.attempt, 'target_host': aimed}
        session.apply(model.add_attempt, line_id, self.attempt)

    def put(self, **changes):
        """Write what has just been measured."""
        self.attempt = {**self.attempt, **changes}
        self.session.apply(model.put_attempt, self.id, self.attempt)

    def check_stop(self):
        if self.session.job.stopped:
            raise Stopped

    def run(self):
        """Final status of the line; 'blocked' when the position cannot go on."""
        status, error = 'interrupted', None
        try:
            self._measure()
            status = 'done'
        except Stopped:
            pass
        except PortsUnavailable as failure:
            error = _error(failure)
        except (LineFailure, *_FAILURES) as failure:
            status, error = 'failed', _error(failure)
            blocked = isinstance(failure, LocalProblem)
            if blocked:
                self._close(status, error)
                return 'blocked'
        if self.session.job.stopped:
            status, error = 'interrupted', None
        self._close(status, error)
        return status

    def _close(self, status, error):
        after = preflight.interface_snapshot()
        if preflight.errors_increased(self.attempt['interface_before'], after):
            self.session.event('interface_errors_increased', line=self.id)
        self.put(status=status, error=error, interface_after=after, ended_at=measures.now())
        if status != 'done':
            self.session.event(f'line_{status}', line=self.id)

    def _measure(self):
        ip, ports = self._choose_server()
        self._check(ip)
        self.session.progress.publish(phase='mtr_idle', percent=None)
        self._idle_mtr(ip)
        for direction in plan.DIRECTIONS:
            self._ramp(ip, ports, direction)
        if len(model.unmeasured_steps(self.attempt)) == len(self.attempt['steps']):
            raise LineFailure('srv.qualif_no_step_measured')

    # Server -----------------------------------------------------------------------------

    def _endpoints(self):
        """(host, ports, is fallback) of the servers this line may use."""
        context = self.session.campaign['context']
        if self.line['target'] == plan.SITE_B_TARGET:
            server = context['site_b_server']
            return [(server['host'], PortRange(server['port'], server['port']), False)]
        target = self.session.catalog.get(
            retarget.target_id(self.session.campaign, self.line))
        if target is None:
            raise LineFailure('srv.qualif_targets_invalid')
        fallback = target.fallback
        spare = [(fallback.host, fallback.ports, True)] if fallback else []
        return [(target.host, target.ports, False), *spare]

    def _probe(self, host, ports):
        """Resolve the name and check that the server accepts a short UDP test."""
        ip = self.session.env.resolve(host)
        if ip is None:
            raise LineFailure('srv.dns_failed')
        result = self._with_retries(ports, partial(
            measures.udp_step, self.recorder, ip, ports, PROBE, self.session.progress.tick))
        if result is None:
            raise Stopped
        return ip, result['opening_attempts']

    def _choose_server(self):
        self.session.progress.publish(line=self.id, phase='server', percent=None)
        endpoints = self._endpoints()
        for index, (host, ports, fallback) in enumerate(endpoints, 1):
            self.check_stop()
            try:
                ip, openings = self._probe(host, ports)
            except (PortsUnavailable, LineFailure, *_FAILURES):
                if index == len(endpoints):
                    raise
                continue
            if fallback:
                self.session.event('fallback_server', line=self.id, host=host)
            retried = {'opening_attempts': openings} if openings > 1 else {}
            self.put(server={'host': host, 'ip': ip, 'fallback': fallback, **retried})
            return ip, ports

    def _with_retries(self, ports, action):
        """A server with one port has no other one to try: wait for it to be free."""
        retries = SINGLE_PORT_RETRIES if ports.first == ports.last else 0
        for _ in range(retries):
            try:
                return action()
            except PortsUnavailable:
                for _ in range(RETRY_PAUSE_SECONDS):
                    self.check_stop()
                    self.session.env.sleep(1)
        return action()

    # Checks and MTR ---------------------------------------------------------------------

    def _check(self, ip):
        self.check_stop()
        self.session.progress.publish(phase='preflight', percent=None,
                                      server=self.attempt['server']['host'])
        self.put(path_mtu=preflight.path_mtu(self.recorder, ip))
        self.check_stop()
        self.put(reference_ping=preflight.reference_ping(self.recorder, ip,
                                                         self.session.progress.tick))
        self.check_stop()
        if preflight.errors_increased(self.attempt['interface_before'],
                                      preflight.interface_snapshot()):
            self.session.event('local_problem', line=self.id, reason='errors_increasing')
            self.session.block('errors_increasing')
            raise LocalProblem

    def _store_mtr(self, kind, result, killed=False):
        """`killed`: the code ended this MTR itself, its error says nothing of the path."""
        if 'error' in result and not killed and not self.session.job.stopped:
            self.session.event('mtr_failed', line=self.id, kind=kind)
        self.put(mtr={**self.attempt['mtr'], kind: result})

    def _idle_mtr(self, ip):
        trace = measures.start_mtr(self.session.job, ip, plan.IDLE_MTR_CYCLES,
                                   partial(self.session.progress.mtr, 'idle'))
        result = measures.finish_mtr(self.recorder, trace, 'mtr-idle', plan.IDLE_MTR_CYCLES,
                                     self.session.progress.tick)
        self.check_stop()
        self._store_mtr('idle', result)

    # Ramp -------------------------------------------------------------------------------

    def _rate_mbps(self):
        context = self.session.campaign['context']
        if self.session.position == 'site_b':
            return context['site_b_mbps']
        if self.line['target'] == plan.SITE_B_TARGET:
            return min(context['subscribed_mbps'], context['site_b_mbps'])
        return context['subscribed_mbps']

    def _ramp(self, ip, ports, direction):
        """The steps of one direction, with their own loaded MTR."""
        self.check_stop()
        kind = 'load_download' if direction == 'download' else 'load'
        label = 'mtr-' + kind.replace('_download', '-down')

        def finish(trace):
            return measures.finish_mtr(self.recorder, trace, label, plan.LOAD_MTR_CYCLES)

        def store(result, covers, killed):
            self._store_mtr(kind, {**result, 'covers_ramp': covers}, killed)

        with loaded_mtr.alongside(
                self.session.env.jobs, self.session.job.sid, 'mtr',
                lambda job: measures.start_mtr(job, ip, plan.LOAD_MTR_CYCLES,
                                               partial(self.session.progress.mtr, kind)),
                finish, store):
            self._steps(ip, ports, direction)
            # Nothing is sent any more: only the end of the loaded MTR is awaited.
            self.session.progress.publish(closing=True, duration=None)

    def _steps(self, ip, ports, direction):
        for step in plan.ramp_steps(plan.ramp_base(self._rate_mbps())):
            self.check_stop()
            self.session.progress.publish(
                phase='ramp' if direction == 'upload' else 'ramp_download',
                percent=step.percent, mbps=step.kbps / 1000, duration=step.duration,
                step_elapsed=0)
            self._step(ip, ports, step, direction)

    def _step(self, ip, ports, step, direction):
        started = measures.now()
        try:
            result = self._with_retries(ports, partial(
                measures.udp_step, self.recorder, ip, ports, step,
                self.session.progress.tick, direction))
        except measures.OpeningFailed as failure:
            self._not_measured(ip, step, direction, started, failure)
            return
        if result is None:
            raise Stopped
        self.put(steps=[*self.attempt['steps'], self._judge_port(result)])

    def _not_measured(self, ip, step, direction, started, failure):
        """Keep the step as unknown; go on only while the target can still be reached."""
        result = measures.unmeasured_step(step, direction, started, failure)
        self.put(steps=[*self.attempt['steps'], result])
        self.session.event('step_not_measured', line=self.id, direction=direction,
                           mbps=result['requested_mbps'])
        self.check_stop()
        # A target that never answered ping cannot be judged by it.
        if not (self.attempt['reference_ping'] or {}).get('packets_received'):
            return
        replies = preflight.reachable(self.recorder, ip)
        self.check_stop()
        if not replies:
            raise LineFailure('srv.qualif_target_lost')

    def _judge_port(self, result):
        """A step above what the port can carry proves nothing."""
        speed = self.attempt['interface_before']['speed_mbps']
        if speed is None or result['requested_mbps'] <= preflight.usable_port_mbps(speed):
            return result
        reasons = [*result['inconclusive_reasons'], 'port_limit']
        return {**result, 'inconclusive': True, 'inconclusive_reasons': reasons}
