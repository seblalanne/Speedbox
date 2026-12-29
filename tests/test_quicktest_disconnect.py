"""The QuickTest goes on without the browser that started it; any tab follows and stops it."""
import subprocess

import pytest
from conftest import FakeProcess, read_fixture, saved_results

import web.runtime
import web.servers
from quicktest import sequence

SERVER = '192.0.2.10'


class Scripted(FakeProcess):
    """Process answering at once; `during` runs while its output is awaited."""

    def __init__(self, during, **output):
        super().__init__(**output)
        self.alive, self.during, self.signals = True, during, []

    def communicate(self, timeout=None):
        self.during(self)
        self.alive = False
        return super().communicate()

    def poll(self):
        return None if self.alive else self.returncode

    def terminate(self):
        self.signals.append('terminate')
        self.alive = False


@pytest.fixture(autouse=True)
def favorite(app):
    web.servers.save_servers([{'name': 'Lab', 'host': SERVER, 'port': 5201, 'favorite': True}])


def browser(app):
    return app.socketio.test_client(app.app)


@pytest.fixture
def quicktest(app, monkeypatch):
    """Install the fake commands; `during(number, process)` runs inside each of them."""
    processes = []

    def install(during=lambda number, process: None):
        def popen(cmd, **kwargs):
            if cmd[0] == 'mtr':
                output = read_fixture('mtr_json_loopback.json')
            else:
                output = read_fixture('udp_upload.json' if '-u' in cmd else 'tcp_upload.json')
            number = len(processes) + 1
            processes.append(Scripted(lambda process: during(number, process), stdout=output,
                                      text=kwargs.get('text', False)))
            return processes[-1]

        monkeypatch.setattr(subprocess, 'Popen', popen)
        return processes

    return install


def received(client, name):
    return [m['args'][0] for m in client.get_received() if m['name'] == name]


def assert_all_released(app, processes):
    assert not web.runtime.jobs.has_active()
    assert web.runtime.throughput_lock.acquire(blocking=False)
    web.runtime.throughput_lock.release()
    assert all(not process.alive for process in processes)


def test_closing_the_page_leaves_the_quicktest_running(app, quicktest):
    client = browser(app)

    def leave(number, process):
        if number == 1:
            client.disconnect()

    processes = quicktest(leave)

    client.emit('start_quicktest', {'test_name': 'away', 'target_bitrate': 100})

    assert len(processes) == 9 and all(p.signals == [] for p in processes)
    assert len(saved_results(app)) == 7
    assert_all_released(app, processes)


def test_another_tab_sees_the_progress_and_receives_what_follows(app, quicktest):
    starter, seen = browser(app), {}

    def join(number, process):
        if number == 5:
            starter.disconnect()
            seen['tab'] = browser(app)
            seen['tab'].emit('quicktest_sync')

    quicktest(join)

    starter.emit('start_quicktest', {'test_name': 'follow', 'target_bitrate': 100})

    messages = seen['tab'].get_received()
    state = next(m['args'][0] for m in messages if m['name'] == 'quicktest_state')
    names = [name for name, _ in state['events']]
    assert state['running'] is True and names[0] == 'quicktest_started'
    done = [p for n, p in state['events'] if n == 'quicktest_step' and p['status'] == 'done']
    assert [p['step'] for p in done] == [1, 2]
    assert [m['name'] for m in messages][-1] == 'quicktest_complete'


def test_another_tab_can_stop_it(app, quicktest):
    starter, seen = browser(app), {}

    def stop(number, process):
        if number == 3:
            starter.disconnect()
            seen['tab'] = browser(app)
            seen['tab'].emit('stop_quicktest')

    processes = quicktest(stop)

    starter.emit('start_quicktest', {'test_name': 'stop', 'target_bitrate': 100})

    assert len(processes) == 3 and processes[2].signals == ['terminate']
    assert received(seen['tab'], 'quicktest_stopped') == [{}]
    assert len(saved_results(app)) == 1  # the step done before stays in the history
    assert_all_released(app, processes)


def test_a_second_quicktest_is_refused_with_its_own_message(app, quicktest):
    first, seen = browser(app), {}

    def second(number, process):
        if number == 1:
            other = browser(app)
            other.emit('start_quicktest', {'test_name': 'two', 'target_bitrate': 100})
            seen['errors'] = received(other, 'quicktest_error')

    processes = quicktest(second)

    first.emit('start_quicktest', {'test_name': 'one', 'target_bitrate': 100})

    assert seen['errors'] == [{'message_key': 'srv.quicktest_running'}]
    assert len(processes) == 9


def test_without_a_quicktest_the_state_is_idle(app):
    client = browser(app)

    client.emit('quicktest_sync')

    assert received(client, 'quicktest_state') == [{'running': False, 'events': []}]


def test_a_crash_of_the_sequence_frees_everything_and_is_announced(app, quicktest, monkeypatch):
    client = browser(app)
    quicktest()

    def crash(run, steps):
        raise RuntimeError('boom')

    monkeypatch.setattr(sequence, 'run_sequence', crash)

    with pytest.raises(RuntimeError):
        client.emit('start_quicktest', {'test_name': 'crash', 'target_bitrate': 100})

    assert received(client, 'quicktest_stopped') == [{}]
    assert not web.runtime.quicktest_live.running
    assert_all_released(app, [])


@pytest.mark.parametrize('event, payload', [('start_iperf3', {'server': SERVER}),
                                            ('run_mtr', {'host': SERVER})])
def test_the_other_tests_still_stop_with_their_page(app, quicktest, event, payload):
    client = browser(app)
    processes = quicktest(lambda number, process: client.disconnect())

    client.emit(event, payload)

    assert processes[0].signals == ['terminate']


def test_what_is_replayed_stays_bounded():
    from quicktest.broadcast import QuickTestBroadcast

    sent = []
    live = QuickTestBroadcast(lambda name, payload: sent.append(name))
    live.begin()
    live.emit('quicktest_started', {})
    for second in range(30):
        live.emit('quicktest_countdown', {'step': 1, 'elapsed': second})
        live.emit('quicktest_interval', {'step': 1, 'second': second})
    live.emit('quicktest_port_retry', {'step': 1})

    names = [name for name, _ in live.state()['events']]
    assert names.count('quicktest_countdown') == 1 and names.count('quicktest_interval') == 30

    live.emit('quicktest_step', {'step': 1, 'status': 'done'})

    assert [name for name, _ in live.state()['events']] == ['quicktest_started', 'quicktest_step']
    assert len(sent) == 63
    live.end()
    assert live.state() == {'running': False, 'events': []}
