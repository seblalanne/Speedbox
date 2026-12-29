# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Shape of a campaign. Every function returns a new object; nothing is modified."""
from qualification import context as questionnaire
from qualification import plan

SCHEMA_VERSION = 1


def _line(line):
    return {'id': line.id, 'position': line.position, 'target': line.target,
            'status': 'pending', 'attempts': []}


def new_campaign(context, versions, created_at):
    """A draft; the line towards the other site exists only when its server is known."""
    lines = [_line(line) for line in plan.expected_lines(context['second_site'], context['local_test'])
             if line.target != plan.SITE_B_TARGET or context['site_b_server']]
    return {
        'schema_version': SCHEMA_VERSION, 'status': 'draft', 'created_at': created_at,
        'context': context, 'ramp_base_mbps': plan.ramp_base(context['subscribed_mbps']),
        'flags': questionnaire.initial_flags(context),
        'confidence_reducers': questionnaire.confidence_reducers(context),
        'versions': versions, 'positions': {}, 'lines': lines, 'tcp': None, 'events': [],
    }


def line(campaign, line_id):
    return next(item for item in campaign['lines'] if item['id'] == line_id)


def update_line(campaign, line_id, **changes):
    lines = [{**item, **changes} if item['id'] == line_id else item
             for item in campaign['lines']]
    return {**campaign, 'lines': lines}


def counted_attempt(item):
    """The attempt that speaks for a line: the last complete one, else the last one."""
    attempts = item['attempts']
    done = [attempt for attempt in attempts if attempt['status'] == 'done']
    return (done or attempts or [None])[-1]


def _settled(status, attempts):
    """A rerun that did not complete takes nothing away from a line already measured."""
    broken = status in ('interrupted', 'failed')
    return 'done' if broken and any(a['status'] == 'done' for a in attempts) else status


def missing_traces(attempt):
    """Kinds of MTR the attempt does not have."""
    return [kind for kind, report in attempt['mtr'].items() if not report or 'error' in report]


def unmeasured_steps(attempt):
    """Steps of the attempt that never opened."""
    return [step for step in attempt['steps']
            if 'not_measured' in step.get('inconclusive_reasons', ())]


def tcp_pending(campaign):
    """Whether the TCP test due after T2 has not run to its end."""
    if not any(item['id'] == plan.TCP_AFTER_LINE and item['status'] == 'done'
               for item in campaign['lines']):
        return False
    tcp = campaign['tcp']
    if not tcp:
        return True
    if 'skipped' in tcp:
        return False
    # Campaigns measured before the download was added stay as complete as they were.
    both = any('direction' in test for test in tcp['tests'])
    expected = len(plan.TCP_SESSIONS) * (len(plan.DIRECTIONS) if both else 1)
    return 'error' in tcp or len(tcp['tests']) < expected


def put_attempt(campaign, line_id, attempt):
    """Replace the latest attempt of a line; the line takes its status."""
    attempts = [*line(campaign, line_id)['attempts'][:-1], attempt]
    status = _settled(attempt['status'], attempts)
    return update_line(campaign, line_id, attempts=attempts, status=status)


def add_attempt(campaign, line_id, attempt):
    attempts = [*line(campaign, line_id)['attempts'], attempt]
    return update_line(campaign, line_id, attempts=attempts, status=attempt['status'])


def add_event(campaign, at, code, **details):
    return {**campaign, 'events': [*campaign['events'], {'at': at, 'code': code, **details}]}


def add_values(campaign, key, values):
    """`flags` or `confidence_reducers`, without duplicates."""
    return {**campaign, key: sorted({*campaign[key], *values})}


def final_status(campaign):
    statuses = {item['status'] for item in campaign['lines']}
    if statuses == {'done'}:
        return 'interrupted' if tcp_pending(campaign) else 'done'
    return 'interrupted' if statuses & {'interrupted', 'failed', 'running'} else 'draft'


def _interrupted(item):
    return {**item, 'status': 'interrupted'} if item['status'] == 'running' else item


def _interrupted_line(item):
    attempts = [_interrupted(a) for a in item['attempts']]
    status = _settled(_interrupted(item)['status'], attempts)
    return {**item, 'attempts': attempts, 'status': status}


def interrupted(campaign):
    """The campaign with everything still marked as running turned into interrupted."""
    lines = [_interrupted_line(item) for item in campaign.get('lines', [])]
    return {**campaign, 'status': 'interrupted', 'lines': lines}
