"""What the QuickTest tells the browser while it runs: plan, phases, retries."""
import subprocess

import pytest
from conftest import FakeProcess, read_fixture

import web.servers

HOST = '192.0.2.10'


@pytest.fixture(autouse=True)
def favorite_server(app):
    web.servers.save_servers([{'name': 'Lab', 'host': HOST, 'port': 5300, 'favorite': True}])


class Slow(FakeProcess):
    """Process that needs `ticks` seconds before its output is ready."""

    def __init__(self, ticks, **output):
        super().__init__(**output)
        self.ticks = ticks

    def communicate(self, timeout=None):
        if self.ticks:
            self.ticks -= 1
            raise subprocess.TimeoutExpired('slow', timeout)
        return super().communicate()


def install(monkeypatch, ticks=0, broken_udp=False):
    def popen(cmd, **kwargs):
        if cmd[0] == 'mtr':
            output = read_fixture('mtr_json_loopback.json')
        elif broken_udp and '-u' in cmd:
            output = 'garbage'
        else:
            output = read_fixture('udp_upload.json' if '-u' in cmd else 'tcp_upload.json')
        return Slow(ticks, stdout=output, text=kwargs.get('text', False))

    monkeypatch.setattr(subprocess, 'Popen', popen)


def of(events, name):
    return [data for event, data in events if event == name]


def run(send):
    return send('start_quicktest', {'test_name': 't', 'target_bitrate': 100})


def test_the_start_describes_every_step(app, send, monkeypatch):
    web.servers.save_servers([{'name': 'A', 'host': HOST, 'favorite': True},
                      {'name': 'B', 'host': '192.0.2.11', 'favorite': True}])
    install(monkeypatch)

    started = of(run(send), 'quicktest_started')[0]

    assert started['total_steps'] == 14 and started['pause_seconds'] == 10
    assert started['plan'][:4] == [
        {'server_index': 0, 'server_name': 'A', 'kind': kind, 'name': name,
         'duration': 60, 'streams': streams, **direction}
        for kind, name, streams, direction in (
            ('mtr', 'MTR', 1, {}), ('udp', 'UDP 100M ↑', 1, {'direction': 'upload'}),
                                    ('udp', 'UDP 100M ↓', 1, {'direction': 'download'}),
            ('tcp', 'TCP x1 ↑', 1, {'direction': 'upload'}))]
    assert [step['server_index'] for step in started['plan']] == [0] * 7 + [1] * 7


@pytest.mark.parametrize('step, has_remaining', [(1, False), (2, True)])
def test_a_measure_counts_time_then_says_it_is_calculating(
        send, monkeypatch, step, has_remaining):
    install(monkeypatch, ticks=62)

    ticks = [d for d in of(run(send), 'quicktest_countdown') if d['step'] == step]
    measure = [d for d in ticks if d['phase'] == 'measure']
    calculating = [d for d in ticks if d['phase'] == 'calculating']

    assert [d['elapsed'] for d in measure] == list(range(60))
    assert ('remaining' in measure[0]) is has_remaining
    assert len(calculating) == 1 and calculating[0]['elapsed'] == 60


def test_a_pause_counts_down_to_the_next_step(send, monkeypatch):
    install(monkeypatch)

    pauses = [d for d in of(run(send), 'quicktest_countdown')
              if d['phase'] == 'pause' and d['step'] == 1]

    assert [d['remaining'] for d in pauses] == list(range(10, 0, -1))


def test_a_failed_attempt_says_whether_it_is_retried(send, monkeypatch):
    install(monkeypatch, broken_udp=True)

    events = run(send)

    errors = [d for d in of(events, 'quicktest_step') if d['status'] == 'error']
    assert [(d['attempts'], d['will_retry']) for d in errors] == [
        (3, True), (3, True), (3, False)] * 2
    retries = [d for d in of(events, 'quicktest_countdown') if d['phase'] == 'retry']
    assert len(retries) == 40 and {d['step'] for d in retries} == {2, 3}
