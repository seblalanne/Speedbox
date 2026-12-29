# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Life of the single running campaign: start, stop, interrupt and recovery.

The throughput lock is taken by the request that starts and released by the background
task, in a `finally`.
"""
import logging
import threading
from dataclasses import dataclass

from qualification import (
    SPEEDBOX_VERSION,
    context,
    measures,
    model,
    plan,
    retarget,
    targets,
)
from qualification.progress import EVENT, Progress, idle
from qualification.session import Session

JOB_SID = 'qualification'
INTERRUPT_TIMEOUT_SECONDS = 15
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Env:
    """What the application lends to a campaign."""
    jobs: object
    lock: object
    store: object
    emit: object
    sleep: object
    spawn: object
    resolve: object
    config_dir: object


class QualificationError(Exception):
    def __init__(self, message_key, status, **params):
        super().__init__(message_key)
        self.message_key, self.status, self.params = message_key, status, params


def _invalid(field):
    return QualificationError('srv.qualif_invalid_field', 400, field=field)


def _lacks_a_measure(attempt):
    return bool(model.missing_traces(attempt) or model.unmeasured_steps(attempt))


def _lines_to_run(campaign, position, connection, chosen):
    """Lines of the position still to be run, limited to `chosen` when it is given."""
    if position not in plan.POSITIONS:
        raise _invalid('position')
    if connection not in plan.CONNECTIONS:
        raise _invalid('connection')
    here = [line for line in campaign['lines'] if line['position'] == position]
    if chosen is not None:
        known = [line['id'] for line in here]
        if not isinstance(chosen, list) or any(item not in known for item in chosen):
            raise _invalid('lines')
        here = [line for line in here if line['id'] in chosen]
    # A line already measured runs again only when it is asked for and lacks a measure.
    pending = [line['id'] for line in here if line['status'] != 'done'
               or (chosen is not None and _lacks_a_measure(model.counted_attempt(line)))]
    tcp_due = (model.tcp_pending(campaign)
               and position == model.line(campaign, plan.TCP_AFTER_LINE)['position'])
    if not pending and not tcp_due:
        raise QualificationError('srv.qualif_nothing_to_run', 409)
    return pending


def _started(campaign, position, connection):
    previous = campaign['positions'].get(position, {'preflights': []})
    entry = {**previous, 'connection': connection, 'site': plan.SITE_OF_POSITION[position]}
    positions = {**campaign['positions'], position: entry}
    started = {**campaign, 'status': 'running', 'positions': positions}
    if connection == 'direct':
        return started
    return model.add_values(started, 'confidence_reducers',
                            [f'connection_{position}_{connection}'])


class Runner:
    def __init__(self, env):
        self.env = env
        self._session = None
        self._done = threading.Event()

    def running_id(self):
        return None if self._session is None else self._session.campaign['id']

    def progress_of(self, campaign_id):
        if campaign_id != self.running_id():
            return None
        return self._session.progress.snapshot()

    def load(self, campaign_id):
        campaign = self.env.store.load(campaign_id)
        if campaign is None:
            raise QualificationError('srv.qualif_not_found', 404)
        return campaign

    def create(self, data):
        catalog = targets.load_catalog(self.env.config_dir())
        answers = context.parse_context(data, catalog)
        campaign = model.new_campaign(answers, {'speedbox': SPEEDBOX_VERSION}, measures.now())
        return self.env.store.create(campaign)

    def delete(self, campaign_id):
        self.load(campaign_id)
        if campaign_id == self.running_id():
            raise QualificationError('srv.campaign_running', 409)
        self.env.store.delete(campaign_id)

    def retarget(self, campaign_id, line_id, target_id):
        """Give a line that is not measured another server; return the campaign."""
        campaign = self.load(campaign_id)
        if campaign_id == self.running_id():
            raise QualificationError('srv.campaign_running', 409)
        line = next((item for item in campaign['lines'] if item['id'] == line_id), None)
        if line is None or line['target'] == plan.SITE_B_TARGET:
            raise _invalid('lines')
        if line['status'] == 'done':
            raise QualificationError('srv.qualif_line_done', 409)
        catalog = targets.load_catalog(self.env.config_dir())
        chosen = next((target for target in retarget.allowed(campaign, line_id, catalog)
                       if target.id == target_id), None)
        if chosen is None:
            raise _invalid('targets')
        changed = model.update_line(campaign, line_id, server_id=chosen.id)
        changed = model.add_event(changed, measures.now(), 'target_changed', line=line_id,
                                  host=chosen.host)
        # The distinct paths declared were those of the servers first chosen.
        changed = model.add_values(changed, 'confidence_reducers', ['target_changed'])
        self.env.store.save(changed)
        return changed

    def start(self, campaign_id, position, connection, chosen=None):
        """Run the pending lines of a position in the background; return their identifiers."""
        campaign = self.load(campaign_id)
        line_ids = _lines_to_run(campaign, position, connection, chosen)
        catalog = targets.load_catalog(self.env.config_dir())
        if self.env.jobs.has_active() or not self.env.lock.acquire(blocking=False):
            raise QualificationError('srv.test_busy', 409)
        try:
            session = self._open(campaign, position, connection, line_ids, catalog)
            self.env.spawn(self._run, session, line_ids)
        except BaseException:
            self._abort()
            raise
        return line_ids

    def _open(self, campaign, position, connection, line_ids, catalog):
        started = _started(campaign, position, connection)
        self.env.store.save(started)
        progress = Progress(self.env.emit, started['id'], position, line_ids)
        job = self.env.jobs.add(JOB_SID, 'iperf3')
        self._done.clear()
        self._session = Session(self.env, job, catalog, started, position, progress)
        return self._session

    def _abort(self):
        """Undo a start whose background task never ran."""
        try:
            if self._session is not None:
                self._session.save(model.interrupted(self._session.campaign))
        finally:
            self._release()

    def _run(self, session, line_ids):
        try:
            session.run(line_ids)
        except Exception:  # noqa: BLE001 - logged; the lock must be freed
            _LOG.exception('qualification campaign failed')
            session.event('internal_error')
        finally:
            try:
                self._finish(session)
            finally:
                self._release()

    def _finish(self, session):
        campaign = session.campaign
        broken = any(line['status'] == 'running' for line in campaign['lines'])
        if broken:
            campaign = model.interrupted(campaign)
        if session.job.stopped:
            code = (f'interrupted_by_{session.stop_reason}' if session.stop_reason
                    else 'stopped_by_user')
            campaign = model.add_event(campaign, measures.now(), code)
        status = model.final_status(campaign)
        session.save({**campaign, 'status': status})
        self.env.emit(EVENT, idle(campaign['id'], status))

    def _release(self):
        self.env.jobs.stop(JOB_SID)
        if self._session is not None:
            self.env.jobs.remove(self._session.job)
            self._session = None
        self.env.lock.release()
        self._done.set()

    def stop(self, campaign_id=None):
        """Ask the running campaign to stop; False when there is none with that identifier."""
        if self._session is None or campaign_id not in (None, self.running_id()):
            return False
        self.env.jobs.stop(JOB_SID)
        return True

    def interrupt(self, reason, timeout=INTERRUPT_TIMEOUT_SECONDS):
        """Stop cleanly before an action that would break the run; False if still running."""
        if self._session is None:
            return True
        self._session.stop_reason = reason
        self.stop()
        return self._done.wait(timeout)

    def recover(self):
        """At start-up: what was running before the restart is interrupted, never resumed."""
        self.env.store.interrupt_running(measures.now())
