"""Lot 2: process life cycle, single throughput test, stop and disconnect."""
import subprocess
import sys

import pytest
from conftest import FakeProcess, read_fixture, saved_results

import web.runtime
import web.servers
from core.jobs import JobRegistry, communicate_with_progress

SERVER = '192.0.2.10'
REAL_POPEN = subprocess.Popen


class Running(FakeProcess):
    """Process alive until it is stopped; `during` runs while its output is awaited."""

    def __init__(self, during=lambda: None, **output):
        super().__init__(**output)
        self.alive, self.during, self.signals = True, during, []

    def communicate(self, timeout=None):
        self.during()
        self.alive = False
        return super().communicate()

    def poll(self):
        return None if self.alive else self.returncode

    def terminate(self):
        self.signals.append('terminate')
        self.alive = False

    def kill(self):
        self.signals.append('kill')
        self.alive = False


def names(client):
    return [message['name'] for message in client.get_received()]


@pytest.fixture
def client(app):
    return app.socketio.test_client(app.app)


@pytest.fixture
def favorite(app):
    web.servers.save_servers([{'name': 'Lab', 'host': SERVER, 'port': 5201, 'favorite': True}])


@pytest.mark.parametrize('text', [False, True])
def test_a_large_output_is_read_while_the_process_runs(text):
    script = ('import sys, time\n'
              'for stream in (sys.stdout, sys.stderr):\n'
              '    stream.write("x" * 500000); stream.flush()\n'
              'time.sleep(1.5); sys.stdout.write("end")')
    process = REAL_POPEN([sys.executable, '-c', script], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=text)
    ticks = []

    stdout, stderr = communicate_with_progress(process, 20, ticks.append)

    assert (len(stdout), len(stderr), process.returncode) == (500003, 500000, 0)
    assert ticks and ticks[0] == 1


def test_stopping_a_job_releases_the_reader_of_its_process():
    job = JobRegistry().add('a', 'iperf3')
    job.attach(REAL_POPEN([sys.executable, '-c', 'import time; time.sleep(60)'],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE))

    communicate_with_progress(job.process, 20, lambda elapsed: job.stop())

    assert job.process.returncode != 0


def test_a_process_is_killed_at_the_timeout():
    process = REAL_POPEN([sys.executable, '-c', 'import time; time.sleep(60)'],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    with pytest.raises(subprocess.TimeoutExpired):
        communicate_with_progress(process, 1, lambda elapsed: None)

    assert process.poll() is not None


def test_stopping_one_kind_leaves_the_other_running():
    registry = JobRegistry()
    ping, mtr = registry.add('a', 'ping'), registry.add('a', 'mtr')
    other = registry.add('b', 'ping')
    for job in (ping, mtr, other):
        job.attach(Running())

    assert registry.stop('a', ('ping',)) == [ping]
    assert (ping.stopped, mtr.stopped, other.stopped) == (True, False, False)
    assert mtr.process.poll() is None


def test_a_process_attached_after_the_stop_is_stopped_at_once():
    job = JobRegistry().add('a', 'mtr')
    job.stop()
    process = Running()

    job.attach(process)

    assert process.signals == ['terminate']


def test_a_stubborn_process_is_killed():
    class Stubborn(Running):
        def terminate(self):
            self.signals.append('terminate')

        def wait(self, timeout=None):
            if timeout:
                raise subprocess.TimeoutExpired('x', timeout)
            return 0

    job = JobRegistry().add('a', 'iperf3')
    job.attach(Stubborn())

    job.stop()

    assert job.process.signals == ['terminate', 'kill']


def test_only_one_throughput_test_at_a_time(app, client, favorite, monkeypatch):
    refused = []

    def second_browser():
        other = app.socketio.test_client(app.app)
        other.emit('start_iperf3', {'server': SERVER})
        other.emit('start_quicktest', {})
        refused.extend((m['name'], m['args'][0]) for m in other.get_received())

    output = read_fixture('tcp_upload.json')
    monkeypatch.setattr(subprocess, 'Popen',
                        lambda cmd, **kw: Running(second_browser, stdout=output))

    client.emit('start_iperf3', {'server': SERVER})

    busy = {'message_key': 'srv.test_busy'}
    assert refused == [('iperf3_error', busy), ('quicktest_error', busy)]
    assert 'iperf3_complete' in names(client)
    client.emit('start_iperf3', {'server': SERVER})
    assert 'iperf3_complete' in names(client)


def test_stop_ends_a_manual_test_without_completion_or_error(app, client, monkeypatch):
    process = Running(lambda: client.emit('stop_iperf3'), stdout='', returncode=1)
    monkeypatch.setattr(subprocess, 'Popen', lambda cmd, **kw: process)

    client.emit('start_iperf3', {'server': SERVER})

    assert names(client) == ['iperf3_started', 'iperf3_stopped']
    assert process.signals == ['terminate']
    assert saved_results(app) == {}


def test_stop_during_the_interval_replay_is_not_reported_as_complete(
        app, client, fake_popen, monkeypatch):
    fake_popen(lambda cmd: {'stdout': read_fixture('tcp_upload.json')})
    monkeypatch.setattr(app.socketio, 'sleep', lambda s=0: client.emit('stop_iperf3'))

    client.emit('start_iperf3', {'server': SERVER})

    assert 'iperf3_complete' not in names(client)
    assert saved_results(app) == {}


@pytest.mark.parametrize('step_output', ['', read_fixture('mtr_json_loopback.json')])
def test_stop_ends_a_quicktest_without_completion_or_error(
        app, client, favorite, monkeypatch, step_output):
    process = Running(lambda: client.emit('stop_quicktest'), stdout=step_output,
                      text=False)
    monkeypatch.setattr(subprocess, 'Popen', lambda cmd, **kw: process)

    client.emit('start_quicktest', {})

    received = [m for m in client.get_received()
                if m['name'] not in ('quicktest_countdown', 'quicktest_mtr')]
    assert [m['name'] for m in received] == [
        'quicktest_started', 'quicktest_step', 'quicktest_stopped']
    assert received[1]['args'][0]['status'] == 'running'
    assert saved_results(app) == {}


@pytest.mark.parametrize('event, payload', [
    ('start_iperf3', {'server': SERVER}),
    ('run_mtr', {'host': SERVER}),
])
def test_disconnecting_stops_the_running_process(
        app, client, favorite, monkeypatch, event, payload):
    process = Running(client.disconnect)
    monkeypatch.setattr(subprocess, 'Popen', lambda cmd, **kw: process)

    client.emit(event, payload)

    assert process.signals == ['terminate']
    assert saved_results(app) == {}


def test_a_ping_leaves_the_mtr_of_the_same_session_alone(app, client, monkeypatch):
    started = []

    def ping_meanwhile():
        client.emit('run_ping', {'host': SERVER})

    def popen(cmd, **kw):
        if cmd[0] == 'ping':
            started.append(Running(stdout='1 packets transmitted, 1 received, 0% loss\n'))
        else:
            started.insert(0, Running(ping_meanwhile,
                                      stdout=read_fixture('mtr_json_loopback.json')))
        return started[-1] if cmd[0] == 'ping' else started[0]

    monkeypatch.setattr(subprocess, 'Popen', popen)

    client.emit('run_mtr', {'host': SERVER})

    assert started[0].signals == []
    assert 'mtr_result' in names(client)


@pytest.mark.parametrize('tool, stopped', [('ping', ['ping']), (None, ['mtr', 'ping'])])
def test_stop_diagnostic_targets_the_requested_tool(app, client, tool, stopped):
    jobs = {kind: web.runtime.jobs.add(sid_of(app, client), kind) for kind in ('ping', 'mtr')}

    client.emit('stop_diagnostic', *([{'tool': tool}] if tool else []))

    assert sorted(k for k, job in jobs.items() if job.stopped) == stopped
    assert sorted(m['args'][0]['tool'] for m in client.get_received()) == stopped
    for job in jobs.values():
        web.runtime.jobs.remove(job)


def sid_of(app, client):
    return app.socketio.server.manager.sid_from_eio_sid(client.eio_sid, '/')


def test_a_stopped_ping_is_neither_saved_nor_completed(app, client, monkeypatch):
    class Lines:
        def readline(self):
            client.emit('stop_diagnostic', {'tool': 'ping'})
            self.readline = lambda: ''
            return '1 packets transmitted, 1 received, 0% packet loss\n'

    process = Running()
    process.stdout = Lines()
    monkeypatch.setattr(subprocess, 'Popen', lambda cmd, **kw: process)

    client.emit('run_ping', {'host': SERVER})

    assert names(client) == ['diag_stopped', 'ping_output']
    assert saved_results(app) == {}


def saved_before_replay(app, client, fake_popen, monkeypatch, interrupt):
    fake_popen(lambda cmd: {'stdout': read_fixture('tcp_upload.json')})
    seen = []

    def during_replay(seconds=0):
        seen.append(len(saved_results(app)))
        interrupt()

    monkeypatch.setattr(app.socketio, 'sleep', during_replay)
    client.emit('start_iperf3', {'server': SERVER})
    return seen


def test_the_result_is_saved_before_the_intervals_are_replayed(
        app, client, fake_popen, monkeypatch):
    seen = saved_before_replay(app, client, fake_popen, monkeypatch, lambda: None)

    assert seen[0] == 1 and len(saved_results(app)) == 1


def test_the_replay_does_not_hold_the_link(app, client, fake_popen, monkeypatch):
    """No other test may start before it ends: it only lets the others breathe."""
    pauses = []
    fake_popen(lambda cmd: {'stdout': read_fixture('tcp_upload.json')})
    monkeypatch.setattr(app.socketio, 'sleep', lambda seconds=0: pauses.append(seconds))

    client.emit('start_iperf3', {'server': SERVER})

    assert pauses and sum(pauses) == 0


def test_disconnecting_during_the_replay_keeps_the_result(app, client, fake_popen, monkeypatch):
    def leave():
        if client.is_connected():
            client.disconnect()

    saved_before_replay(app, client, fake_popen, monkeypatch, leave)

    assert len(saved_results(app)) == 1
