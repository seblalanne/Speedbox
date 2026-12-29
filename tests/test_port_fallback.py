"""Lot 3: the next port of the range is tried when one is busy or refuses."""
import subprocess

import pytest
from conftest import FakeProcess, read_fixture, saved_results

import web.runtime
import web.servers

HOST = '192.0.2.10'
BUSY = {'stdout': '{"error": "error - the server is busy running a test. try again later"}',
        'returncode': 1}
REFUSED = {'stdout': '{"error": "unable to connect to server: Connection refused"}',
           'returncode': 1}
OK = {'stdout': read_fixture('tcp_upload.json')}


def port_of(cmd):
    return int(cmd[cmd.index('-p') + 1])


def answering(by_port, default=BUSY):
    def respond(cmd):
        if cmd[0] == 'mtr':
            return {'stdout': read_fixture('mtr_json_loopback.json')}
        return by_port.get(port_of(cmd), default)
    return respond


def manual(send, port='5200-5209'):
    return send('start_iperf3', {'server': HOST, 'port': port})


@pytest.mark.parametrize('failure', [BUSY, REFUSED], ids=['busy', 'refused'])
def test_manual_test_moves_to_the_next_port(app, send, fake_popen, failure):
    commands = fake_popen(answering({5200: failure, 5201: OK}))

    events = manual(send)

    assert [port_of(c) for c in commands] == [5200, 5201]
    assert dict(events)['iperf3_port_retry'] == {
        'message_key': 'srv.port_retry', 'failed_port': 5200, 'port': 5201}
    assert dict(events)['iperf3_complete']['data']['port'] == 5201
    [stored] = saved_results(app).values()
    assert stored['port'] == 5201


def test_manual_test_stops_after_a_bounded_number_of_ports(app, send, fake_popen):
    commands = fake_popen(answering({}))

    events = manual(send, '5200-5240')

    assert [port_of(c) for c in commands] == list(range(5200, 5210))
    assert events[-1] == ('iperf3_error',
                          {'message_key': 'srv.ports_unavailable', 'ports': '5200-5209'})
    assert saved_results(app) == {}


def test_manual_test_says_a_busy_single_port_clearly(send, fake_popen):
    fake_popen(answering({}))

    events = manual(send, 5201)

    assert events[-1] == ('iperf3_error',
                          {'message_key': 'srv.ports_unavailable', 'ports': '5201'})


def test_manual_test_does_not_walk_the_ports_on_another_error(send, fake_popen):
    failure = {'stdout': '{"error": "unable to connect to server: No route to host"}'}
    commands = fake_popen(answering({}, default=failure))

    events = manual(send)

    assert len(commands) == 1
    assert events[-1][1] == {'message': 'unable to connect to server: No route to host'}


def test_stop_ends_the_walk(app, send, monkeypatch):
    commands = []

    def popen(cmd, **kwargs):
        commands.append(cmd)

        class Stopping(FakeProcess):
            def communicate(self, timeout=None):
                if len(commands) == 2:
                    [job] = web.runtime.jobs._jobs
                    job.stop(cancel=True)
                return super().communicate()

        return Stopping(text=True, **BUSY)

    monkeypatch.setattr(subprocess, 'Popen', popen)

    events = manual(send)

    assert len(commands) == 2
    assert 'iperf3_error' not in dict(events)
    assert saved_results(app) == {}


@pytest.fixture
def favorite(app):
    web.servers.save_servers([{'name': 'Lab', 'host': HOST, 'port': 5200, 'port_end': 5202,
                       'favorite': True}])


def quicktest(send):
    return send('start_quicktest', {'test_name': 'q', 'target_bitrate': 100})


def statuses(events, status):
    return [d for n, d in events if n == 'quicktest_step' and d['status'] == status]


def test_quicktest_moves_to_the_next_port(app, send, fake_popen, favorite):
    commands = fake_popen(answering({5201: OK}))

    events = quicktest(send)

    assert [port_of(c) for c in commands if c[0] == 'iperf3'] == [5200, 5201] * 6
    assert [s['result']['port'] for s in statuses(events, 'done')[1:]] == [5201] * 6
    assert statuses(events, 'error') == []
    assert ('quicktest_port_retry', {'step': 2, 'failed_port': 5200, 'port': 5201}) in events


def test_quicktest_says_when_every_port_is_busy(send, fake_popen, favorite):
    commands = fake_popen(answering({}))

    events = quicktest(send)

    errors = [e for e in statuses(events, 'error') if e['step'] == 2]
    assert [(e['error_key'], e['ports']) for e in errors] == [
        ('srv.ports_unavailable', '5200-5202')] * 3
    assert [port_of(c) for c in commands if c[0] == 'iperf3'][:3] == [5200, 5201, 5202]


def test_quicktest_refuses_a_stored_reversed_range(app, send):
    web.servers.save_servers([{'host': HOST, 'port': 5200, 'port_end': 1, 'favorite': True}])

    assert quicktest(send) == [('quicktest_error', {'message_key': 'srv.invalid_target'})]
