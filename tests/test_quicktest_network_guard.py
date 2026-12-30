"""A network change during a QuickTest, and what the page says when it loses the SpeedBox."""
import io

import gevent
import pytest
from gevent.event import Event
from pages import needs_node, run_page
from test_qualification_page import disruptive

import netconfig.wired
import web.network
import web.runtime
import web.servers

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


# === No QuickTest starts while the network is being changed ===

REFUSED = {'message_key': 'srv.network_change_running'}
START = {'test_name': 't', 'target_bitrate': 100}
SLOW_CHANGES = [
    ('/api/network/apply', {'mode': 'dhcp'}, netconfig.wired, 'apply_dhcp'),
    ('/api/network/vlan', {'interface': 'eth0', 'vlan_id': 10}, web.network.vlan, 'create_vlan'),
    ('/api/network/vlan/delete', {'interface': 'eth0', 'vlan_id': 10}, web.network, 'run_ip')]


@pytest.fixture
def started(app, monkeypatch):
    """The QuickTests that reach their sequence; none is really run."""
    web.servers.save_servers([{'name': 'Lab', 'host': '192.0.2.1', 'port': 5201,
                               'favorite': True}])
    runs = []
    monkeypatch.setattr(web.quicktest, 'run_quicktest', lambda *args: runs.append(args) or True)
    return runs


def start(app):
    """What the box answers to a start."""
    client = app.socketio.test_client(app.app)
    client.get_received()
    client.emit('start_quicktest', START)
    return [(e['name'], e['args'][0]) for e in client.get_received()]


def post(app, path, body):
    return app.app.test_client().post(path, json=body)


@pytest.mark.parametrize('path, body, owner, name', SLOW_CHANGES)
def test_a_quicktest_is_refused_while_the_network_changes(app, monkeypatch, started, path,
                                                          body, owner, name):
    changing, done = Event(), Event()

    def slow(*args, **kwargs):
        changing.set()
        assert done.wait(timeout=5)
        raise OSError('the change fails in the end')

    monkeypatch.setattr(owner, name, slow)
    change = gevent.spawn(post, app, path, body)
    assert changing.wait(timeout=5)

    answer = start(app)
    done.set()

    assert change.get(timeout=5).status_code == 500
    assert answer == [('quicktest_error', REFUSED)]
    assert started == []
    assert not web.runtime.throughput_lock.locked()
    # The failed change no longer holds anything back.
    start(app)
    assert len(started) == 1


@pytest.mark.parametrize('path, body', CHANGES + [('/api/network/apply', [])])
def test_a_refused_network_change_is_over_at_once(app, started, path, body):
    assert post(app, path, body).status_code == 400

    start(app)

    assert len(started) == 1


def test_a_change_waiting_for_a_confirmation_is_not_under_way(app, quicktest):
    assert post(app, '/api/network/apply', {'mode': 'dhcp'}).status_code == 409

    assert not web.runtime.network_changes.has_active()


def test_an_unexpected_failure_frees_the_network(app, monkeypatch):
    def broken():
        raise RuntimeError('boom')

    monkeypatch.setattr(web.network, 'quicktest_running', broken)

    assert post(app, '/api/network/apply', {'mode': 'dhcp'}).status_code == 500
    assert not web.runtime.network_changes.has_active()


def test_the_change_is_known_before_the_quicktest_is_stopped(app, monkeypatch, quicktest):
    seen = []
    monkeypatch.setattr(web.network, 'stop_running_quicktest',
                        lambda: seen.append(web.runtime.network_changes.has_active()))

    post(app, '/api/network/apply', {'mode': 'bad', 'confirm_campaign': True})

    assert seen == [True]


def test_a_change_that_began_while_a_start_was_waiting_refuses_it(app, monkeypatch, started):
    acquire = web.quicktest.acquire_throughput_test
    changes = []

    def change_then_acquire(event):
        changes.append(web.runtime.network_changes.add(None, 'network'))
        return acquire(event)

    monkeypatch.setattr(web.quicktest, 'acquire_throughput_test', change_then_acquire)
    try:
        answer = start(app)
    finally:
        for change in changes:
            web.runtime.network_changes.remove(change)

    assert answer == [('quicktest_error', REFUSED)]
    assert started == []
    assert not web.runtime.throughput_lock.locked()


def test_the_end_of_one_change_does_not_hide_another(app, started):
    other = web.runtime.network_changes.add(None, 'network')
    try:
        post(app, '/api/network/vlan', {'vlan_id': 'bad'})

        assert start(app) == [('quicktest_error', REFUSED)]
    finally:
        web.runtime.network_changes.remove(other)


class UnfinishedBody(io.RawIOBase):
    """A request body whose end comes only when the test says so."""

    def __init__(self, body, reading, release):
        self.body, self.reading, self.release = io.BytesIO(body), reading, release

    def readable(self):
        return True

    def seekable(self):
        return True

    def seek(self, *position):  # the test client measures the body before sending it
        return self.body.seek(*position)

    def tell(self):
        return self.body.tell()

    def readinto(self, buffer):
        self.reading.set()
        assert self.release.wait(timeout=5)
        return self.body.readinto(buffer)


def test_a_body_that_never_ends_does_not_hold_the_quicktest(app, started):
    reading, release = Event(), Event()
    body = b'{"mode": "bad"}'
    slow = gevent.spawn(app.app.test_client().post, '/api/network/apply',
                        input_stream=UnfinishedBody(body, reading, release),
                        content_length=len(body), content_type='application/json')
    assert reading.wait(timeout=5)

    start(app)
    release.set()

    assert slow.get(timeout=5).status_code == 400
    assert len(started) == 1


def test_the_refusal_has_its_text_in_both_languages():
    with open('static/js/i18n.js') as f:
        content = f.read()

    assert content.count("'srv.network_change_running'") == 2


@needs_node
def test_the_page_shows_the_refusal_and_returns_to_the_form():
    driver = ('openQuickTest(); qtServers = [{}]; startQuickTest();'
              'fire("quicktest_error", {message_key: "srv.network_change_running"})')
    probe = ('[quickTestRunning, document.getElementById("qt-config").style.display,'
             ' document.activeElement.id,'
             ' document.getElementById("toast-container").children.map(c => c.textContent)]')

    running, config, focused, toasts = run_page('speedtest.html', driver, probe=probe)['probe']

    assert (running, config, focused) == (False, 'block', 'qt-name')
    assert toasts == [
        'Un changement de réseau est en cours : relancez le QuickTest quand il sera terminé.']
