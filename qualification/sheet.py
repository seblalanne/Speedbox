# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Context sheet of a campaign, in plain text with French and English labels."""
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from qualification import model, plan

PARIS = 'Europe/Paris'
_FORMAT = '%Y-%m-%d %H:%M:%S'
CONTEXT_LABELS = (
    ('circuit_ref', 'Référence du circuit / Circuit reference'),
    ('product', 'Produit / Product'),
    ('subscribed_mbps', 'Débit souscrit (Mbit/s) / Subscribed rate'),
    ('second_site', 'Second site / Second site'),
    ('local_test', 'Mesure depuis le réseau local / Measured from the LAN'),
    ('site_b_mbps', 'Débit souscrit site B / Site B subscribed rate'),
    ('production_traffic', 'Trafic de production / Production traffic'),
    ('service_type', 'Type de service / Service type'),
    ('symptom', 'Symptôme / Symptom'),
    ('public_ip', 'IP publique (saisie, à vérifier) / Public IP (typed, to check)'),
    ('router_model', 'Routeur client / Customer router'),
    ('business_description', 'Description du problème / Problem description'),
    ('wiring_description', 'Raccordement / Wiring'),
    ('distinct_paths', 'Chemins distincts déclarés / Distinct paths declared'),
)


def both_times(iso):
    """A stored time in UTC and in Paris time."""
    try:
        moment = datetime.fromisoformat(iso).astimezone(UTC)
    except (TypeError, ValueError):
        return '-'
    utc = f'{moment.strftime(_FORMAT)} UTC'
    try:
        local = moment.astimezone(ZoneInfo(PARIS)).strftime(_FORMAT)
    except ZoneInfoNotFoundError:
        return f'{utc} / {PARIS}: -'
    return f'{utc} / {local} {PARIS}'


def _value(value):
    if value in (None, ''):
        return '-'
    return str(value).replace('\n', '\n    ')


_GAP_TEXTS = {
    'not_proposed': '{line}: not proposed (no iperf3 server on the other site)',
    'status': '{line}: {detail}',
    'mtr': '{line}: MTR {detail} missing',
    'steps': '{line}: UDP step not measured',
    'tcp': '{line}: TCP test missing',
}


def _gap(line_id, reason, detail=None):
    return {'line': line_id, 'reason': reason, 'detail': detail}


def _line_gaps(line_id, line):
    if line is None:
        return [_gap(line_id, 'not_proposed')]
    if line['status'] != 'done':
        return [_gap(line_id, 'status', line['status'])]
    attempt = model.counted_attempt(line)
    steps = [_gap(line_id, 'steps')] if model.unmeasured_steps(attempt) else []
    return steps + [_gap(line_id, 'mtr', kind) for kind in model.missing_traces(attempt)]


def gap_items(campaign):
    """What keeps the dossier from being complete."""
    lines = {line['id']: line for line in campaign['lines']}
    context = campaign['context']
    expected = plan.expected_lines(context.get('second_site'), context.get('local_test'))
    found = [gap for line in expected for gap in _line_gaps(line.id, lines.get(line.id))]
    if model.tcp_pending(campaign):
        found.append(_gap(plan.TCP_AFTER_LINE, 'tcp'))
    return found


def gaps(campaign):
    return [_GAP_TEXTS[gap['reason']].format(**gap) for gap in gap_items(campaign)]


def _period(campaign):
    attempts = [a for line in campaign['lines'] for a in line['attempts']]
    starts = [a['started_at'] for a in attempts]
    ends = [a['ended_at'] for a in attempts if a['ended_at']]
    return min(starts, default=None), max(ends, default=None)


def _context_section(campaign):
    # A campaign recorded before this question measured from the local network.
    context = {'local_test': 'yes', **campaign['context']}
    return [f'{label}: {_value(context.get(key))}' for key, label in CONTEXT_LABELS]


def _machine_section(campaign):
    rows = [f'{name}: {_value(value)}' for name, value in campaign['versions'].items()]
    for name, position in campaign['positions'].items():
        rows.append(f'Position {name} ({position["site"]}): {position["connection"]}')
        for check in position['preflights']:
            link = check['interface']
            rows.append(
                f'  {both_times(check["at"])}: interface {_value(link["name"])}, '
                f'{_value(link["speed_mbps"])} Mbit/s, duplex {_value(link["duplex"])}, '
                f'counters {link["counters"]}')
            rows.append(f'  warnings: {check["warnings"]}; blockers: {check["blockers"]}; '
                        f'alerts: {[alert["code"] for alert in check["alerts"]]}')
    return rows


_WAYS = {'upload': 'montant / upload', 'download': 'descendant / download'}


def _way(item):
    """Figures recorded before the download was added are uploads."""
    return _WAYS[item.get('direction', 'upload')]


def _openings(step):
    """Said only when the step did not open at once."""
    tried = step.get('opening_attempts', 1)
    error = f', error: {_value(step["error"])}' if step.get('error') else ''
    return (f', openings {tried}' if tried > 1 else '') + error


def _step_row(step):
    notes = ', '.join(step['inconclusive_reasons'])
    return (f'    {_way(step)} {step["requested_mbps"]} Mbit/s: sent {_value(step["sent_mbps"])}, '
            f'received {_value(step["received_mbps"])}, '
            f'loss {_value(step["lost_percent"])} %, '
            f'jitter {_value(step["jitter_ms"])} ms, port {step["port"]}, '
            f'busy ports {step["busy_ports"]}' + _openings(step)
            + (f', INCONCLUSIVE ({notes})' if notes else ''))


def _line_rows(line):
    attempt = model.counted_attempt(line)
    head = f'{line["id"]} ({line["position"]} -> {line["target"]}): {line["status"]}'
    if attempt is None:
        return [head]
    server = attempt['server'] or {}
    ping = attempt['reference_ping'] or {}
    return [
        head,
        f'  Branchement / Connection: {_value(attempt.get("connection"))}',
        f'  Server: {_value(server.get("host"))} ({_value(server.get("ip"))})'
        + (' [fallback]' if server.get('fallback') else '') + _openings(server),
        f'  Start: {both_times(attempt["started_at"])}',
        f'  End: {both_times(attempt["ended_at"])}',
        (f'  MTU: {_value(attempt["path_mtu"])}; ping avg {_value(ping.get("rtt_avg"))} ms, '
         f'mdev {_value(ping.get("rtt_mdev"))} ms, loss {_value(ping.get("loss_percent"))} %'),
        f'  Error: {_value(attempt["error"])}',
        *map(_step_row, attempt['steps']),
    ]


def _tcp_section(campaign):
    tcp = campaign['tcp']
    if not tcp:
        return ['-']
    rows = [f'x{test["sessions"]} {_way(test)}: received {_value(test["received_mbps"])} Mbit/s, '
            f'retransmits {_value(test["retransmits"])}, port {test["port"]}'
            for test in tcp['tests']]
    notes = [f'{key}: {tcp[key]}' for key in ('skipped', 'error') if key in tcp]
    return [f'After {tcp["line"]}', *rows, *notes]


def _summary_section(campaign, generated_at):
    start, end = _period(campaign)
    missing = gaps(campaign)
    return [
        f'Générée le / Generated: {both_times(generated_at)}',
        f'Début / Start: {both_times(start)}',
        f'Fin / End: {both_times(end)}',
        f'Mentions / Flags: {campaign["flags"]}',
        f'Confiance abaissée / Confidence reducers: {campaign["confidence_reducers"]}',
        f'Dossier INCOMPLET / INCOMPLETE: {len(missing)}' if missing else
        'Dossier complet / Complete',
        *[f'  - {item}' for item in missing],
    ]


def render(campaign, generated_at):
    events = [f'{both_times(e["at"])}: ' + ' '.join(
        str(value) for key, value in e.items() if key != 'at') for e in campaign['events']]
    sections = (
        ('Fiche de contexte / Context sheet', _summary_section(campaign, generated_at)),
        ('Questionnaire', _context_section(campaign)),
        ('Machine', _machine_section(campaign)),
        ('Mesures / Lines', [row for line in campaign['lines']
                             for row in _line_rows(model.line(campaign, line['id']))]),
        ('TCP', _tcp_section(campaign)),
        ('Événements / Events', events or ['-']),
    )
    return ''.join(f'== {title} ==\n' + '\n'.join(rows) + '\n\n' for title, rows in sections)
