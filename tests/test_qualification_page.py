"""Lot 5, step 8: the qualification page, its texts and what it sends to the API."""
import json
import re

import pytest
from pages import ROOT, expanded, needs_node, run_page
from test_templates_xss import EVIL, assert_escaped

PAGE = 'qualification.html'
API = '/api/qualification'
CID = '20261222T141205Z-a3f1'
TARGETS = {'success': True, 'alerts': [], 'defaults': {'C1': 'a', 'C2': 'b', 'C3': 'c'},
           'targets': [{'id': i, 'host': f'{i}.test', 'ports': '5200', 'verified_on': None,
                        'fallback': None} for i in 'abc']}


def step(**changes):
    return {'percent': 10, 'requested_mbps': 100, 'sent_mbps': 99.9, 'received_mbps': 99.8,
            'lost_percent': 0, 'jitter_ms': 0.04, 'port': 5200, 'busy_ports': [],
            'inconclusive': False, 'inconclusive_reasons': [], **changes}


def attempt(**changes):
    return {'status': 'done', 'started_at': '2026-12-23T10:00:00+00:00',
            'ended_at': '2026-12-23T10:05:00+00:00', 'error': None, 'path_mtu': 1500,
            'server': {'host': 'a.test', 'ip': '192.0.2.1', 'fallback': False},
            'reference_ping': {'rtt_avg': 2, 'loss_percent': 0},
            'mtr': {'idle': None, 'load': None}, 'steps': [step()], **changes}


def line(identifier, position, status='pending', attempts=()):
    return {'id': identifier, 'position': position, 'target': 'C1', 'status': status,
            'attempts': list(attempts)}


def campaign(status='draft', lines=None, **changes):
    context = {'circuit_ref': 'REF-1', 'subscribed_mbps': 100, 'public_ip': '',
               'product': '', 'router_model': '', 'business_description': '',
               'wiring_description': '', 'site_b_server': None, 'distinct_paths': True,
               'production_traffic': 'no', 'service_type': 'ip', 'symptom': 'permanent',
               'second_site': 'yes'}
    return {'id': CID, 'status': status, 'created_at': '2026-12-23T09:00:00+00:00',
            'context': context, 'ramp_base_mbps': 100, 'flags': [], 'versions': {},
            'positions': {}, 'events': [], 'tcp': None,
            'lines': lines or [line('T1', 'lan'), line('T2', 'termination'),
                               line('T3', 'termination'), line('T5', 'site_b')], **changes}


def detail(data, running=False, progress=None):
    return {'success': True, 'campaign': data, 'running': running, 'progress': progress}


def responses(data=None, listed=(), **extra):
    found = {API: {'success': True, 'campaigns': list(listed), 'running': None},
             f'{API}/targets': TARGETS, **extra}
    if data:
        found[f'{API}/{CID}'] = detail(data)
    return found


def page(driver='', probe='', **options):
    options.setdefault('responses', responses())
    return run_page(PAGE, driver, probe=probe, **options)


def written(driver='', **options):
    return ''.join(page(driver, **options)['written'])


def posted(result, url):
    return [json.loads(r['body'] or '{}') for r in result['probe']
            if r['method'] == 'POST' and r['url'] == url]


def test_the_page_is_served(app):
    response = app.app.test_client().get('/qualification')

    assert response.status_code == 200
    assert b'view-list' in response.data and b'i18n_qualification.js' in response.data


def test_the_test_tab_leads_to_the_page():
    assert 'href="/qualification"' in expanded('speedtest.html')
    assert '/qualification' in expanded('base.html')


def test_the_help_warns_that_there_is_no_authentication():
    markup = expanded(PAGE)

    assert 'data-i18n="qualif.help_no_auth"' in markup


def test_no_third_party_resource_is_loaded():
    markup = expanded(PAGE) + expanded('base.html')

    assert not re.search(r'<(script|link|img)[^>]+(src|href)="https?:', markup)


def translations(prefixes):
    probe = ('[["fr", "en"].map(lang => Object.entries(TRANSLATIONS[lang])'
             f'.filter(([k]) => {json.dumps(prefixes)}.some(p => k.startsWith(p))))]')
    return [dict(entries) for entries in run_page('index.html', probe=probe)['probe'][0]]


@needs_node
def test_every_server_message_is_translated():
    sources = [*(ROOT / 'qualification').glob('*.py'), *(ROOT / 'measure').glob('*.py')]
    keys = {k for p in sources for k in re.findall(r"'(srv\.\w+)'", p.read_text())}

    french, english = translations(['srv.'])

    assert keys - set(french) == set()
    assert keys - set(english) == set()


@needs_node
@pytest.mark.parametrize('family, values', [
    ('status_', ['draft', 'running', 'interrupted', 'done', 'failed', 'pending']),
    ('position_', ['lan', 'termination', 'site_b']),
    ('connection_', ['direct', 'behind_equipment', 'unknown']),
    ('phase_', ['machine', 'server', 'preflight', 'mtr_idle', 'ramp', 'tcp_x1', 'tcp_x10']),
    ('warning_', ['interface_unknown', 'duplex_unknown', 'interface_errors_present',
                  'iperf3_old', 'clock_unsynchronized', 'daily_reboot']),
    ('blocker_', ['wifi', 'duplex_not_full', 'errors_increasing']),
    ('alert_', ['software_cap', 'port', 'raspberry_pi']),
    ('flag_', ['preliminary', 'capped', 'localization_not_established']),
    ('gap_', ['status', 'mtr', 'tcp', 'not_proposed']),
    ('reason_', ['machine_limited', 'no_receiver_report', 'port_limit']),
    ('event_', ['local_problem', 'line_failed', 'line_interrupted', 'mtr_failed',
                'interface_errors_increased', 'fallback_server', 'internal_error',
                'restart_recovery', 'stopped_by_user', 'interrupted_by_reboot',
                'interrupted_by_network']),
    ('field_', ['circuit_ref', 'subscribed_mbps', 'site_b_mbps', 'production_traffic',
                'service_type', 'symptom', 'product', 'router_model', 'business_description',
                'wiring_description', 'public_ip', 'site_b_host', 'site_b_port', 'targets', 'second_site',
                'distinct_paths', 'position', 'connection', 'lines']),
])
def test_every_code_of_the_api_has_a_text(family, values):
    french, english = translations([f'qualif.{family}'])

    for value in values:
        assert f'qualif.{family}{value}' in french and f'qualif.{family}{value}' in english


@needs_node
def test_texts_give_no_uncalibrated_capacity_and_name_no_operator():
    texts = ' '.join(t for found in translations(['qualif.', 'srv.qualif']) for t in found.values())

    assert not re.search(r'\b9[0-9]{2}\s*Mbit', texts)
    assert not re.search(r'ielo|orange|\bfree\b|\bsfr\b|bouygues', texts, re.IGNORECASE)


# List ---------------------------------------------------------------------------------------

def entry(status='done', **changes):
    return {'id': CID, 'status': status, 'created_at': '2026-12-23T09:00:00+00:00',
            'circuit_ref': 'REF-1', **changes}


@needs_node
def test_an_empty_list_says_so():
    assert 'Aucune campagne' in written()


@needs_node
def test_the_list_gives_a_written_status_paris_time_and_a_download():
    out = written(responses=responses(listed=[entry()]))

    assert 'Terminée' in out and '10:00' in out
    assert f'href="{API}/{CID}/archive"' in out


@needs_node
def test_an_interrupted_campaign_is_offered_again():
    out = written(responses=responses(listed=[entry('interrupted')]))

    assert 'Campagne interrompue' in out


@needs_node
def test_a_running_campaign_opens_on_its_progress():
    data = campaign('running')
    found = responses(data, **{API: {'success': True, 'campaigns': [entry('running')],
                                     'running': CID}})

    found[f'{API}/{CID}'] = detail(data, running=True)

    result = page(responses=found, probe='document.getElementById("view-progress").style.display')

    assert result['probe'] == 'block'


@needs_node
@pytest.mark.parametrize('confirm, count', [(True, 1), (False, 0)])
def test_deleting_asks_first(confirm, count):
    result = page(f'deleteCampaign("{CID}")', probe='requests', confirm=confirm)

    assert len([r for r in result['probe'] if r['method'] == 'DELETE']) == count


@needs_node
def test_a_running_campaign_cannot_be_deleted():
    refused = {'success': False, 'message_key': 'srv.campaign_running'}
    found = responses(**{f'DELETE {API}/{CID}': refused})

    result = page(f'deleteCampaign("{CID}")', responses=found,
                  probe='document.getElementById("q-error").textContent')

    assert 'avant de la supprimer' in result['probe']


# Questionnaire ------------------------------------------------------------------------------

def test_no_answer_is_preselected():
    markup = expanded(PAGE)

    for tag in re.findall(r'<input[^>]+type="(?:radio|checkbox)"[^>]*>', markup):
        assert not re.search(r'\schecked\b', tag), tag


ANSWERS = {'circuit_ref': 'REF-1', 'subscribed_choice': '100', 'symptom': 'unknown',
           'production_traffic': 'no', 'service_type': 'ip', 'distinct_paths': True,
           'second_site': 'no'}


def fill(**changes):
    answers = {**ANSWERS, **changes}
    return ''.join(f'setAnswer({json.dumps(k)}, {json.dumps(v)});' for k, v in answers.items())


@needs_node
def test_the_questionnaire_creates_the_campaign():
    created = {'success': True, 'campaign': campaign()}
    found = responses(campaign(), **{f'POST {API}': created})

    result = page(f'newCampaign(); {fill()} submitForm()', probe='requests', responses=found)

    body = posted(result, API)[0]
    assert body['circuit_ref'] == 'REF-1' and body['subscribed_mbps'] == 100
    assert body['symptom'] == 'unknown' and body['distinct_paths'] is True
    assert body['targets'] == {'C1': 'a', 'C2': 'b', 'C3': 'c'}


@needs_node
def test_another_rate_is_sent_as_typed():
    result = page(f'newCampaign(); {fill(subscribed_choice="other", subscribed_other="42")}'
                  'submitForm()', probe='requests')

    assert posted(result, API)[0]['subscribed_mbps'] == 42


@needs_node
@pytest.mark.parametrize('changes, element', [
    ({'circuit_ref': '../x'}, 'err-circuit_ref'), ({'circuit_ref': ''}, 'err-circuit_ref'),
    ({'subscribed_choice': ''}, 'err-subscribed_mbps'), ({'symptom': ''}, 'err-symptom'),
    ({'subscribed_choice': 'other', 'subscribed_other': 'x'}, 'err-subscribed_mbps'),
])
def test_the_first_step_is_checked_before_going_on(changes, element):
    probe = f'[formStep, document.getElementById("{element}").textContent]'

    step_shown, message = page(f'newCampaign(); {fill(**changes)} nextStep()',
                               probe=probe)['probe']

    assert step_shown == 1 and message


@needs_node
def test_a_refusal_of_the_server_names_the_field_and_returns_to_its_step():
    refused = {'success': False, 'message_key': 'srv.qualif_invalid_field',
               'field': 'circuit_ref'}
    found = responses(**{f'POST {API}': refused})

    result = page(f'newCampaign(); {fill()} showStep(3); submitForm()', responses=found,
                  probe='[formStep, document.getElementById("q-error").textContent]')

    assert result['probe'][0] == 1 and 'Référence du circuit' in result['probe'][1]


@needs_node
def test_answers_survive_a_reload_of_the_page():
    result = page('newCampaign()', storage={'speedbox_qualif_draft': json.dumps(ANSWERS)},
                  probe='document.getElementById("q-circuit_ref").value')

    assert result['probe'] == 'REF-1'


@needs_node
def test_a_rate_the_port_cannot_hold_must_be_acknowledged():
    alerting = {**TARGETS, 'alerts': [{'code': 'port', 'speed_mbps': 100}]}
    found = responses(**{f'{API}/targets?subscribed_mbps=100': alerting})

    result = page(f'newCampaign(); {fill()} refreshAlerts(); showStep(3)', responses=found,
                  probe='requests')
    blocked = page(f'newCampaign(); {fill()} refreshAlerts()', responses=found,
                   probe='[needsAcknowledgement(), validateStep(3).acknowledged || ""]')

    assert posted(result, API) == []
    assert blocked['probe'][0] is True and blocked['probe'][1]


# Positions, start, stop ---------------------------------------------------------------------

@needs_node
def test_the_plan_shows_the_positions_and_their_state():
    lines = [line('T1', 'lan', 'done', [attempt()]), line('T2', 'termination'),
             line('T5', 'site_b')]

    out = written(f'openCampaign("{CID}")', responses=responses(campaign(lines=lines)))

    assert 'Terminée' in out and 'À faire' in out
    assert 'Déplacer la machine' in out


@needs_node
def test_launch_is_locked_until_the_connection_is_confirmed():
    probe = 'document.getElementById("q-launch").disabled'
    open_it = f'openCampaign("{CID}").then(() => prepare("termination"))'
    found = responses(campaign())

    assert page(open_it, probe=probe, responses=found)['probe'] is True
    ready = f'{open_it}.then(() => {{ setConnection("direct"); setConfirmed(true); }})'
    assert page(ready, probe=probe, responses=found)['probe'] is False


def launch(**options):
    driver = (f'openCampaign("{CID}").then(() => {{ prepare("termination");'
              'setConnection("behind_equipment"); setConfirmed(true); launchPosition(); })')
    return page(driver, probe='requests', **options)


@needs_node
def test_launching_sends_the_position_and_the_connection():
    started = {'success': True, 'lines': ['T2', 'T3'], 'warnings': [], 'estimated_seconds': 1}
    found = responses(campaign(), **{f'POST {API}/{CID}/start': started})

    result = launch(responses=found)

    assert posted(result, f'{API}/{CID}/start') == [
        {'position': 'termination', 'connection': 'behind_equipment'}]


@needs_node
def test_launching_is_confirmed_because_it_loads_the_link():
    result = launch(responses=responses(campaign()), confirm=False)

    assert posted(result, f'{API}/{CID}/start') == []


@needs_node
def test_an_interrupted_campaign_resumes_by_hand():
    lines = [line('T2', 'termination', 'interrupted', [attempt(status='interrupted')])]
    found = responses(campaign('interrupted', lines))

    result = page(f'openCampaign("{CID}")', responses=found,
                  probe='[requests, document.getElementById("q-confirm-title").textContent,'
                        ' document.getElementById("q-launch").textContent]')

    requests, title, button = result['probe']
    assert not [r for r in requests if r['method'] == 'POST']
    assert title == 'Campagne interrompue' and button == 'Reprendre : Ligne T2'


def running(driver, probe='', **options):
    lines = [line('T2', 'termination', 'running', [attempt(status='running')]),
             line('T3', 'termination')]
    found = responses(campaign('running', lines), **options)
    found[f'{API}/{CID}'] = detail(campaign('running', lines), running=True)
    return page(f'openCampaign("{CID}").then(() => {{ {driver} }})', probe=probe,
                responses=found)


def state(**changes):
    return json.dumps({'id': CID, 'status': 'running', 'position': 'termination', 'line': 'T2',
                       'phase': 'ramp', 'percent': 50, 'elapsed_s': 65, 'remaining_s': 700,
                       **changes})


@needs_node
def test_progress_is_written_in_plain_words():
    result = running(f'fire("qualification_state", {state()})',
                     probe='["q-progress-status", "q-progress-step", "q-progress-time"]'
                           '.map(i => document.getElementById(i).textContent)')

    status, current, time = result['probe']
    assert 'ligne 1 sur 2' in status
    assert 'T2' in current and '50 %' in current
    assert '1 min 05' in time and '12 min' in time


@needs_node
def test_only_a_change_of_line_or_step_is_announced():
    driver = (f'fire("qualification_state", {state()});'
              'document.getElementById("sr-status").textContent = "";'
              f'fire("qualification_state", {state(elapsed_s=66)})')

    result = running(driver, probe='document.getElementById("sr-status").textContent')

    assert result['probe'] == ''


@needs_node
def test_a_lost_connection_is_shown_then_the_state_read_again():
    probe = 'document.getElementById("q-offline").style.display'

    assert running('fire("disconnect")', probe=probe)['probe'] == 'block'
    again = running('fire("disconnect"); fire("connect")', probe='requests')['probe']
    assert len([r for r in again if r['url'] == f'{API}/{CID}']) >= 2


@needs_node
def test_stop_is_confirmed_and_sent():
    result = running('stopCampaign()', probe='[requests, confirms]')

    requests, confirms = result['probe']
    assert any(r['url'] == f'{API}/{CID}/stop' for r in requests)
    assert 'à refaire' in confirms[-1]


@needs_node
def test_a_blocked_position_states_the_cause_and_offers_the_checks_again():
    check = {'blockers': ['wifi'], 'warnings': ['iperf3_old'], 'alerts': [],
             'interface': {'name': 'wlan0', 'speed_mbps': None, 'duplex': None}}
    data = campaign(positions={'termination': {'connection': 'direct', 'preflights': [check]}})

    out = written(f'openCampaign("{CID}")', responses=responses(data))

    assert 'Wi-Fi' in out and 'Relancer les contrôles' in out


# Results and end ----------------------------------------------------------------------------

@needs_node
def test_the_end_screen_lists_mentions_and_missing_lines():
    lines = [line('T2', 'termination', 'done', [attempt()]), line('T3', 'termination')]
    data = campaign('draft', lines, flags=['preliminary'])

    result = page(f'openCampaign("{CID}").then(() => showEnd())', responses=responses(data),
                  probe='document.getElementById("q-end-title").textContent')
    out = ''.join(result['written'])

    assert 'incomplète : 1 ligne(s) sur 2' in result['probe'] and 'préliminaire' in out
    assert f'{API}/{CID}/archive' in out
    assert 'data-i18n="qualif.archive_content"' in expanded(PAGE)


@needs_node
def test_step_outcomes_are_written_and_unknown_values_are_not_zero():
    busy = step(busy_ports=[5200], inconclusive=True, inconclusive_reasons=['machine_limited'],
                lost_percent=None, received_mbps=None)
    failed = attempt(status='failed', steps=[],
                     error={'message_key': 'srv.ports_unavailable', 'ports': '5200-5209'})
    lines = [line('T2', 'termination', 'done', [attempt(steps=[busy])]),
             line('T3', 'termination', 'failed', [failed])]

    out = written(f'openCampaign("{CID}").then(() => showEnd())',
                  responses=responses(campaign('done', lines)))

    assert 'non disponible' in out and 'non concluant' in out
    assert 'un autre port a été essayé' in out
    assert 'pas une panne réseau' in out


def evil_campaign():
    hub = {'hop': EVIL, 'hostname': EVIL, 'ip': EVIL, 'asn': EVIL, 'loss': 1, 'avg': EVIL,
           'loss_class': EVIL}
    evil_step = step(percent=EVIL, requested_mbps=EVIL, sent_mbps=EVIL, received_mbps=EVIL,
                     port=EVIL, busy_ports=[EVIL], lost_percent=EVIL, jitter_ms=EVIL,
                     inconclusive_reasons=[EVIL], inconclusive=True)
    tried = attempt(server={'host': EVIL, 'ip': EVIL, 'fallback': True}, path_mtu=EVIL,
                    reference_ping={'rtt_avg': EVIL, 'loss_percent': EVIL}, steps=[evil_step],
                    error={'message_key': 'srv.qualif_step_failed', 'detail': EVIL},
                    mtr={'idle': {'hubs': [hub]}, 'load': {'error': EVIL}})
    data = campaign('done', [{**line(EVIL, 'termination', 'done', [tried]), 'target': EVIL}],
                    flags=[EVIL], events=[{'at': EVIL, 'code': EVIL, 'host': EVIL}])
    check = {'blockers': [EVIL], 'warnings': [EVIL], 'alerts': [{'code': EVIL}],
             'interface': {'name': EVIL, 'speed_mbps': EVIL, 'duplex': EVIL}}
    texts = ('circuit_ref', 'product', 'router_model', 'business_description',
             'wiring_description', 'public_ip', 'subscribed_mbps', 'symptom')
    return {**data, 'context': {**data['context'], **dict.fromkeys(texts, EVIL),
                                'site_b_server': {'host': EVIL, 'port': EVIL}},
            'ramp_base_mbps': EVIL, 'versions': {'iperf3': EVIL},
            'positions': {'termination': {'connection': EVIL, 'preflights': [check]}}}


@needs_node
@pytest.mark.parametrize('then', ['showEnd()', 'showPlan()', 'prepare("termination")'])
def test_external_text_is_escaped_in_a_campaign(then):
    result = page(f'openCampaign("{CID}").then(() => {then})',
                  responses=responses(evil_campaign()))

    assert_escaped(result['written'])


@needs_node
def test_external_text_is_escaped_in_the_list_and_the_targets():
    targets = {**TARGETS, 'targets': [{'id': EVIL, 'host': EVIL, 'ports': EVIL,
                                       'verified_on': EVIL, 'fallback': None}]}
    found = responses(listed=[entry(EVIL, circuit_ref=EVIL, id=EVIL, created_at=EVIL)],
                      **{f'{API}/targets': targets})

    result = page(f'newCampaign(); {fill(circuit_ref=EVIL, router_model=EVIL)} showStep(3)',
                  responses=found)

    assert_escaped(result['written'])


# Disruptive actions of the other pages ------------------------------------------------------

CONFIRM_REQUIRED = {'success': False, 'message_key': 'srv.campaign_running',
                    'confirm_required': True}
DISRUPTIVE = [
    ('index.html', 'doReboot("service")', '/api/reboot'),
    ('network.html', 'document.getElementById("ip-mode").value = "dhcp"; applyIP()',
     '/api/network/apply'),
    ('network.html', 'addVlan()', '/api/network/vlan'),
    ('network.html', 'delVlan()', '/api/network/vlan/delete'),
]


def disruptive(template, driver, url, confirm_campaign):
    answers = {f'POST {url}': {'__sequence': [CONFIRM_REQUIRED, {'success': True}]}}
    # The first question is the one of the page itself; the second is about the campaign.
    wrapped = (f'var asked = 0; confirm = q => {{ confirms.push(q); asked += 1;'
               f' return asked === 1 || {json.dumps(confirm_campaign)}; }}; {driver}')
    result = run_page(template, wrapped, answers, probe='[requests, confirms]')
    requests, confirms = result['probe']
    return [json.loads(r['body']) for r in requests if r['url'] == url], confirms


@needs_node
@pytest.mark.parametrize('template, driver, url', DISRUPTIVE)
def test_a_campaign_is_interrupted_only_after_a_confirmation(template, driver, url):
    sent, confirms = disruptive(template, driver, url, True)

    assert [body.get('confirm_campaign') for body in sent] == [None, True]
    assert 'campagne' in confirms[-1]


@needs_node
@pytest.mark.parametrize('template, driver, url', DISRUPTIVE)
def test_refusing_the_confirmation_leaves_the_campaign_running(template, driver, url):
    sent, _ = disruptive(template, driver, url, False)

    assert len(sent) == 1


@needs_node
def test_the_context_sheet_gives_words_not_codes():
    data = campaign('done')
    data['context'].update(symptom='unknown', service_type='l2', production_traffic='yes')

    result = page(f'openCampaign("{CID}").then(() => showEnd())', responses=responses(data),
                  probe='document.getElementById("q-end-sheet").innerHTML')

    for words in ('Je ne sais pas', 'Transport de niveau 2', 'Oui'):
        assert words in result['probe']
    assert not re.search(r': (true|unknown|l2|yes)<', result['probe'])


@needs_node
def test_nothing_is_printed_about_what_was_not_measured():
    check = {'blockers': [], 'warnings': ['interface_unknown'], 'alerts': [],
             'interface': {'name': None, 'speed_mbps': None, 'duplex': None}, 'at': 'x'}
    unfinished = attempt(status='interrupted', steps=[],
                         reference_ping={'rtt_avg': None, 'loss_percent': None})
    data = campaign(lines=[line('T2', 'termination', 'interrupted', [unfinished])],
                    positions={'termination': {'connection': 'direct', 'preflights': [check]}})

    out = written(f'openCampaign("{CID}")', responses=responses(data))

    assert 'Temps de réponse' not in out and 'duplex non disponible' not in out


def test_table_words_are_not_cut_letter_by_letter():
    assert re.search(r'\.q-table \{[^}]*overflow-wrap: normal', expanded(PAGE))
