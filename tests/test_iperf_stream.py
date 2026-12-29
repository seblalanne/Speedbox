"""Rebuilding the `-J` report from the line-delimited output of iperf3 3.17+."""
import json
import subprocess
from types import SimpleNamespace

import pytest
from conftest import read_fixture

from measure import iperf_stream
from measure.iperf_tools import build_quicktest_command, summarize_quicktest_end


def as_stream(report):
    """The same report as iperf3 3.18 writes it with --json-stream."""
    lines = [('start', report['start'])]
    lines += [('interval', interval) for interval in report['intervals']]
    lines += [(key, report[key]) for key in ('server_output_text', 'server_output_json')
              if key in report]
    lines.append(('end', report['end']))
    return ''.join(json.dumps({'event': event, 'data': data}) + '\n' for event, data in lines)


def decode(stdout, stderr='', code=0):
    return iperf_stream.decode_stream(stdout, stderr, code, 'invalid', 'failed')


@pytest.mark.parametrize('name', ['tcp_upload', 'udp_upload', 'udp_server_output',
                                  'udp_loss_upload', 'tcp_bidir', 'udp_reverse'])
def test_the_rebuilt_report_is_the_json_report(name):
    report = json.loads(read_fixture(f'{name}.json'))

    assert decode(as_stream(report)) == (report, None)


def test_reads_a_real_udp_stream_with_the_server_output():
    report, error = decode(read_fixture('stream_udp_server_output.jsonl'))

    assert error is None
    assert set(report) == {'start', 'intervals', 'server_output_text', 'end'}
    assert len(report['intervals']) == 3
    assert report['server_output_text'].startswith('Accepted connection')
    summary = summarize_quicktest_end(report['end'], 'udp')
    assert summary['total_packets'] == 15627 and summary['received_mbps'] > 49


def test_reads_a_real_parallel_stream():
    report, error = decode(read_fixture('stream_tcp_parallel.jsonl'))

    assert error is None
    assert [len(i['streams']) for i in report['intervals']] == [4, 4]


@pytest.mark.parametrize('name, message', [
    ('stream_busy', 'the server is busy running a test. try again later'),
    ('stream_refused', 'Connection refused'),
    ('stream_timeout', 'Connection timed out'),
    ('stream_server_terminated', 'the server has terminated'),
    ('stream_control_closed', 'control socket has closed unexpectedly'),
])
def test_a_real_error_keeps_its_message(name, message):
    report, error = decode(read_fixture(f'{name}.jsonl'), code=1)

    assert report is None and error.endswith(message)


@pytest.mark.parametrize('stdout, stderr, code, error', [
    ('', '', 1, 'invalid'),
    ('', 'iperf3: parameter error\n', 1, 'iperf3: parameter error'),
    ('garbage\n', '', 0, 'invalid'),
    ('[1]\n', '', 0, 'invalid'),
    ('{"event": "start", "data": {}}\n', '', 0, 'invalid'),
    ('{"event": "start", "data": {}}\n{"event": "end", "data": {}}\n', '', 1, 'failed'),
    ('{"event": "start", "data": {}}\n{"event": "end", "data": {}}\n{"ev', '', 0, 'invalid'),
])
def test_an_unusable_stream_is_refused(stdout, stderr, code, error):
    assert decode(stdout, stderr, code) == (None, error)


@pytest.mark.parametrize('line, event', [
    (b'{"event":"interval","data":{"sum":{}}}\n', ('interval', {'sum': {}})),
    (b'\n', None),
    (b'garbage\n', None),
    (b'{"data":{}}\n', None),
])
def test_one_line_is_one_event(line, event):
    assert iperf_stream.parse_line(line.decode()) == event


def interval(**values):
    total = {'start': 1.0, 'end': 2.0, 'seconds': 1.0, 'bits_per_second': 94_321_000.0,
             'sender': True, **values}
    return {'streams': [], 'sum': total}


def test_a_live_value_is_the_measured_one_and_says_which_side_measured():
    assert iperf_stream.live_value(interval()) == {
        'second': 2.0, 'mbps': 94.32, 'sender': True}
    assert iperf_stream.live_value(interval(sender=False))['sender'] is False


@pytest.mark.parametrize('data', [
    {}, {'sum': {}}, interval(seconds=0.0004), interval(omitted=True),
])
def test_an_interval_without_a_whole_measure_shows_nothing(data):
    assert iperf_stream.live_value(data) is None


def test_the_stream_command_differs_only_by_the_output_format():
    step = {'protocol': 'udp', 'duration': 60, 'bitrate': '100M', 'streams': 1}

    plain = build_quicktest_command('h', 5201, step)
    streamed = build_quicktest_command('h', 5201, step, stream=True)

    position = plain.index('-J')
    assert streamed == plain[:position] + ['--json-stream', '--forceflush'] + plain[position + 1:]


@pytest.mark.parametrize('output, supported', [
    ('  -J, --json\n  --json-stream             output in line-delimited JSON format', True),
    ('  -J, --json                output in JSON format', False),
])
def test_support_is_read_from_the_help_of_iperf3(monkeypatch, output, supported):
    monkeypatch.setattr(subprocess, 'run', lambda cmd, **kwargs: SimpleNamespace(
        stdout=output, stderr=''))

    assert iperf_stream.detect_support() is supported


@pytest.mark.parametrize('failure', [FileNotFoundError(), subprocess.TimeoutExpired('x', 5)])
def test_an_iperf3_that_cannot_be_asked_is_not_streamed(monkeypatch, failure):
    def run(cmd, **kwargs):
        raise failure

    monkeypatch.setattr(subprocess, 'run', run)

    assert iperf_stream.detect_support() is False
