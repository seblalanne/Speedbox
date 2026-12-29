"""The QuickTest with an iperf3 that streams its intervals, and without."""
import json
import re
import subprocess
from pathlib import Path

import pytest
from conftest import FakeProcess, read_fixture, saved_results
from test_iperf_stream import as_stream

import core.settings
import web.servers
from measure import iperf_stream

HOST = '192.0.2.10'
TIMES = re.compile(r'\d{8}_\d{6}')


@pytest.fixture(autouse=True)
def favorite_server(app):
    web.servers.save_servers([{'name': 'Lab', 'host': HOST, 'port': 5300, 'favorite': True}])


def report_of(cmd):
    return json.loads(read_fixture('udp_server_output.json' if '-u' in cmd else 'tcp_upload.json'))


def install(monkeypatch, app, streaming, answer=None):
    """Fake mtr and iperf3; `answer(cmd)` may replace the output of one iperf3 run."""
    commands = []
    monkeypatch.setattr(iperf_stream, 'supported', lambda: streaming)

    def popen(cmd, **kwargs):
        commands.append(cmd)
        if cmd[0] == 'mtr':
            return FakeProcess(read_fixture('mtr_json_loopback.json'), text=kwargs.get('text', False))
        replaced = answer(cmd) if answer else None
        if replaced is not None:
            return FakeProcess(text=False, **replaced)
        report = report_of(cmd)
        output = as_stream(report) if '--json-stream' in cmd else json.dumps(report)
        return FakeProcess(output, text=False)

    monkeypatch.setattr(subprocess, 'Popen', popen)
    return commands


def run(send):
    return send('start_quicktest', {'test_name': 't', 'target_bitrate': 100})


def of(events, name):
    return [data for event, data in events if event == name]


def stable(value):
    """Without what depends on the time of the run."""
    text = json.dumps(value, sort_keys=True)
    return TIMES.sub('TS', re.sub(r'"(timestamp|quicktest_id)": "[^"]*"', r'"\1": ""', text))


def done(events):
    return [d['result'] for d in of(events, 'quicktest_step') if d['status'] == 'done']


def test_both_paths_record_the_same_results(app, send, monkeypatch):
    install(monkeypatch, app, streaming=False)
    plain = done(run(send))
    plain_files = [stable(record) for _, record in sorted(saved_results(app).items())]
    for path in Path(core.settings.RESULTS_DIR).glob('*.json'):
        path.unlink()

    commands = install(monkeypatch, app, streaming=True)
    streamed = done(run(send))
    streamed_files = [stable(record) for _, record in sorted(saved_results(app).items())]

    assert all('--json-stream' in c and '-J' not in c for c in commands if c[0] == 'iperf3')
    assert stable(streamed) == stable(plain) and len(streamed) == 7
    assert streamed_files == plain_files


def test_each_interval_is_sent_to_the_browser(app, send, monkeypatch):
    install(monkeypatch, app, streaming=True)

    values = [v for v in of(run(send), 'quicktest_interval') if v['step'] == 4]

    expected = [round(i['sum']['bits_per_second'] / 1e6, 2)
                for i in json.loads(read_fixture('tcp_upload.json'))['intervals']
                if i['sum']['seconds'] >= iperf_stream.MIN_LIVE_SECONDS]
    assert [v['mbps'] for v in values] == expected and expected
    assert all(v['sender'] for v in values)


def test_without_streaming_nothing_live_is_sent(app, send, monkeypatch):
    commands = install(monkeypatch, app, streaming=False)

    events = run(send)

    assert of(events, 'quicktest_interval') == []
    assert all('--json-stream' not in c for c in commands)
    assert len(done(events)) == 7


@pytest.mark.parametrize('name', ['stream_busy', 'stream_refused', 'stream_timeout'])
def test_a_streamed_error_still_moves_to_the_next_port(app, send, monkeypatch, name):
    web.servers.save_servers([{'name': 'Lab', 'host': HOST, 'port': 5300, 'port_end': 5302,
                       'favorite': True}])

    def answer(cmd):
        if cmd[cmd.index('-p') + 1] != '5300':
            return None
        return {'stdout': read_fixture(f'{name}.jsonl'), 'returncode': 1}

    install(monkeypatch, app, streaming=True, answer=answer)

    events = run(send)

    assert [(e['step'], e['port']) for e in of(events, 'quicktest_port_retry')] == [
        (step, 5301) for step in range(2, 8)]
    assert [r.get('port') for r in done(events)[1:]] == [5301] * 6


def test_a_server_lost_during_the_test_fails_the_step(app, send, monkeypatch):
    install(monkeypatch, app, streaming=True, answer=lambda cmd: {
        'stdout': read_fixture('stream_server_terminated.jsonl'), 'returncode': 1})

    events = run(send)

    errors = [d['error'] for d in of(events, 'quicktest_step')
              if d['status'] == 'error' and d['step'] == 2]
    assert errors == ['the server has terminated'] * 3
    assert of(events, 'quicktest_interval')  # what was measured before the loss was shown
