"""The defects found by the generated inputs of test_reader_fuzz.py, one by one."""
import json

import pytest
from conftest import read_fixture

from measure import iperf_stream, server_text
from measure.iperf_tools import (
    decode_output,
    extract_raw,
    judge_udp_rate,
    summarize_manual_end,
    summarize_manual_interval,
)
from qualification import measures


def decode(document):
    return decode_output(json.dumps(document), '', 0, 'invalid', 'failed')


def capture(name):
    return json.loads(read_fixture(name))


@pytest.mark.parametrize('stdout', ['[]', '"x"', '7', 'null', '1' * 5000, '[' * 100_000])
def test_an_output_that_is_no_report_is_refused(stdout):
    assert decode_output(stdout, '', 0, 'invalid', 'failed') == (None, 'invalid')


@pytest.mark.parametrize('damaged', [
    {'end': None}, {'end': {'sum_sent': 'x'}}, {'end': {'streams': [None, {'udp': 7}]}},
    {'intervals': [None, {'sum': 'x'}]}, {'intervals': {'sum': 1}}, {'start': 7},
    {'server_output_json': {'intervals': None, 'end': 'x'}}, {'server_output_text': 12},
])
def test_a_part_of_the_wrong_type_counts_as_missing(damaged):
    report, error = decode({**capture('udp_upload.json'), **damaged})

    assert error is None
    summarize_manual_end(report.get('end', {}), 'udp', 'upload', report)
    for interval in report.get('intervals', []):
        summarize_manual_interval(interval, 'udp')
    extract_raw(report)


@pytest.mark.parametrize('value', ['12', float('nan'), float('inf'), True, -5, 10 ** 30, []])
def test_a_figure_that_is_no_number_is_unknown(value):
    report, _ = decode({'end': {'sum_received': {'bits_per_second': value, 'bytes': value}}})

    found = summarize_manual_end(report['end'], 'tcp')

    assert (found['received_mbps'], found['received_bytes']) == (None, None)


@pytest.mark.parametrize('protocol', ['tcp', 'udp'])
def test_missing_figures_are_unknown_never_zero(protocol):
    found = summarize_manual_end({}, protocol)

    names = ['sent_mbps', 'received_mbps', 'upload_mbps', 'sent_bytes', 'received_bytes']
    assert [found[name] for name in names] == [None] * len(names)
    assert found['retransmits'] == (0 if protocol == 'udp' else None)


def test_a_missing_interval_value_is_unknown():
    assert summarize_manual_interval({'sum': {'bytes': 9}}, 'udp') == {
        'seconds': None, 'mbps': None, 'bytes': 9, 'retransmits': None, 'sender': True,
        'jitter_ms': None, 'lost_packets': None, 'packets': None, 'lost_percent': None}


def test_an_unknown_emitted_rate_proves_nothing():
    assert judge_udp_rate({'sent_mbps': None}, 10_000_000)['inconclusive'] is True


def test_an_unknown_emitted_rate_does_not_accuse_the_machine():
    figures = {'sent_mbps': None, 'received_mbps': 10}

    judged = measures._judgement(figures, {}, 10_000_000, 'upload')

    assert judged['inconclusive_reasons'] == ['no_receiver_report']


@pytest.mark.parametrize(('name', 'key', 'end'), [
    ('udp_delay_download_clean.json', 'sum_received', 'lost_packets'),
    ('udp_bidir_delay.json', 'sum_sent_bidir_reverse', 'download_lost_packets'),
])
def test_a_missing_duration_does_not_make_a_loss_up(name, key, end):
    report = capture(name)
    del report['end'][key]['seconds']
    way = 'bidir' if 'bidir' in name else 'download'

    assert summarize_manual_end(report['end'], 'udp', way, report)[end] is None


@pytest.mark.parametrize('rate', ['1.2.3', '9' * 400])
def test_an_unreadable_rate_in_the_server_report_is_not_read(rate):
    line = f'[  5]   0.00-1.00   sec  2.39 MBytes  {rate} Mbits/sec  2085'

    assert server_text.read(line) == server_text.ServerText()


@pytest.mark.parametrize('data', [None, 'x', [], {'sum': 'x'}, {'sum': {'seconds': '1'}},
                                  {'sum': {'seconds': 1, 'bits_per_second': None}}])
def test_a_damaged_live_event_shows_nothing(data):
    assert iperf_stream.live_value(data) is None


@pytest.mark.parametrize('gone', ['start', 'bytes'])
def test_a_loss_that_bytes_cannot_check_is_unknown(gone):
    # A 3.12 server tells a 3.18 client 0 lost: without its report, only the bytes can tell.
    report = capture('udp_mixed_cut_upload.json')
    del report['server_output_text']
    del (report if gone == 'start' else report['end']['sum_received'])[gone]

    found = summarize_manual_end(report['end'], 'udp', 'upload', report)

    assert (found['lost_packets'], found['lost_percent']) == (None, None)


def test_one_stream_of_several_does_not_pass_for_the_total():
    interval = {'streams': [{'bits_per_second': 1e6}, {'bits_per_second': 1e6}]}

    assert summarize_manual_interval(interval, 'tcp')['mbps'] is None


@pytest.mark.parametrize(('name', 'way', 'total', 'loss'), [
    ('udp_delay_download_clean.json', 'download', 'sum', 'lost_packets'),
    ('udp_bidir_mixed_cut.json', 'bidir', 'sum_bidir_reverse', 'download_lost_packets'),
])
def test_server_lines_that_nothing_confirms_as_whole_are_not_trusted(name, way, total, loss):
    """A truncated server report without any total: its lines may not be all of them."""
    report = capture(name)
    whole = summarize_manual_end(report['end'], 'udp', way, report)[loss]
    del report['end'][total]
    lines = report['server_output_text'].split('\n')
    report['server_output_text'] = '\n'.join(lines[:len(lines) // 2])

    found = summarize_manual_end(report['end'], 'udp', way, report)[loss]

    assert found is None or found == pytest.approx(whole, abs=max(5, whole * 0.002))


@pytest.mark.parametrize(('server_seconds', 'lost'), [(8.0013, 2462), (8.028, 2436)])
def test_only_what_the_server_sent_after_the_box_stopped_is_left_out(server_seconds, lost):
    """Found by the network matrix: a line cut until the end of a two-way test. The last
    interval of the server lasts 28 ms: it is late only as far as the server ran longer."""
    text = ('[  5]   0.00-8.00   sec  9 MBytes  10.0 Mbits/sec  8336\n'
            '[  5]   8.00-8.03   sec  32 KBytes  9.68 Mbits/sec  28')
    end = {'sum': {'packets': 8364, 'lost_packets': 0, 'jitter_ms': 0.1},
           'sum_sent': {'packets': 8364, 'seconds': server_seconds},
           'sum_received': {'packets': 5900, 'seconds': 8.0, 'bytes': 5900 * 1200,
                            'bits_per_second': 7e6}}

    found = summarize_manual_end(end, 'udp', 'download', {'server_output_text': text})

    assert found['lost_packets'] == pytest.approx(lost, abs=1)


def test_an_uneven_last_line_on_a_clean_link_is_not_a_loss():
    """Real 3.12 capture, 50 ms away, nothing dropped: the last line holds 109 for 105."""
    report, _ = decode(json.loads(read_fixture('udp_late_clean_50ms.download.out')))

    found = summarize_manual_end(report['end'], 'udp', 'download', report)

    assert found['lost_packets'] == 0
