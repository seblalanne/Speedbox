# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""The lines run from one position, and the campaign they are written into."""
import subprocess
from itertools import product

from measure.iperf_ports import PortsUnavailable
from qualification import measures, model, plan, preflight, retarget
from qualification.line_run import LineRun


class Session:
    def __init__(self, env, job, catalog, campaign, position, progress):
        self.env, self.job, self.catalog = env, job, catalog
        self.campaign, self.position, self.progress = campaign, position, progress
        self.stop_reason = None

    def save(self, campaign):
        self.env.store.save(campaign)
        self.campaign = campaign

    def apply(self, update, *args, **kwargs):
        self.save(update(self.campaign, *args, **kwargs))

    def event(self, code, **details):
        self.apply(model.add_event, measures.now(), code, **details)

    def write_raw(self, name, content):
        return self.env.store.write_raw(self.campaign['id'], name, content)

    def block(self, reason):
        """Add what stopped the position to its latest checks."""
        position = self.campaign['positions'][self.position]
        check = position['preflights'][-1]
        blocked = {**check, 'blockers': [*check['blockers'], reason]}
        updated = {**position, 'preflights': [*position['preflights'][:-1], blocked]}
        positions = {**self.campaign['positions'], self.position: updated}
        self.save({**self.campaign, 'positions': positions})

    def _tcp_left_over(self, line_ids):
        """T2 is measured but its TCP test is not, and T2 is not about to run again."""
        return (self.position == model.line(self.campaign, plan.TCP_AFTER_LINE)['position']
                and plan.TCP_AFTER_LINE not in line_ids and model.tcp_pending(self.campaign))

    def run(self, line_ids):
        if not self._prepare():
            return
        if self._tcp_left_over(line_ids):
            self._tcp(plan.TCP_AFTER_LINE)
        for line_id in line_ids:
            if self.job.stopped:
                return
            status = LineRun(self, line_id).run()
            if status == 'blocked':
                return
            if status == 'done' and line_id == plan.TCP_AFTER_LINE:
                self._tcp(line_id)

    def _prepare(self):
        """Describe the machine and its link; False when a local problem forbids the ramp."""
        self.progress.publish(phase='machine')
        snapshot = preflight.interface_snapshot()
        versions = preflight.versions(self.job)
        synchronized = preflight.clock_synchronized(self.job)
        if self.job.stopped:
            return False
        alerts = preflight.machine_alerts(snapshot, self.campaign['context']['subscribed_mbps'])
        warnings = preflight.warnings(snapshot)
        warnings += ['iperf3_old'] if preflight.is_old_iperf3(versions['iperf3']) else []
        warnings += ['clock_unsynchronized'] if synchronized is False else []
        check = {'at': measures.now(), 'interface': snapshot, 'warnings': warnings,
                 'blockers': preflight.blockers(snapshot), 'alerts': alerts,
                 'clock_synchronized': synchronized}
        self._record_check(check, versions)
        if any(alert['code'] == 'port' for alert in alerts):
            self.apply(model.add_values, 'flags', ['preliminary'])
        for blocker in check['blockers']:
            self.event('local_problem', reason=blocker)
        return not check['blockers']

    def _record_check(self, check, versions):
        position = self.campaign['positions'][self.position]
        updated = {**position, 'preflights': [*position['preflights'], check]}
        positions = {**self.campaign['positions'], self.position: updated}
        self.save({**self.campaign, 'positions': positions, 'versions': versions})

    def _tcp(self, line_id):
        attempt = model.counted_attempt(model.line(self.campaign, line_id))
        losses = [step['lost_percent'] for step in attempt['steps']]
        reason = 'udp_not_measured' if model.unmeasured_steps(attempt) else 'udp_loss'
        record = {'line': line_id, 'tests': []}
        if any(loss is None or loss > plan.TCP_MAX_UDP_LOSS_PERCENT for loss in losses):
            self.save({**self.campaign, 'tcp': {**record, 'skipped': reason}})
            return
        try:
            self._tcp_tests(record, attempt['server'], line_id)
        except (measures.MeasureError, PortsUnavailable, subprocess.TimeoutExpired,
                OSError) as error:
            self.save({**self.campaign, 'tcp': {**self.campaign['tcp'], 'error': str(error)}})

    def _tcp_tests(self, record, server, line_id):
        context = self.campaign['context']
        target = self.catalog.get(retarget.target_id(self.campaign,
                                                     model.line(self.campaign, line_id)))
        ports = target.fallback.ports if server['fallback'] else target.ports
        stem = f"{line_id}_{context['circuit_ref']}_{plan.SITE_OF_POSITION[self.position]}"
        recorder = measures.Recorder(self.job, stem, self.write_raw, self.env.sleep,
                                     self.progress.interval)
        self.save({**self.campaign, 'tcp': record})
        for direction, sessions in product(plan.DIRECTIONS, plan.TCP_SESSIONS):
            suffix = '_download' if direction == 'download' else ''
            self.progress.publish(line=line_id, phase=f'tcp_x{sessions}{suffix}', percent=None,
                                  server=server['host'], sessions=sessions,
                                  mbps=self.campaign['ramp_base_mbps'],
                                  duration=plan.TCP_SECONDS, step_elapsed=0)
            result = measures.tcp_test(recorder, server['ip'], ports,
                                       self.campaign['ramp_base_mbps'], sessions,
                                       self.progress.tick, direction)
            if result is None:
                return
            tcp = self.campaign['tcp']
            self.save({**self.campaign, 'tcp': {**tcp, 'tests': [*tcp['tests'], result]}})
