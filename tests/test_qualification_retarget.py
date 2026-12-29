"""A server that does not answer is swapped for another; lines are named by their server."""

import pytest
from pages import needs_node, run_page
from qualification_fakes import IP, Box, answer, attempt
from test_qualification_page import CID, campaign, detail, line, posted, responses
from test_qualification_page import attempt as page_attempt

from qualification import retarget, targets
from qualification.runner import QualificationError

PAGE = 'qualification.html'
API = '/api/qualification'
THIRD = {'C1': 'online', 'C2': 'moji', 'C3': 'ip-projects'}
HOSTS = {'T2': 'ping.online.net', 'T3': 'iperf3.moji.fr', 'T4': 'speedtest.serverius.net'}


def test_the_default_third_server_is_one_that_answers():
    catalog = targets.load_catalog('/nonexistent')

    assert catalog.get(catalog.defaults['C3']).host == 'speedtest.ip-projects.de'
    assert catalog.get('serverius') is not None


def test_a_failed_line_takes_another_server_and_runs_again(tmp_path, monkeypatch, fake_popen):
    lost = {'stdout': '{"error": "unable to connect to server: Connection timed out"}',
            'returncode': 1}
    fake_popen(lambda cmd: lost if '-p' in cmd and cmd[cmd.index('-p') + 1] == '5201' else answer(cmd))
    box = Box(tmp_path, monkeypatch)
    found = box.run(box.create(targets=THIRD), lines=['T4'])
    assert found['lines'][3]['status'] in ('failed', 'interrupted')

    changed = box.runner.retarget(found['id'], 'T4', 'serverius')
    found = box.run(changed, lines=['T4'])

    assert attempt(found, 'T4')['server'] == {
        'host': 'speedtest.serverius.net', 'ip': IP, 'fallback': False}
    assert attempt(found, 'T4')['status'] == 'done'
    assert [a['target_host'] for a in found['lines'][3]['attempts']] == [
        'speedtest.ip-projects.de', 'speedtest.serverius.net']
    assert 'target_changed' in found['confidence_reducers']
    assert [(e['code'], e['line']) for e in found['events'] if e['code'] == 'target_changed'] == [
        ('target_changed', 'T4')]


@pytest.mark.parametrize('line_id, target, key', [
    ('T4', 'online', 'srv.qualif_invalid_field'), ('T4', 'nope', 'srv.qualif_invalid_field'),
    ('T9', 'serverius', 'srv.qualif_invalid_field'), ('T2', 'serverius', 'srv.qualif_line_done')])
def test_a_change_that_makes_no_sense_is_refused(tmp_path, monkeypatch, fake_popen,
                                                 line_id, target, key):
    fake_popen(answer)
    box = Box(tmp_path, monkeypatch)
    found = box.run(box.create(targets=THIRD), lines=['T2'])

    with pytest.raises(QualificationError) as refused:
        box.runner.retarget(found['id'], line_id, target)

    assert refused.value.message_key == key


def test_the_page_is_told_the_servers_and_what_can_replace_them(tmp_path, monkeypatch):
    box = Box(tmp_path, monkeypatch)
    found = box.create(targets=THIRD)
    catalog = targets.load_catalog(str(tmp_path))

    assert retarget.hosts(found, catalog)['T3'] == 'iperf3.moji.fr'
    offered = [item['id'] for item in retarget.choices(found, catalog)['T4']]
    assert 'serverius' in offered and 'online' not in offered and 'moji' not in offered


def failed_data():
    lines = [line('T2', 'termination', 'done', [page_attempt()]), line('T3', 'termination'),
             line('T4', 'termination', 'interrupted', [page_attempt(status='interrupted',
                                                                    server=None, steps=[])])]
    data = campaign('interrupted', lines)
    found = {**detail(data), 'hosts': HOSTS,
             'choices': {'T4': [{'id': 'ipp', 'host': 'speedtest.ip-projects.de'}]}}
    return {**responses(data), f'{API}/{CID}': found}


@needs_node
def test_lines_are_named_by_their_server():
    result = run_page(PAGE, f'openCampaign("{CID}").then(() => showEnd())', responses=failed_data())
    written = ''.join(result['written'])

    assert 'speedtest.serverius.net : ⚠ Interrompue' in written
    assert 'Ligne T4' not in written


@needs_node
def test_another_server_can_be_chosen_for_the_line_that_failed():
    url = f'{API}/{CID}/lines/T4/target'
    found = {**failed_data(), f'POST {url}': {'success': True}}
    driver = (f'openCampaign("{CID}").then(() => {{ '
              'chooseTarget("T4", "ipp"); changeTarget("T4"); })')
    result = run_page(PAGE, driver, responses=found, probe='requests')

    assert any('q-target-confirm-T4' in text for text in result['written'])
    assert posted(result, url) == [{'target': 'ipp'}]


@needs_node
def test_what_failed_keeps_the_name_of_the_server_that_failed():
    found = failed_data()
    data = found[f'{API}/{CID}']['campaign']
    old = data['lines'][2]
    old['attempts'][0]['target_host'] = 'speedtest.serverius.net'
    old['server_id'] = 'ipp'
    data['events'] = [{'at': '2026-12-23T10:00:00+00:00', 'code': 'line_interrupted', 'line': 'T4'}]
    found[f'{API}/{CID}']['hosts'] = {**HOSTS, 'T4': 'speedtest.ip-projects.de'}
    result = run_page(PAGE, f'openCampaign("{CID}").then(() => showEnd())', responses=found)
    written = ''.join(result['written'])

    assert 'speedtest.serverius.net : ⚠ Interrompue' in written
    assert 'speedtest.ip-projects.de : ⚠' not in written
    assert '(Ligne T4)' in written
    # Already given another server: it is no longer said not to answer.
    assert 'ne répond pas' not in written


@needs_node
def test_a_choice_that_is_no_longer_offered_is_not_sent():
    url = f'{API}/{CID}/lines/T4/target'
    found = {**failed_data(), f'POST {url}': {'success': True}}
    driver = f'openCampaign("{CID}").then(() => {{ chooseTarget("T4", "gone"); changeTarget("T4"); }})'
    result = run_page(PAGE, driver, responses=found, probe='requests')

    assert posted(result, url) == [{'target': 'ipp'}]
