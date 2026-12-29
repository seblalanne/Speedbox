"""Several UDP streams (-P 4): the server separates every interval with `- - -`.

Real captures (iperf 3.18 client, 4 streams of 2.5 Mbit/s, 10 s).
"""
import json

import pytest
from conftest import read_fixture

from measure.iperf_tools import judge_udp_step, summarize_manual_end
from measure.server_report import parse_server_intervals

SENT = 10420


def capture(name):
    return json.loads(read_fixture(f'udp_p4_{name}.json'))


def figures(report, direction):
    return summarize_manual_end(report['end'], 'udp', direction, report)


def test_a_clean_delayed_download_loses_nothing():
    """The server sent 624 datagrams after the end: they were never to be received."""
    found = figures(capture('delay_download'), 'download')

    assert (found['lost_packets'], found['total_packets']) == (0, SENT)


def test_a_cut_at_the_end_of_a_download_from_an_older_server():
    found = figures(capture('cut_download'), 'download')

    # tc dropped 2531; the 4 datagrams printed at 10.00 are not expected by the box.
    assert (found['lost_packets'], found['total_packets']) == (2520, SENT - 4)


def test_the_holes_of_every_stream_are_added_up():
    """119 + 108 + 124 + 130, while the totals of the client say 0 and [SUM] is not counted."""
    found = figures(capture('loss_upload'), 'upload')

    assert (found['lost_packets'], found['total_packets']) == (481, SENT)


def test_the_holes_are_found_without_a_separator_before_the_summaries():
    report = capture('loss_upload')
    text = report['server_output_text'].replace('- - - - - - - - - - - - - - - - - - - - - - - - -\n',
                                                '')

    assert figures({**report, 'server_output_text': text}, 'upload')['lost_packets'] == 481


def test_each_second_holds_all_the_streams():
    intervals = parse_server_intervals(capture('loss_upload'))

    assert [(i['start'], i['total'], i['lost']) for i in intervals[:2]] == [
        (0.0, 1044, 47), (1.0, 1039, 43)]
    assert intervals[0]['mbps'] == pytest.approx(9.57, abs=0.01)
    assert sum(i['total'] for i in intervals) == SENT


def test_without_summaries_the_intervals_of_every_stream_count():
    report = capture('loss_upload')
    text = '\n'.join(line for line in report['server_output_text'].splitlines()
                     if not line.rstrip().endswith('receiver'))

    assert figures({**report, 'server_output_text': text}, 'upload')['lost_packets'] == 481


@pytest.mark.parametrize('name, direction', [('delay_download', 'download'),
                                             ('loss_upload', 'upload')])
def test_the_rate_is_judged_on_all_streams_together(name, direction):
    report = capture(name)
    result = figures(report, direction)

    assert 'rate_exceeded' not in judge_udp_step(result, report, 10_000_000, direction)
    assert judge_udp_step(result, report, 7_000_000, direction)['peak_source'] in (
        'sent', 'received')


def test_the_server_side_of_a_burst_shows_across_streams():
    """Only the server can show it here: the box's own intervals are removed."""
    report = {**capture('delay_download'), 'intervals': []}

    judged = judge_udp_step({'sent_mbps': 10}, report, 7_000_000, 'download')

    assert judged['peak_source'] == 'sent' and judged['peak_mbps'] == pytest.approx(10, abs=0.1)


def test_a_two_way_test_with_several_streams_adds_the_receiving_lines():
    line = '[  {}][RX-S]   0.00-8.00   sec  2 MBytes  2 Mbits/sec  0.1 ms  {}/100 (1%)  receiver'
    total = '[SUM][RX-S]   0.00-8.00   sec  9 MBytes  9 Mbits/sec  0.1 ms  30/400 (8%)  receiver'
    text = '\n'.join([line.format(5, 10), line.format(7, 20), total])
    one = {'packets': 400, 'lost_packets': 0, 'jitter_ms': 1, 'bytes': 1, 'bits_per_second': 1}

    found = summarize_manual_end({'sum': one, 'sum_sent': one, 'sum_received': one}, 'udp',
                                 'bidir', {'server_output_text': text})

    assert found['lost_packets'] == 30


def test_a_json_server_report_with_several_streams():
    rows = [{'sum': {'start': 0, 'end': 1, 'seconds': 1, 'bits_per_second': 1e7,
                     'jitter_ms': 0.1, 'lost_packets': 40, 'packets': 1044}}]
    server = {'intervals': rows, 'end': {'sum': {'lost_packets': 40, 'packets': 1044}}}
    report = {**capture('loss_upload'), 'server_output_json': server, 'server_output_text': ''}
    end = report['end']
    received = {**end['sum_received'], 'bytes': (SENT - 40) * 1200}
    report = {**report, 'end': {**end, 'sum_received': received}}

    assert figures(report, 'upload')['lost_packets'] == 40
