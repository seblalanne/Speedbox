"""The QuickTest measures the path while UDP loads it, and never leaves that MTR running."""
import json
import subprocess

import gevent
import pytest
from conftest import FakeProcess, read_fixture, saved_results

import quicktest.mtr
import web.runtime
import web.servers
from quicktest import path_comparison
from storage import results_store

HOST = '192.0.2.10'
LOADED = ['mtr', '--raw', '-e', '-b', '-c', '59', '-m', '20', '-G', '1', HOST]


@pytest.fixture(autouse=True)
def favorite_server(app):
    web.servers.save_servers([{'name': 'Lab', 'host': HOST, 'port': 5300, 'favorite': True}])


def hub(number, host, loss=0.0, avg=1.0):
    return {'count': number, 'host': host, 'Loss%': loss, 'Snt': 50, 'Avg': avg}


def mtr_json(*hubs):
    return json.dumps({'report': {'mtr': {'src': 'box', 'dst': HOST, 'tests': 59},
                                  'hubs': list(hubs)}})


class Trace(FakeProcess):
    """An MTR that runs until it is ended, or until it has been waited for `ticks` seconds."""

    def __init__(self, ticks=0, **output):
        super().__init__(text=False, **output)
        self.ticks, self.signals, self.returncode_at_end = ticks, [], self.returncode
        self.returncode = None

    def communicate(self, timeout=None):
        if self.returncode is None and self.ticks:
            self.ticks -= 1
            gevent.sleep(0.01)  # a second of a real mtr: the others run meanwhile
            raise subprocess.TimeoutExpired('mtr', timeout)
        if self.returncode is None:
            self.returncode = self.returncode_at_end
        return super().communicate()

    def terminate(self):
        self.signals.append('terminate')
        self.returncode = -15


def iperf_output(cmd):
    return read_fixture('udp_upload.json' if '-u' in cmd else 'tcp_upload.json')


def install(monkeypatch, iperf=None, loaded=None):
    """Fake processes. `iperf(cmd)` and `loaded(number)` may replace a default."""
    commands, traces = [], []

    def popen(cmd, **kwargs):
        commands.append(cmd)
        if cmd[0] == 'mtr':
            if '-G' not in cmd:
                return FakeProcess(mtr_json(hub(1, 'gw'), hub(2, HOST, avg=10)), text=False)
            trace = loaded(len(traces)) if loaded else Trace(
                stdout=mtr_json(hub(1, 'gw'), hub(2, HOST, loss=8, avg=45)))
            traces.append(trace)
            return trace
        replaced = iperf(cmd) if iperf else None
        return replaced or FakeProcess(iperf_output(cmd), text=False)

    monkeypatch.setattr(subprocess, 'Popen', popen)
    return commands, traces


def run(send):
    return send('start_quicktest', {'test_name': 't', 'target_bitrate': 100})


def steps(events, status='done'):
    return [d for n, d in events if n == 'quicktest_step' and d['status'] == status]


def results(events):
    return {d['step']: d['result'] for d in steps(events)}


def test_each_direction_follows_the_other_and_udp_is_traced(send, monkeypatch):
    commands, _ = install(monkeypatch)

    events = run(send)

    started = next(d for n, d in events if n == 'quicktest_started')['plan']
    assert [s['name'] for s in started] == [
        'MTR', 'UDP 100M ↑', 'UDP 100M ↓', 'TCP x1 ↑', 'TCP x1 ↓',
        'TCP x4 @25M ↑', 'TCP x4 @25M ↓']
    assert [s.get('direction') for s in started] == [None] + ['upload', 'download'] * 3
    order = ['-R' in c if c[0] == 'iperf3' else c[0] for c in commands]
    assert order == ['mtr', 'mtr', False, 'mtr', True, False, True, False, True]
    assert [c for c in commands if '-G' in c and '--raw' in c] == [LOADED, LOADED]


def test_the_result_compares_the_path_at_rest_and_under_both_loads(app, send, monkeypatch):
    install(monkeypatch)

    found = results(run(send))

    assert found[2]['loaded_mtr']['hubs'][-1]['loss'] == 8
    assert set(found[2]['path_comparison']['destination']) == {'idle', 'upload'}
    end = found[3]['path_comparison']['destination']
    assert end['idle'] == {'hop': 2, 'host': HOST, 'ip': HOST, 'loss': 0.0,
                           'loss_class': 'good', 'avg': 10}
    assert end['download']['loss_delta'] == 8 and end['download']['avg_delta'] == 35
    assert end['upload']['worse_loss'] and end['upload']['worse_delay']
    assert [row['hop'] for row in found[3]['path_comparison']['hops']] == [1, 2]
    assert 'loaded_mtr' not in found[4] and 'path_comparison' not in found[4]
    stored = {r['step']: r for r in saved_results(app).values()}
    assert stored[3]['path_comparison'] == found[3]['path_comparison']


def test_result_files_name_their_direction(app, send, monkeypatch):
    install(monkeypatch)

    run(send)

    ends = sorted(name.rsplit('Z_', 1)[-1] for name in saved_results(app) if 'iperf3' in name)
    assert ends == ['step2_up.json', 'step3_down.json', 'step4_up.json', 'step5_down.json',
                    'step6_up.json', 'step7_down.json']


@pytest.mark.parametrize('trace, message', [
    ({'stdout': '', 'stderr': 'no route', 'returncode': 1}, 'no route'),
    ({'stdout': 'garbage'}, 'invalid MTR report'),
])
def test_a_failing_loaded_mtr_keeps_the_rate(send, monkeypatch, trace, message):
    install(monkeypatch, loaded=lambda number: Trace(**trace))

    found = results(run(send))

    assert found[2]['upload_mbps'] == 20.01
    assert found[2]['loaded_mtr']['error'] == message
    errors = found[3]['path_comparison']['errors']
    assert [errors[phase]['error'] for phase in ('upload', 'download')] == [message] * 2


def test_an_mtr_that_cannot_start_keeps_the_rate(send, monkeypatch):
    def missing(number):
        raise FileNotFoundError('mtr not found')

    install(monkeypatch, loaded=missing)

    found = results(run(send))

    assert found[2]['upload_mbps'] == 20.01 and 'mtr not found' in found[2]['loaded_mtr']['error']


def test_an_mtr_that_hangs_is_ended_soon_after_the_measure(app, send, monkeypatch):
    monkeypatch.setattr(quicktest.mtr, 'LOADED_MTR_WAIT_SECONDS', 0.05)
    _, traces = install(monkeypatch, loaded=lambda number: Trace(ticks=10_000))

    found = results(run(send))

    assert found[2]['loaded_mtr']['error'] == 'timeout'
    assert [t.signals for t in traces] == [['terminate'], ['terminate']]
    assert traces[0].ticks > 9_900


def test_a_new_attempt_keeps_only_its_own_mtr(app, send, monkeypatch):
    attempts = []

    def iperf(cmd):
        if '-u' in cmd and '-R' not in cmd:
            attempts.append(cmd)
            if len(attempts) == 1:
                return FakeProcess('{"error": "unable to read from stream socket"}', text=False)
        return None

    def loaded(number):
        output = mtr_json(hub(1, HOST, avg=100 + number))
        return Trace(ticks=10_000 if number == 0 else 0, stdout=output)

    _, traces = install(monkeypatch, iperf=iperf, loaded=loaded)

    found = results(run(send))

    assert traces[0].signals == ['terminate'] and traces[0].ticks > 9_900
    assert found[2]['loaded_mtr']['hubs'][0]['avg'] == 101
    assert len(traces) == 3


def test_a_busy_port_ends_its_mtr(app, send, monkeypatch):
    web.servers.save_servers([{'name': 'Lab', 'host': HOST, 'port': '5300-5301', 'favorite': True}])

    def iperf(cmd):
        if '5300' in cmd:
            return FakeProcess('{"error": "the server is busy running a test"}', text=False)
        return None

    def loaded(number):
        return Trace(ticks=10_000 if number % 2 == 0 else 0, stdout=mtr_json(hub(1, HOST)))

    _, traces = install(monkeypatch, iperf=iperf, loaded=loaded)

    found = results(run(send))

    assert [t.signals for t in traces] == [['terminate'], [], ['terminate'], []]
    assert 'error' not in found[2]['loaded_mtr']


def test_an_unreachable_server_leaves_no_mtr(app, send, monkeypatch):
    refused = '{"error": "unable to connect to server: Connection refused"}'
    _, traces = install(monkeypatch, iperf=lambda cmd: FakeProcess(refused, text=False),
                        loaded=lambda number: Trace(ticks=10_000))

    run(send)

    assert len(traces) == 6 and all(t.signals == ['terminate'] for t in traces)
    assert not web.runtime.jobs.has_active()


def test_stopping_the_quicktest_ends_the_loaded_mtr(app, monkeypatch):
    client = app.socketio.test_client(app.app)

    class Stopping(FakeProcess):
        def communicate(self, timeout=None):
            client.emit('stop_quicktest')
            return super().communicate()

    def iperf(cmd):
        return Stopping(iperf_output(cmd), text=False)

    _, traces = install(monkeypatch, iperf=iperf, loaded=lambda number: Trace(ticks=10_000))

    client.emit('start_quicktest', {})

    assert [t.signals for t in traces] == [['terminate']] and traces[0].ticks > 9_900
    assert not web.runtime.jobs.has_active()
    assert [r['type'] for r in saved_results(app).values()] == ['mtr']


def test_a_page_leaving_does_not_end_the_loaded_mtr(app, monkeypatch):
    client = app.socketio.test_client(app.app)

    class Leaving(FakeProcess):
        def communicate(self, timeout=None):
            if client.is_connected():
                client.disconnect()
            return super().communicate()

    def iperf(cmd):
        return Leaving(iperf_output(cmd), text=False)

    _, traces = install(monkeypatch, iperf=iperf)

    client.emit('start_quicktest', {})

    assert len(traces) == 2 and all(t.signals == [] for t in traces)


def test_the_history_judges_the_loaded_hops_again(tmp_path):
    lossy = {'hop': 1, 'loss': 50, 'avg': 1, 'loss_class': 'good'}
    results_store.save(str(tmp_path), 'iperf3', {'loaded_mtr': {'hubs': [lossy]}})

    record = results_store.load(str(tmp_path))[0]

    assert record['loaded_mtr']['hubs'][0]['loss_class'] == 'critical'


def test_a_silent_destination_has_no_latency():
    idle = {'hubs': [{'hop': 1, 'hostname': 'a', 'ip': 'a', 'loss': 0, 'avg': 5}]}
    loaded = {'hubs': [{'hop': 1, 'hostname': '???', 'ip': '???', 'loss': 100, 'avg': 0}]}

    end = path_comparison.compare({'idle': idle, 'upload': loaded})['destination']

    assert end['upload']['avg'] is None and end['upload']['comparable'] is False


def test_without_a_path_at_rest_nothing_is_compared_to_it():
    loaded = {'hubs': [{'hop': 1, 'hostname': 'a', 'ip': 'a', 'loss': 0, 'avg': 5}]}

    found = path_comparison.compare({'download': loaded})

    assert 'loss_delta' not in found['destination']['download']
    assert found['hops'][0]['download']['avg'] == 5
