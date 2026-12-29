"""Findings of the lot 5 reviews, seen from the page."""
import json
import re

import pytest
from pages import expanded, needs_node
from test_qualification_page import (
    API,
    CID,
    PAGE,
    assert_escaped,
    attempt,
    campaign,
    detail,
    entry,
    fill,
    line,
    page,
    posted,
    responses,
    step,
    written,
)
from test_templates_xss import EVIL

pytestmark = needs_node

BLOCKED = {'blockers': ['wifi'], 'warnings': [], 'alerts': [], 'at': '2026-12-23T11:00:00+00:00',
           'interface': {'name': 'wlan0', 'speed_mbps': None, 'duplex': None}}


def text(identifier):
    return f'document.getElementById("{identifier}").textContent'


def open_campaign(data, probe='', driver='', **extra):
    found = responses(data)
    found[f'{API}/{CID}'] = {**detail(data), **extra}
    return page(f'openCampaign("{CID}").then(() => {{ {driver} }})', probe=probe, responses=found)


def interrupted(identifier, position, at, **changes):
    tried = attempt(status='interrupted', started_at=at, ended_at=None, **changes)
    return line(identifier, position, 'interrupted', [tried])


# E1 ------------------------------------------------------------------------------------------

def test_a_blocked_resume_says_why():
    data = campaign('interrupted', [interrupted('T2', 'termination', '2026-12-23T10:00:00+00:00')],
                    positions={'termination': {'connection': 'direct', 'preflights': [BLOCKED]}})

    result = open_campaign(data, probe='document.getElementById("q-confirm-blockers").innerHTML')

    assert 'Wi-Fi' in result['probe']


def test_the_resume_blockers_are_announced():
    assert re.search(r'id="q-confirm-blockers" role="alert"', expanded(PAGE))


# M1 and M3 -----------------------------------------------------------------------------------

def two_cuts():
    return campaign('interrupted', [
        interrupted('T2', 'termination', '2026-12-23T10:00:00+00:00'),
        interrupted('T5', 'site_b', '2026-12-23T12:00:00+00:00')])


def test_an_unknown_end_is_never_shown_as_1970():
    result = open_campaign(two_cuts(), probe=text('q-resume-info'))

    assert '1970' not in result['probe'] and 'inconnue' in result['probe']


def test_the_resume_aims_at_the_latest_interrupted_line_and_recalls_the_position():
    result = open_campaign(two_cuts(), probe=f'[{text("q-resume-info")}, {text("q-launch")},'
                                             f' {text("q-confirm-label")}]')

    info, button, confirmation = result['probe']
    assert 'T5' in info and 'Position 2' in info
    assert button == 'Reprendre : Ligne T5'
    assert 'le second site' in confirmation


# M2 ------------------------------------------------------------------------------------------

def test_a_partly_measured_campaign_is_not_called_a_draft():
    out = written(responses=responses(listed=[entry('draft', partial=True)]))

    assert 'Incomplète' in out and 'Brouillon' not in out


# E3 and M4 -----------------------------------------------------------------------------------

def complete(identifier, position='termination'):
    return line(identifier, position, 'done', [attempt()])


def test_the_end_screen_says_what_is_missing_even_with_every_line_done():
    gaps = [{'line': 'T3', 'reason': 'mtr'}, {'line': 'T2', 'reason': 'tcp'}]
    data = campaign('done', [complete('T2'), complete('T3')])

    result = open_campaign(data, probe=f'[{text("q-end-title")},'
                                       ' document.getElementById("q-end-mentions").innerHTML]',
                           driver='showEnd()', gaps=gaps)

    title, mentions = result['probe']
    assert 'incomplet' in title and title != 'Campagne terminée'
    assert 'T3' in mentions and 'relevé de chemin' in mentions and 'TCP' in mentions
    assert 'redoLine' in mentions


def test_a_line_without_its_path_trace_is_run_again_on_request():
    started = {'success': True, 'lines': ['T3'], 'warnings': []}
    data = campaign('done', [complete('T3')])
    found = responses(data, **{f'POST {API}/{CID}/start': started})
    found[f'{API}/{CID}'] = {**detail(data), 'gaps': [{'line': 'T3', 'reason': 'mtr'}]}

    result = page(f'openCampaign("{CID}").then(() => {{ redoLine("T3"); setConnection("direct");'
                  'setConfirmed(true); launchPosition(); })', probe='requests', responses=found)

    assert posted(result, f'{API}/{CID}/start') == [
        {'position': 'termination', 'connection': 'direct', 'lines': ['T3']}]


def test_a_line_with_a_step_not_measured_can_be_run_again():
    lost = step(sent_mbps=None, received_mbps=None, lost_percent=None, jitter_ms=None,
                inconclusive=True, inconclusive_reasons=['not_measured'])
    data = campaign('done', [line('T3', 'termination', 'done', [attempt(steps=[lost])])])

    result = open_campaign(data, probe='[document.getElementById("q-end-mentions").innerHTML,'
                                       ' document.getElementById("q-end-results").innerHTML]',
                           driver='showEnd()', gaps=[{'line': 'T3', 'reason': 'steps'}])

    mentions, results = result['probe']
    assert 'palier non mesuré' in mentions and 'redoLine' in mentions
    assert 'palier non mesuré' in results


def test_a_missing_tcp_test_can_be_resumed():
    data = campaign('interrupted', [complete('T2')])

    result = open_campaign(data, probe=f'[{text("q-launch")}, {text("q-resume-info")}]',
                           tcp_pending=True)

    button, info = result['probe']
    assert 'TCP' in button and 'TCP' in info


def test_gap_lines_are_escaped():
    data = campaign('done', [complete(EVIL)])

    result = open_campaign(data, driver='showEnd()', gaps=[{'line': EVIL, 'reason': 'mtr'}])

    assert_escaped(result['written'])


def test_each_line_shows_the_connection_it_was_measured_with():
    data = campaign('done', [line('T2', 'termination', 'done',
                                  [attempt(connection='behind_equipment')])])

    result = open_campaign(data, driver='showEnd()')

    assert 'Derrière un équipement' in ''.join(result['written'])


# M5 ------------------------------------------------------------------------------------------

def test_the_questionnaire_asks_for_a_second_site():
    probe = 'validateStep(2).second_site || ""'

    assert page(f'newCampaign(); {fill(second_site="")}', probe=probe)['probe']


@pytest.mark.parametrize('second_site, host, shown', [('no', '', 'none'), ('yes', 'b', 'block')])
def test_the_second_site_fields_follow_the_answer(second_site, host, shown):
    driver = f'newCampaign(); {fill(second_site=second_site, site_b_host="b")} showStep(3);'
    probe = 'document.getElementById("q-site-b-group").style.display'

    assert page(driver, probe=probe)['probe'] == shown
    body = posted(page(driver + 'submitForm()', probe='requests'), API)[0]
    assert (body['second_site'], body['site_b_host']) == (second_site, host)


def test_the_context_sheet_route_gives_what_the_page_needs(app):
    client = app.app.test_client()
    answers = json.loads(json.dumps({
        'circuit_ref': 'R', 'subscribed_mbps': 10, 'production_traffic': 'no',
        'service_type': 'ip', 'symptom': 'permanent', 'second_site': 'no'}))
    identifier = client.post(API, json=answers).get_json()['campaign']['id']

    found = client.get(f'{API}/{identifier}').get_json()

    assert found['tcp_pending'] is False
    assert [gap['reason'] for gap in found['gaps']] == ['status'] * 3
