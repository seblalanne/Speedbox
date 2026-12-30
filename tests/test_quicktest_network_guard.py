"""A network change during a QuickTest, and what the page says when it loses the SpeedBox."""
import pytest
from pages import needs_node, run_page
from test_qualification_page import disruptive

import web.runtime

CHANGES = [('/api/network/apply', {'mode': 'bad'}),
           ('/api/network/vlan', {'vlan_id': 'bad'}),
           ('/api/network/vlan/delete', {'vlan_id': 'bad'})]


@pytest.fixture
def quicktest(app):
    web.runtime.quicktest_live.begin()
    job = web.runtime.jobs.add('someone', 'quicktest')
    yield job
    web.runtime.jobs.remove(job)
    web.runtime.quicktest_live.end()


@pytest.mark.parametrize('path, body', CHANGES)
@pytest.mark.parametrize('confirm', [None, 'yes', 1, False])
def test_a_network_change_during_a_quicktest_needs_a_confirmation(app, quicktest, path, body,
                                                                   confirm):
    response = app.app.test_client().post(path, json={**body, 'confirm_campaign': confirm})

    answer = response.get_json()
    assert response.status_code == 409
    assert answer['message_key'] == 'srv.quicktest_running'
    assert answer['confirm_required'] is True
    assert answer['confirm_key'] == 'qtl.confirm_network'
    assert not quicktest.stopped


@pytest.mark.parametrize('path, body', CHANGES)
def test_a_confirmed_network_change_stops_the_quicktest_first(app, quicktest, path, body):
    response = app.app.test_client().post(path, json={**body, 'confirm_campaign': True})

    assert response.status_code == 400
    assert quicktest.cancelled


@pytest.mark.parametrize('path, body', CHANGES)
def test_a_stopped_quicktest_no_longer_asks(app, quicktest, path, body):
    quicktest.mark_stopped()

    assert app.app.test_client().post(path, json=body).status_code == 400


def test_a_start_waiting_for_a_stopped_quicktest_is_given_up(app, quicktest):
    quicktest.mark_stopped()
    waiting = web.runtime.waiting_starts.add('other', 'quicktest')
    try:
        app.app.test_client().post('/api/network/apply', json={'mode': 'bad'})

        assert waiting.stopped
    finally:
        web.runtime.waiting_starts.remove(waiting)


def test_a_foreign_page_cannot_stop_a_quicktest(app, quicktest):
    response = app.app.test_client().post('/api/network/apply', json={'confirm_campaign': True},
                                      headers={'Origin': 'http://evil.example'})

    assert response.status_code == 403
    assert not quicktest.stopped


@needs_node
def test_the_page_asks_about_the_quicktest_before_sending_again():
    refused = {'success': False, 'message_key': 'srv.quicktest_running',
               'confirm_required': True, 'confirm_key': 'qtl.confirm_network'}
    driver = 'document.getElementById("ip-mode").value = "dhcp"; applyIP()'
    result = run_page('network.html', driver,
                      {'POST /api/network/apply': {'__sequence': [refused, {'success': True}]}},
                      probe='[requests, confirms]')

    requests, confirms = result['probe']
    assert 'QuickTest' in confirms[-1]
    assert len([r for r in requests if r['url'] == '/api/network/apply']) == 2


@needs_node
def test_a_campaign_keeps_its_own_question():
    _, confirms = disruptive('network.html', 'addVlan()', '/api/network/vlan', True)

    assert 'campagne' in confirms[-1]


@pytest.mark.parametrize('language_file', ['static/js/i18n.js'])
def test_the_lost_connection_does_not_promise_that_the_quicktest_goes_on(language_file):
    with open(language_file) as f:
        content = f.read()

    assert 'le QuickTest continue' not in content
    assert 'the QuickTest goes on' not in content
    assert 'ne tourne plus' in content
    assert 'is no longer running' in content
    assert content.count("'qtl.confirm_network'") == 2
