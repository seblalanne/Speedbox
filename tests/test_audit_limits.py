"""Security audit: size and load limits, odd socket data, long names, pinned dependencies."""
import json
import re
import subprocess
from pathlib import Path

import pytest
from conftest import FakeProcess, saved_results

import core.settings
import web.runtime
import web.servers
from storage import results_store

ROOT = Path(__file__).parent.parent
SERVER = '192.0.2.10'


@pytest.fixture
def browser(app):
    return app.app.test_client()


@pytest.fixture
def socket_client(app):
    return app.socketio.test_client(app.app)


def received(client):
    return [(m['name'], m['args'][0]) for m in client.get_received()]


# --- L1: request size ---

@pytest.mark.parametrize('url', ['/api/ftp/config', '/api/servers', '/api/reboot',
                                 '/api/qualification'])
def test_an_oversized_request_is_refused(app, browser, url):
    body = json.dumps({'name': 'x' * app.MAX_REQUEST_BYTES, 'host': SERVER})

    response = browser.post(url, data=body, content_type='application/json')

    assert response.status_code == 413
    assert response.get_json() == {'success': False, 'message_key': 'srv.request_too_large'}
    assert not Path(core.settings.FTP_CONFIG_FILE).exists() and web.servers.load_servers() == []


def test_a_usual_request_is_accepted(browser):
    body = {'host': 'files.lan', 'username': 'u' * 200, 'remote_path': '/' + 'd' * 4000}

    assert browser.post('/api/ftp/config', json=body).status_code == 200


def test_socket_messages_are_bounded(app):
    assert app.socketio.server.eio.max_http_buffer_size == app.MAX_SOCKET_MESSAGE_BYTES
    assert app.MAX_SOCKET_MESSAGE_BYTES <= 64 * 1024


def test_the_size_refusal_is_translated():
    text = (ROOT / 'static/js/i18n.js').read_text()

    for key in ('srv.request_too_large', 'srv.diag_busy'):
        assert text.count(f"'{key}':") == 2


# --- L2: long test name ---

def test_a_very_long_test_name_is_still_recorded(tmp_path):
    name = 'n' * 300

    filename, record = results_store.save(str(tmp_path), 'iperf3', {'test_name': name}, name,
                                          kind='iperf3_tcp', suffix='_step12_down')

    assert len(filename) < 160 and filename.endswith('_step12_down.json')
    assert record['test_name'] == name
    assert results_store.load_one(str(tmp_path), filename)['test_name'] == name


# --- L3: load ---

@pytest.mark.parametrize('event', ['run_ping', 'run_mtr', 'run_dns'])
def test_too_many_diagnostics_are_refused(app, socket_client, fake_popen, event):
    commands = fake_popen(lambda cmd: {})
    taken = [web.runtime.diagnostic_slots.acquire(blocking=False)
             for _ in range(web.runtime.MAX_CONCURRENT_DIAGNOSTICS)]
    try:
        socket_client.emit(event, {'host': SERVER})
    finally:
        for _ in taken:
            web.runtime.diagnostic_slots.release()

    tool = event.removeprefix('run_')
    assert received(socket_client) == [
        ('diag_error', {'tool': tool, 'message_key': 'srv.diag_busy'})]
    assert commands == []


@pytest.mark.parametrize('url', ['/api/ping', '/api/traceroute', '/api/dns'])
def test_too_many_diagnostics_are_refused_by_the_api(app, browser, url):
    taken = [web.runtime.diagnostic_slots.acquire(blocking=False)
             for _ in range(web.runtime.MAX_CONCURRENT_DIAGNOSTICS)]
    try:
        response = browser.post(url, json={'target': SERVER})
    finally:
        for _ in taken:
            web.runtime.diagnostic_slots.release()

    assert response.status_code == 429
    assert response.get_json() == {'success': False, 'message_key': 'srv.diag_busy'}


def test_a_finished_diagnostic_frees_its_place(app, socket_client, browser, monkeypatch):
    monkeypatch.setattr(subprocess, 'Popen', lambda cmd, **kw: FakeProcess())
    monkeypatch.setattr(subprocess, 'run',
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, '', ''))

    for _ in range(web.runtime.MAX_CONCURRENT_DIAGNOSTICS + 2):
        socket_client.emit('run_ping', {'host': SERVER})
        socket_client.emit('run_dns', {'host': SERVER})
        assert browser.post('/api/ping', json={'target': SERVER}).status_code == 200

    assert not any(p.get('message_key') == 'srv.diag_busy'
                   for _, p in received(socket_client))


def test_an_unchanged_result_is_read_once(tmp_path, monkeypatch):
    for number in range(3):
        results_store.save(str(tmp_path), 'ping', {'count': number}, f't{number}')
    first = results_store.load(str(tmp_path))
    reads = []
    original = results_store._read
    monkeypatch.setattr(results_store, '_read',
                        lambda path: reads.append(path) or original(path))

    assert results_store.load(str(tmp_path)) == first
    assert reads == []


def test_a_changed_or_removed_result_is_seen(tmp_path):
    kept, _ = results_store.save(str(tmp_path), 'ping', {'count': 1}, 'kept')
    gone, _ = results_store.save(str(tmp_path), 'ping', {'count': 2}, 'gone')
    results_store.load(str(tmp_path))[0].clear()  # a caller cannot damage what is kept

    (tmp_path / gone).unlink()
    (tmp_path / kept).write_text(json.dumps({'count': 100, 'test_type': 'ping'}))

    assert [r['count'] for r in results_store.load(str(tmp_path))] == [100]


def test_a_long_history_lets_other_requests_in(tmp_path, monkeypatch):
    for number in range(results_store.FILES_PER_PAUSE * 2):
        (tmp_path / f'r{number}.json').write_text('{}')
    pauses = []
    monkeypatch.setattr(results_store.time, 'sleep', pauses.append)

    results_store.load(str(tmp_path))

    assert len(pauses) == 2


# --- L5: socket data that is not an object ---

@pytest.mark.parametrize('payload', [None, 'text', 12, ['a'], True])
@pytest.mark.parametrize('event, reply, extra', [
    ('start_iperf3', 'iperf3_error', {}),
    ('start_quicktest', 'quicktest_error', {}),
    ('run_ping', 'diag_error', {'tool': 'ping'}),
    ('run_mtr', 'diag_error', {'tool': 'mtr'}),
    ('run_dns', 'diag_error', {'tool': 'dns'}),
])
def test_data_that_is_not_an_object_gets_a_clean_answer(
        app, socket_client, event, reply, extra, payload):
    socket_client.emit(event, payload)

    assert received(socket_client) == [(reply, {**extra, 'message_key': 'srv.invalid_request'})]
    assert saved_results(app) == {}


@pytest.mark.parametrize('event', ['start_iperf3', 'start_quicktest', 'run_ping', 'run_mtr',
                                   'run_dns', 'stop_diagnostic'])
def test_an_event_without_data_raises_nothing(socket_client, event):
    socket_client.emit(event)

    assert received(socket_client)


@pytest.mark.parametrize('event', ['stop_iperf3', 'stop_quicktest', 'quicktest_sync'])
def test_unexpected_data_is_ignored(socket_client, event):
    socket_client.emit(event, 'unexpected', 2)

    assert len(received(socket_client)) == 1


# --- L4: paramiko ---

def test_paramiko_no_longer_accepts_sha1():
    pinned = re.search(r'^paramiko==(\d+)\.', (ROOT / 'requirements.txt').read_text(), re.MULTILINE)

    assert int(pinned[1]) >= 5  # CVE-2026-44405
