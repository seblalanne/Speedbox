"""Lot 5, step 6: API of the campaigns and protections of the rest of the application."""
import json
import subprocess

import pytest
from qualification_fakes import ANSWERS, IP, answer, snapshot

import web.runtime
from qualification import preflight

API = '/api/qualification'
UNKNOWN = '20200101T000000Z-aaaa'
TRAPPED = [UNKNOWN, '..', '%2e%2e', 'x', '20200101T000000Z-aaaa%00']


@pytest.fixture
def client(app):
    return app.app.test_client()


@pytest.fixture
def tasks(app, monkeypatch):
    """Background tasks are kept, to be run by the test."""
    waiting = []
    monkeypatch.setattr(app.socketio, 'start_background_task',
                        lambda target, *args: waiting.append((target, args)))
    yield waiting
    run_all(waiting)


def run_all(waiting):
    while waiting:
        target, args = waiting.pop()
        target(*args)


@pytest.fixture(autouse=True)
def machine(app, monkeypatch, fake_popen):
    monkeypatch.setattr(preflight, 'interface_snapshot', lambda: snapshot())
    monkeypatch.setattr(preflight.socket, 'getaddrinfo',
                        lambda *args: [(0, 0, 0, '', (IP, 0))])
    return fake_popen(answer)


def create(client, **changes):
    response = client.post(API, json={**ANSWERS, **changes})
    assert response.status_code == 201
    return response.get_json()['campaign']['id']


def start(client, identifier, position='termination', **body):
    return client.post(f'{API}/{identifier}/start',
                       json={'position': position, 'connection': 'direct', **body})


def refusal(response):
    return response.status_code, response.get_json()['message_key']


def test_targets_and_matrix(client):
    data = client.get(f'{API}/targets?subscribed_mbps=1000').get_json()

    assert data['success'] is True
    assert [t['id'] for t in data['targets']] == [
        'online', 'moji', 'serverius', 'ip-projects']
    assert data['defaults'] == {'C1': 'online', 'C2': 'moji', 'C3': 'ip-projects'}
    assert data['lines'][0] == {'id': 'T1', 'position': 'lan', 'target': 'C1'}
    assert data['alerts'] == [{'code': 'port', 'speed_mbps': 1000}]
    assert data['line_seconds'] == 520
    assert client.get(f'{API}/targets?subscribed_mbps=abc').get_json()['alerts'] == []


def test_invalid_target_file(app, client, tmp_path):
    (tmp_path / 'qualification_targets.json').write_text('{')

    assert refusal(client.get(f'{API}/targets')) == (400, 'srv.qualif_targets_invalid')


def test_create_list_and_read(client):
    identifier = create(client)

    listed = client.get(API).get_json()
    detail = client.get(f'{API}/{identifier}').get_json()

    assert [c['id'] for c in listed['campaigns']] == [identifier]
    assert listed['running'] is None
    assert detail['campaign']['context']['circuit_ref'] == 'REF-1'
    assert (detail['running'], detail['progress']) == (False, None)


@pytest.mark.parametrize('body, field', [
    ({**ANSWERS, 'circuit_ref': '../x'}, 'circuit_ref'),
    ({**ANSWERS, 'subscribed_mbps': 0}, 'subscribed_mbps'), ({}, 'subscribed_mbps'),
])
def test_refused_answers_name_the_field(client, body, field):
    response = client.post(API, json=body)

    assert refusal(response) == (400, 'srv.qualif_invalid_field')
    assert response.get_json()['field'] == field
    assert client.get(API).get_json()['campaigns'] == []


@pytest.mark.parametrize('body', ['[1]', 'x', '"a"'])
def test_a_body_that_is_not_an_object_is_refused(client, body):
    response = client.post(API, data=body, content_type='application/json')

    assert refusal(response) == (400, 'srv.invalid_request')


@pytest.mark.parametrize('identifier', TRAPPED)
def test_unknown_or_trapped_identifiers(client, identifier):
    assert client.get(f'{API}/{identifier}').status_code == 404
    assert start(client, identifier).status_code == 404
    assert client.post(f'{API}/{identifier}/stop').status_code == 404
    assert client.delete(f'{API}/{identifier}').status_code == 404


def test_start_answers_at_once_and_runs_in_the_background(app, client, tasks):
    identifier = create(client)

    response = start(client, identifier)

    assert response.status_code == 202
    assert response.get_json()['lines'] == ['T2', 'T3', 'T4']
    assert response.get_json()['estimated_seconds'] == 1680
    assert web.runtime.throughput_lock.locked()
    detail = client.get(f'{API}/{identifier}').get_json()
    assert detail['running'] is True
    assert detail['progress']['position'] == 'termination'
    run_all(tasks)
    assert not web.runtime.throughput_lock.locked()
    detail = client.get(f'{API}/{identifier}').get_json()
    assert detail['campaign']['lines'][1]['status'] == 'done'


@pytest.mark.parametrize('body, status', [({'position': 'roof'}, 400),
                                          ({'connection': ''}, 400),
                                          ({'lines': ['T9']}, 400)])
def test_refused_starts(client, tasks, body, status):
    response = start(client, create(client), **body)

    assert response.status_code == status
    assert tasks == []


def test_conflicts_while_running(app, client, tasks, send):
    identifier = create(client)
    start(client, identifier)

    assert refusal(start(client, identifier, 'lan')) == (409, 'srv.test_busy')
    assert refusal(client.delete(f'{API}/{identifier}')) == (409, 'srv.campaign_running')
    assert refusal(client.post('/api/ping', json={'target': 'h'})) == (
        409, 'srv.campaign_running')
    assert refusal(client.post('/api/traceroute', json={'target': 'h'})) == (
        409, 'srv.campaign_running')
    assert send('start_iperf3', {'server': 'h'}) == [
        ('iperf3_error', {'message_key': 'srv.test_busy'})]
    for event, tool in (('run_ping', 'ping'), ('run_mtr', 'mtr')):
        assert send(event, {'host': 'h'}) == [
            ('diag_error', {'tool': tool, 'message_key': 'srv.campaign_running'})]


def test_a_browser_leaving_changes_nothing(app, client, tasks):
    identifier = create(client)
    start(client, identifier)
    browser = app.socketio.test_client(app.app)

    browser.emit('stop_diagnostic', {})
    browser.disconnect()

    assert web.runtime.qualification_runner.running_id() == identifier
    assert [job.stopped for job in web.runtime.jobs._jobs] == [False]


def test_stop(app, client, tasks):
    identifier = create(client)
    assert refusal(client.post(f'{API}/{identifier}/stop')) == (409, 'srv.qualif_not_running')
    start(client, identifier)

    response = client.post(f'{API}/{identifier}/stop')
    run_all(tasks)

    assert response.status_code == 200
    campaign = client.get(f'{API}/{identifier}').get_json()['campaign']
    assert campaign['events'][-1]['code'] == 'stopped_by_user'


def test_delete(client):
    identifier = create(client)

    assert client.delete(f'{API}/{identifier}').get_json() == {'success': True}
    assert client.get(f'{API}/{identifier}').status_code == 404


def test_writes_from_another_origin_are_refused(client):
    identifier = create(client)
    origin = {'Origin': 'http://evil.example'}

    assert client.post(API, json=ANSWERS, headers=origin).status_code == 403
    assert client.delete(f'{API}/{identifier}', headers=origin).status_code == 403


DISRUPTIVE = [('/api/reboot', {'action': 'system'}, 'reboot'),
              ('/api/network/apply', {'mode': 'bad'}, 'network'),
              ('/api/network/vlan', {'vlan_id': 'bad'}, 'network'),
              ('/api/network/vlan/delete', {'vlan_id': 'bad'}, 'network')]


@pytest.mark.parametrize('path, body, reason', DISRUPTIVE)
@pytest.mark.parametrize('confirm', [None, 'yes', 1, False])
def test_disruptive_actions_need_an_explicit_confirmation(app, client, tasks, machine, path,
                                                          body, reason, confirm):
    start(client, create(client))

    response = client.post(path, json={**body, 'confirm_campaign': confirm})

    assert refusal(response) == (409, 'srv.campaign_running')
    assert response.get_json()['confirm_required'] is True
    assert web.runtime.qualification_runner.running_id()
    assert machine == []


@pytest.mark.parametrize('path, body, reason', DISRUPTIVE)
def test_a_confirmed_action_interrupts_the_campaign_first(app, client, tasks, monkeypatch,
                                                          path, body, reason):
    identifier = create(client)
    start(client, identifier)
    reasons = []

    def interrupt(why):
        reasons.append(why)
        web.runtime.qualification_runner.stop()
        run_all(tasks)
        return True

    monkeypatch.setattr(web.runtime.qualification_runner, 'interrupt', interrupt)
    monkeypatch.setattr(subprocess, 'Popen', lambda cmd, **kwargs: None)

    response = client.post(path, json={**body, 'confirm_campaign': True})

    assert response.status_code != 409
    assert reasons == [reason]


def test_an_action_waits_for_a_campaign_that_does_not_stop(app, client, tasks, monkeypatch):
    start(client, create(client))
    monkeypatch.setattr(web.runtime.qualification_runner, 'interrupt', lambda why: False)

    response = client.post('/api/reboot', json={'confirm_campaign': True})

    assert refusal(response) == (409, 'srv.campaign_stop_timeout')


def test_actions_are_free_without_a_campaign(client):
    assert client.post('/api/network/apply', json={'mode': 'bad'}).status_code == 400


def test_the_new_messages_shown_by_existing_pages_are_translated():
    with open('static/js/i18n.js') as f:
        content = f.read()

    assert content.count("'srv.campaign_running'") == 2
    assert content.count("'srv.campaign_stop_timeout'") == 2


def test_campaigns_stay_out_of_the_history(app, client, tasks):
    start(client, create(client))
    run_all(tasks)

    assert client.get('/api/history').get_json() == []
    client.post('/api/history/clear')

    assert len(client.get(API).get_json()['campaigns']) == 1


def test_campaign_files_hold_no_secret(app, client, tasks):
    identifier = create(client)
    start(client, identifier)
    run_all(tasks)

    stored = json.dumps(client.get(f'{API}/{identifier}').get_json())

    assert app.app.config['SECRET_KEY'] not in stored
