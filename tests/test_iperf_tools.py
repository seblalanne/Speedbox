"""Unit tests of the pure iperf3 helpers."""
import json

import pytest
from conftest import read_fixture

from measure.iperf_tools import (
    build_manual_command,
    build_quicktest_command,
    decode_output,
    summarize_manual_end,
    summarize_manual_interval,
    summarize_quicktest_end,
)


def end_of(name):
    return json.loads(read_fixture(name))['end']


def manual_command(**overrides):
    options = {'server': 'h', 'port': 5201, 'duration': 10, 'direction': 'upload',
               'bandwidth': '0', 'threads': 1, 'protocol': 'tcp'}
    return build_manual_command(**{**options, **overrides})


def test_manual_command_adds_the_megabit_suffix_to_a_bare_number():
    assert manual_command(bandwidth='50')[-2:] == ['-b', '50M']


def test_manual_udp_command_bounds_max_to_one_gigabit():
    assert manual_command(protocol='udp')[-2:] == ['-b', '1000000000']


@pytest.mark.parametrize('step, extra', [
    ({'protocol': 'udp', 'bitrate': '100M', 'streams': 4}, ['-u', '-l', '1200', '--get-server-output', '-b', '100M']),
    ({'protocol': 'tcp', 'bitrate': '0', 'streams': 1}, []),
    ({'protocol': 'tcp', 'bitrate': '25M', 'streams': 4}, ['-P', '4', '-b', '25M', '--fq-rate', '25M', '-l', '7812']),
    ({'protocol': 'tcp', 'bitrate': '0', 'streams': 1, 'direction': 'download'}, ['-R']),
    ({'protocol': 'tcp', 'bitrate': '0', 'streams': 1, 'direction': 'bidir'}, ['--bidir']),
])
def test_quicktest_command(step, extra):
    command = build_quicktest_command('h', 5201, {'duration': 60, **step})

    assert command == ['iperf3', '-c', 'h', '-p', '5201', '-t', '60', '-J',
                       '--connect-timeout', '3000'] + extra


@pytest.mark.parametrize('stdout, stderr, returncode, error', [
    ('nope', '', 0, 'invalid'),
    ('nope', ' why ', 1, 'why'),
    ('{"error": "refused"}', 'ignored', 1, 'refused'),
    ('{}', '', 1, 'failed'),
    ('{}', '', 0, None),
])
def test_decode_output(stdout, stderr, returncode, error):
    data, message = decode_output(stdout, stderr, returncode, 'invalid', 'failed')

    assert message == error
    assert data == ({} if error is None else None)


def test_interval_falls_back_to_the_first_stream_without_a_sum():
    interval = {'streams': [{'end': 1.04, 'bits_per_second': 2_000_000, 'bytes': 9}]}

    assert summarize_manual_interval(interval, 'tcp') == {
        'seconds': 1.0, 'mbps': 2.0, 'bytes': 9, 'retransmits': None, 'sender': True}


@pytest.mark.parametrize('interval', [{}, {'streams': []}])
def test_interval_without_data_is_unknown(interval):
    assert summarize_manual_interval(interval, 'udp') == {
        'seconds': None, 'mbps': None, 'bytes': None, 'retransmits': None, 'sender': True,
        'jitter_ms': None, 'lost_packets': None, 'packets': None, 'lost_percent': None}


def test_udp_end_without_sent_and_received_uses_sum():
    end = {'sum': {'bits_per_second': 3_000_000, 'bytes': 7, 'jitter_ms': 1.23456,
                   'lost_packets': 1, 'packets': 4}}

    # Without the receiver, nothing it alone knows is made up from the sender's figures.
    expected = {'sent_mbps': 3.0, 'sent_bytes': 7, 'received_mbps': None, 'received_bytes': None,
                'upload_mbps': None, 'jitter_ms': None, 'lost_packets': None,
                'total_packets': None, 'lost_percent': None}
    assert summarize_manual_end(end, 'udp') == {**expected, 'retransmits': 0}
    assert summarize_quicktest_end(end, 'udp') == expected


@pytest.mark.parametrize('summarize', [summarize_manual_end, summarize_quicktest_end])
@pytest.mark.parametrize('protocol', ['tcp', 'udp'])
def test_empty_end_gives_unknown_rates(summarize, protocol):
    result = summarize({}, protocol)

    assert (result['sent_mbps'], result['received_mbps'], result['sent_bytes']) == (None,) * 3


def test_tcp_end_of_a_real_capture():
    expected = {'sent_mbps': 50.33, 'received_mbps': 50.32, 'sent_bytes': 18874368,
                'received_bytes': 18874368, 'retransmits': 0, 'upload_mbps': 50.32}

    assert summarize_manual_end(end_of('tcp_upload.json'), 'tcp') == expected
    assert summarize_quicktest_end(end_of('tcp_upload.json'), 'tcp') == expected


def test_udp_capture_with_server_output_is_summarized():
    result = summarize_manual_end(end_of('udp_server_output.json'), 'udp')

    assert (result['received_mbps'], result['total_packets']) == (20.01, 229)
