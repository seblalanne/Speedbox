"""Lot 2: direction-aware summaries, bounded UDP, retained iperf3 data."""
import json

import pytest
from conftest import read_fixture, saved_results

from measure.iperf_tools import (
    build_manual_command,
    build_quicktest_command,
    extract_raw,
    out_of_order,
    summarize_manual_end,
    summarize_manual_interval,
    summarize_reverse_interval,
)

SERVER = '192.0.2.10'


def capture(name):
    return json.loads(read_fixture(name))


def asymmetric_bidir(name):
    data = capture(name)
    end = data['end']
    end['sum_sent_bidir_reverse'].update(bits_per_second=8_100_000, bytes=81)
    end['sum_received_bidir_reverse'].update(bits_per_second=8_000_000, bytes=80)
    return data


def udp_command(bandwidth, threads):
    return build_manual_command('h', 5201, 10, 'upload', bandwidth, threads, 'udp')


@pytest.mark.parametrize('bandwidth', ['0', '', '0M', '0.0G'])
@pytest.mark.parametrize('threads, per_stream', [(1, '1000000000'), (4, '250000000'),
                                                 (3, '333333333')])
def test_udp_max_is_one_gigabit_shared_between_streams(bandwidth, threads, per_stream):
    command = udp_command(bandwidth, threads)

    assert command[command.index('-b') + 1] == per_stream


def test_udp_commands_use_a_1200_byte_payload_and_ask_for_the_server_output():
    manual = udp_command('20M', 1)
    step = {'duration': 60, 'protocol': 'udp', 'bitrate': '100M', 'streams': 1}

    for command in (manual, build_quicktest_command('h', 5201, step)):
        assert command[command.index('-l') + 1] == '1200'
        assert '--get-server-output' in command


@pytest.mark.parametrize('direction, rates', [
    ('upload', {'upload_mbps': 50.32}),
    ('download', {'download_mbps': 50.32}),
])
def test_one_way_summary_names_only_the_tested_direction(direction, rates):
    result = summarize_manual_end(capture('tcp_upload.json')['end'], 'tcp', direction)

    assert {k: v for k, v in result.items() if k in ('upload_mbps', 'download_mbps')} == rates


@pytest.mark.parametrize('name, protocol', [('tcp_bidir.json', 'tcp'), ('udp_bidir.json', 'udp')])
def test_bidir_summary_reads_both_directions(name, protocol):
    result = summarize_manual_end(asymmetric_bidir(name)['end'], protocol, 'bidir')

    assert (result['download_mbps'], result['received_mbps'], result['received_bytes']) == (8, 8, 80)
    assert result['upload_mbps'] > 8 and result['sent_mbps'] > 8


def test_bidir_udp_keeps_loss_and_jitter_of_each_direction():
    data = capture('udp_bidir.json')
    data['end']['sum_bidir_reverse'].update(lost_packets=23, packets=230, jitter_ms=4.5)
    for name in ('sum_sent_bidir_reverse', 'sum_received_bidir_reverse'):
        data['end'][name].update(packets=230)

    result = summarize_manual_end(data['end'], 'udp', 'bidir')

    assert (result['lost_percent'], result['download_lost_percent']) == (0, 10.0)
    assert (result['download_lost_packets'], result['download_total_packets']) == (23, 230)
    assert result['download_jitter_ms'] == 4.5


def test_reverse_interval_is_read_for_bidir_only():
    bidir = capture('tcp_bidir.json')['intervals'][0]
    upload = capture('tcp_upload.json')['intervals'][0]

    assert summarize_manual_interval(bidir, 'tcp')['sender'] is True
    assert summarize_reverse_interval(bidir, 'tcp')['sender'] is False
    assert summarize_reverse_interval(upload, 'tcp') is None


def test_raw_data_keeps_intervals_end_and_server_output_without_per_stream_repeats():
    data = capture('udp_server_output.json')

    raw = extract_raw(data)

    assert raw['end'] == data['end']
    assert raw['server_output_text'] == data['server_output_text']
    assert raw['test_start'] == data['start']['test_start']
    assert [i['sum'] for i in raw['intervals']] == [i['sum'] for i in data['intervals']]
    assert all('streams' not in interval for interval in raw['intervals'])


def test_raw_data_keeps_streams_when_there_is_no_sum():
    raw = extract_raw({'intervals': [{'streams': [{'bytes': 1}]}]})

    assert raw['intervals'] == [{'streams': [{'bytes': 1}]}]


def udp_streams(*values):
    return {'end': {'streams': [{'udp': {'sender': s, 'out_of_order': n}} for s, n in values]}}


def test_out_of_order_of_a_download_comes_from_the_local_receiver():
    assert out_of_order(udp_streams((False, 3), (False, 4)), 'download') == {'out_of_order': 7}


def test_out_of_order_of_an_upload_is_only_known_from_the_server_report():
    local = udp_streams((True, 0))
    remote = {**local, 'server_output_json': udp_streams((False, 5))}

    assert out_of_order(local, 'upload') == {}
    assert out_of_order(remote, 'upload') == {'out_of_order': 5}


def test_out_of_order_of_a_bidir_test_is_split():
    data = {**udp_streams((True, 0), (False, 2)),
            'server_output_json': udp_streams((False, 9), (True, 0))}

    assert out_of_order(data, 'bidir') == {'out_of_order': 9, 'download_out_of_order': 2}


def test_manual_bidir_emits_both_directions_and_saves_the_raw_data(app, send, fake_popen):
    data = asymmetric_bidir('tcp_bidir.json')
    fake_popen(lambda cmd: {'stdout': json.dumps(data)})

    events = send('start_iperf3', {'server': SERVER, 'direction': 'bidir'})

    senders = [d['sender'] for n, d in events if n == 'iperf3_interval']
    assert senders == [True, False] * len(data['intervals'])
    assert 'iperf3' not in dict(events)['iperf3_complete']['data']
    [stored] = saved_results(app).values()
    assert stored['iperf3'] == extract_raw(data)
