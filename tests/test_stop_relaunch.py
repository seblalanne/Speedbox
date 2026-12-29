"""A test stopped then launched again at once: the screen must never be left frozen."""
import subprocess

import gevent
import pytest
from conftest import FakeProcess, read_fixture

import web.runtime
import web.servers

SERVER = '192.0.2.10'


class Watched(FakeProcess):
    """Process alive until stopped; `during` runs while its output is awaited."""

    def __init__(self, during=lambda: None, on_terminate=lambda: None, **output):
        super().__init__(**output)
        self.alive, self.during, self.on_terminate = True, during, on_terminate
        self.signals = []

    def communicate(self, timeout=None):
        self.during()
        self.alive = False
        return super().communicate()

    def poll(self):
        return None if self.alive else self.returncode

    def terminate(self):
        self.signals.append('terminate')
        self.on_terminate()
        self.alive = False


@pytest.fixture(autouse=True)
def favorite(app):
    web.servers.save_servers([{'name': 'Lab', 'host': SERVER, 'port': 5201, 'favorite': True}])


@pytest.fixture
def client(app):
    return app.socketio.test_client(app.app)


def answer(cmd, **kwargs):
    if cmd[0] == 'mtr':
        output = read_fixture('mtr_json_loopback.json')
    else:
        output = read_fixture('udp_upload.json' if '-u' in cmd else 'tcp_upload.json')
    return FakeProcess(stdout=output, text=kwargs.get('text', False))


def stop_and_relaunch(client, stop_event, start_event, payload, launched):
    """What a quick user does while the stopped test is still winding down."""
    client.emit(stop_event)
    launched.append(gevent.spawn(client.emit, start_event, payload))
    gevent.sleep(0)


def test_a_quicktest_relaunched_right_after_stop_starts(app, client, monkeypatch):
    launched = []
    monkeypatch.setattr(subprocess, 'Popen', answer)

    def during_a_pause(seconds=0):
        if not launched:
            stop_and_relaunch(client, 'stop_quicktest', 'start_quicktest',
                              {'test_name': 'again'}, launched)

    monkeypatch.setattr(app.socketio, 'sleep', during_a_pause)

    client.emit('start_quicktest', {'test_name': 'first'})
    launched[0].join(timeout=10)

    names = [m['name'] for m in client.get_received()]
    assert 'quicktest_error' not in names
    assert names.count('quicktest_started') == 2
    assert names.count('quicktest_complete') == 1
    assert names.index('quicktest_stopped') < len(names) - names[::-1].index('quicktest_started')
    assert not web.runtime.jobs.has_active() and not web.runtime.throughput_lock.locked()


def test_a_manual_test_relaunched_right_after_stop_starts(app, client, monkeypatch):
    launched = []

    def during_the_first_run():
        if not launched:
            stop_and_relaunch(client, 'stop_iperf3', 'start_iperf3', {'server': SERVER},
                              launched)

    monkeypatch.setattr(subprocess, 'Popen', lambda cmd, **kw: Watched(
        during_the_first_run, stdout=read_fixture('tcp_upload.json')))

    client.emit('start_iperf3', {'server': SERVER})
    launched[0].join(timeout=10)

    names = [m['name'] for m in client.get_received()]
    assert 'iperf3_error' not in names
    assert names.count('iperf3_complete') == 1


def test_a_stopped_quicktest_is_not_told_as_running(app, client, monkeypatch):
    states = []
    monkeypatch.setattr(subprocess, 'Popen', answer)

    def during_a_pause(seconds=0):
        if not states:
            other = app.socketio.test_client(app.app)
            other.emit('stop_quicktest')
            other.get_received()
            other.emit('quicktest_sync')
            states.extend(m['args'][0] for m in other.get_received()
                          if m['name'] == 'quicktest_state')

    monkeypatch.setattr(app.socketio, 'sleep', during_a_pause)

    client.emit('start_quicktest', {'test_name': 'first'})

    assert states == [{'running': False, 'events': []}]


def test_the_stop_is_announced_before_the_processes_end(app, client, monkeypatch):
    """Announced after, it could close the window of the test launched in the meantime."""
    seen_when_killed = []

    def on_terminate():
        seen_when_killed.extend(m['name'] for m in client.get_received())

    monkeypatch.setattr(subprocess, 'Popen', lambda cmd, **kw: Watched(
        lambda: client.emit('stop_quicktest'), on_terminate, text=False,
        stdout=read_fixture('mtr_json_loopback.json')))

    client.emit('start_quicktest', {'test_name': 'order'})

    assert 'quicktest_stopped' in seen_when_killed


def give_up(client, stop_event, how):
    """Stop again, or leave, while the relaunched test is still waiting."""
    if how == 'stop':
        client.emit(stop_event)
    else:
        client.disconnect()


@pytest.mark.parametrize('how', ['stop', 'disconnect'])
def test_a_manual_relaunch_given_up_while_waiting_does_not_start(app, client, monkeypatch, how):
    launched, commands = [], []

    def during_the_first_run():
        if not launched:
            stop_and_relaunch(client, 'stop_iperf3', 'start_iperf3', {'server': SERVER},
                              launched)
            give_up(client, 'stop_iperf3', how)

    def popen(cmd, **kwargs):
        commands.append(cmd)
        return Watched(during_the_first_run, stdout=read_fixture('tcp_upload.json'))

    monkeypatch.setattr(subprocess, 'Popen', popen)

    client.emit('start_iperf3', {'server': SERVER})
    launched[0].join(timeout=10)

    assert launched[0].ready() and len(commands) == 1
    assert not web.runtime.jobs.has_active() and not web.runtime.throughput_lock.locked()


@pytest.mark.parametrize('how', ['stop', 'disconnect'])
def test_a_quicktest_relaunch_given_up_while_waiting_does_not_start(
        app, client, monkeypatch, how):
    launched, commands = [], []
    started = []
    original = web.runtime.quicktest_live.begin
    monkeypatch.setattr(web.runtime.quicktest_live, 'begin', lambda: started.append(1) or original())
    monkeypatch.setattr(subprocess, 'Popen',
                        lambda cmd, **kw: commands.append(cmd) or answer(cmd, **kw))

    def during_a_pause(seconds=0):
        if not launched:
            stop_and_relaunch(client, 'stop_quicktest', 'start_quicktest',
                              {'test_name': 'again'}, launched)
            give_up(client, 'stop_quicktest', how)

    monkeypatch.setattr(app.socketio, 'sleep', during_a_pause)

    client.emit('start_quicktest', {'test_name': 'first'})
    launched[0].join(timeout=10)

    assert launched[0].ready() and started == [1] and len(commands) == 1
    assert not web.runtime.jobs.has_active() and not web.runtime.throughput_lock.locked()
