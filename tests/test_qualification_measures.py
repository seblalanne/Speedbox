"""Lot 5, step 3: server report and the commands of one step, MTR or TCP test."""
import json
import subprocess

import pytest
from conftest import FakeProcess, read_fixture

from core.jobs import JobRegistry
from core.validation import PortRange
from measure.iperf_ports import PortsUnavailable
from measure.server_report import parse_server_intervals
from qualification import measures
from qualification.plan import Step

HOST = '192.0.2.10'
STEP = Step(percent=10, kbps=20_000, duration=30)
BUSY = {'stdout': '{"error": "error - the server is busy running a test"}', 'returncode': 1}


def report(name):
    return json.loads(read_fixture(name))


def test_per_second_loss_is_read_from_the_server_text():
    intervals = parse_server_intervals(report('udp_loss_upload.json'))

    assert intervals == [
        {'start': 0.0, 'end': 1.0, 'mbps': 1990.0, 'jitter_ms': 0.003,
         'lost': 35163, 'total': 242902},
        {'start': 1.0, 'end': 2.0, 'mbps': 2110.0, 'jitter_ms': 0.003,
         'lost': 19980, 'total': 239881},
    ]


def test_server_text_without_loss():
    intervals = parse_server_intervals(report('udp_server_output.json'))

    assert [(i['mbps'], i['lost'], i['total']) for i in intervals] == [
        (20.2, 0, 77), (19.9, 0, 76), (19.9, 0, 76)]


@pytest.mark.parametrize('data', [
    {}, {'server_output_text': ''}, {'server_output_text': 'unreadable'},
    {'server_output_text': 7}, {'server_output_json': {'intervals': []}},
    {'server_output_json': {'intervals': [{'sum': {'start': 0}}]}},
])
def test_unreadable_server_report_is_unknown_not_zero(data):
    assert parse_server_intervals(data) is None


def test_server_json_report_is_also_read():
    interval = {'start': 0, 'end': 1.0, 'bits_per_second': 2e7, 'jitter_ms': 0.05,
                'lost_packets': 2, 'packets': 100}
    data = {'server_output_json': {'intervals': [{'sum': interval}]}}

    assert parse_server_intervals(data) == [
        {'start': 0, 'end': 1.0, 'mbps': 20.0, 'jitter_ms': 0.05, 'lost': 2, 'total': 100}]


@pytest.fixture
def recorder():
    files = {}

    def write(name, content):
        if name in files:
            name = f'{len(files)}-{name}'
        files[name] = content
        return f'raw/{name}'

    built = measures.Recorder(JobRegistry().add('q', 'iperf3'), 'T2-a1_REF_SiteA_C1', write)
    return built, files


PORTS = PortRange(5200, 5202)


def udp(recorder, ports=PORTS, step=STEP):
    return measures.udp_step(recorder, HOST, ports, step, lambda elapsed: None)


def test_udp_command_is_fixed():
    assert measures.udp_command(HOST, 5201, 900_000, 60) == [
        'iperf3', '-c', HOST, '-p', '5201', '-t', '60', '-J',
        '--connect-timeout', '3000',
        '-u', '-l', '1200', '--get-server-output', '-b', '900000K', '-i', '1']


def test_udp_step_result_and_raw_file(recorder, fake_popen):
    built, files = recorder
    commands = fake_popen(lambda cmd: {'stdout': read_fixture('udp_server_output.json')})

    result = udp(built)

    assert commands == [measures.udp_command(HOST, 5200, 20_000, 30)]
    assert (result['requested_mbps'], result['sent_mbps'], result['received_mbps']) == (
        20.0, 20.01, 20.01)
    assert (result['lost_percent'], result['lost_packets'], result['total_packets']) == (
        0, 0, 229)
    assert (result['port'], result['busy_ports'], result['payload_bytes']) == (5200, [], 1200)
    assert (result['inconclusive'], result['inconclusive_reasons']) == (False, [])
    assert result['out_of_order'] is None
    assert len(result['per_second']) == 3
    [name] = files
    assert name.startswith('T2-a1_REF_SiteA_C1_20M_') and name.endswith('.json')
    assert result['raw_file'] == f'raw/{name}'
    assert files[name] == read_fixture('udp_server_output.json')


def test_emitted_rate_two_percent_short_is_inconclusive(recorder, fake_popen):
    fake_popen(lambda cmd: {'stdout': read_fixture('udp_server_output.json')})

    result = udp(recorder[0], step=Step(10, 20_500, 30))

    assert result['inconclusive'] is True
    assert result['inconclusive_reasons'] == ['machine_limited']


def test_missing_receiver_figures_are_unknown(recorder, fake_popen):
    data = report('udp_upload.json')
    data['end'] = {'sum': {'bits_per_second': 2e7}, 'sum_sent': {'bits_per_second': 2e7}}
    fake_popen(lambda cmd: {'stdout': json.dumps(data)})

    result = udp(recorder[0])

    assert [result[k] for k in ('received_mbps', 'lost_percent', 'lost_packets',
                                'total_packets', 'jitter_ms', 'per_second')] == [None] * 6
    assert result['inconclusive_reasons'] == ['no_receiver_report']


def test_busy_ports_are_walked_and_recorded(recorder, fake_popen):
    fake_popen(lambda cmd: BUSY if cmd[4] != '5202'
               else {'stdout': read_fixture('udp_upload.json')})
    built, files = recorder

    result = udp(built)

    assert (result['port'], result['busy_ports']) == (5202, [5200, 5201])
    assert len(files) == 3


def test_every_port_busy(recorder, fake_popen):
    fake_popen(lambda cmd: BUSY)

    with pytest.raises(PortsUnavailable):
        udp(recorder[0])


def test_another_iperf_error_is_raised_and_its_output_kept(recorder, fake_popen):
    fake_popen(lambda cmd: {'stdout': 'garbage', 'stderr': 'no route', 'returncode': 1})
    built, files = recorder

    with pytest.raises(measures.MeasureError, match='no route'):
        udp(built)

    assert sorted(files.values()) == ['garbage', 'no route']


def test_stopped_step_returns_nothing(recorder, fake_popen):
    fake_popen(lambda cmd: BUSY)
    recorder[0].job.stop()

    assert udp(recorder[0]) is None


def test_mtr_report(recorder, fake_popen):
    commands = fake_popen(lambda cmd: {'stdout': read_fixture('mtr_json_loopback.json')})
    built, _files = recorder

    process = measures.start_mtr(built.job, HOST, 500)
    result = measures.finish_mtr(built, process, 'mtr-idle', 500)

    assert commands == [['mtr', '--raw', '-e', '-b', '-c', '500', '-m', '30',
                         '-i', '0.2', HOST]]
    assert result['cycles'] == 500
    assert result['hubs'][0]['snt'] == 5
    assert result['raw_file'].startswith('raw/T2-a1_REF_SiteA_C1_mtr-idle_')
    assert result['started_at'] <= result['ended_at']


@pytest.mark.parametrize('output, message', [
    ({'stdout': 'garbage'}, 'invalid MTR report'), ({'stdout': '[]'}, 'invalid MTR report'),
    ({'stderr': 'denied', 'returncode': 1}, 'denied'), ({'returncode': 1}, 'MTR error'),
])
def test_a_failed_mtr_is_reported_without_figures(recorder, fake_popen, output, message):
    fake_popen(lambda cmd: output)
    built = recorder[0]

    result = measures.finish_mtr(built, measures.start_mtr(built.job, HOST, 5), 'mtr-load', 5)

    assert result['error'] == message
    assert 'hubs' not in result


def test_a_hung_mtr_is_reported(recorder, monkeypatch, app):
    class Hung(FakeProcess):
        def communicate(self, timeout=None):
            if timeout is None:
                return '', ''
            raise subprocess.TimeoutExpired('mtr', timeout)

    monkeypatch.setattr(subprocess, 'Popen', lambda cmd, **kwargs: Hung())
    built = recorder[0]

    result = measures.finish_mtr(built, measures.start_mtr(built.job, HOST, 5), 'mtr-load', 5)

    assert result['error'] == 'timeout'


@pytest.mark.parametrize('sessions, rate', [
    (1, ['-b', '1000000K', '--fq-rate', '1000000K', '-l', '65536']),
    (10, ['-P', '10', '-b', '100000K', '--fq-rate', '100000K', '-l', '31250'])])
def test_tcp_test_never_exceeds_the_cap(recorder, fake_popen, sessions, rate):
    commands = fake_popen(lambda cmd: {'stdout': read_fixture('tcp_upload.json')})

    result = measures.tcp_test(recorder[0], HOST, PortRange(5200, 5200), 1000, sessions,
                               lambda elapsed: None)

    assert commands == [['iperf3', '-c', HOST, '-p', '5200', '-t', '30', '-J',
                         '--connect-timeout', '3000', *rate]]
    assert (result['sessions'], result['received_mbps'], result['retransmits']) == (
        sessions, 50.32, 0)
    assert result['raw_file'].startswith(f'raw/T2-a1_REF_SiteA_C1_tcp-x{sessions}_')
