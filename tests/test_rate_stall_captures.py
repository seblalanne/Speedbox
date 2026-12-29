"""iperf 3.18 reports of a sender stopped for 3 s: the burst may show at one end only."""
import pytest
from conftest import read_fixture

from measure.iperf_tools import decode_output, judge_udp_step, summarize_quicktest_end

REQUESTED = 50_000_000
SENT = {'sent_mbps': 50.0}
HEADER = '[ ID] Interval           Transfer     Bitrate         Jitter    Lost/Total Datagrams\n'


@pytest.mark.parametrize('direction', ['upload', 'download'])
def test_a_captured_stall_is_reported(direction):
    report, error = decode_output(read_fixture(f'udp_stall_{direction}.json'), '', 0, 'x', 'y')
    summary = summarize_quicktest_end(report['end'], 'udp', direction)

    judged = judge_udp_step(summary, report, REQUESTED, direction)

    assert error is None and judged['rate_exceeded'] is True and judged['peak_mbps'] > 150


def client_intervals(*rows):
    return {'intervals': [{'sum': {'bits_per_second': mbps * 1e6, 'seconds': seconds}}
                          for seconds, mbps in rows]}


def receiver_text(*rates):
    lines = [f'[  5]   {i}.00-{i + 1}.00   sec  1 MBytes  {rate} Mbits/sec  0.040 ms  0/77 (0%)\n'
             for i, rate in enumerate(rates)]
    return HEADER + ''.join(lines)


def test_a_flat_sender_does_not_hide_what_the_server_received():
    report = {**client_intervals((1, 50.0), (4, 50.0), (1, 50.0)),
              'server_output_text': receiver_text(50.0, 0.0, 0.0, 152)}

    judged = judge_udp_step(SENT, report, REQUESTED, 'upload')

    assert judged['peak_mbps'] == 152.0 and judged['peak_source'] == 'received'


def test_a_flat_server_does_not_hide_what_the_box_received():
    sent = HEADER + '[  5]   1.00-5.00   sec  23.8 MBytes  50.0 Mbits/sec  20834\n'
    report = {**client_intervals((1, 0.0), (1, 0.0), (1, 152.0)), 'server_output_text': sent}

    judged = judge_udp_step(SENT, report, REQUESTED, 'download')

    assert judged['peak_mbps'] == 152.0 and judged['peak_source'] == 'received'


@pytest.mark.parametrize('direction', ['upload', 'download'])
def test_both_ends_within_their_margin_are_accepted(direction):
    report = {**client_intervals((1, 52.0 if direction == 'upload' else 60.0)),
              'server_output_text': receiver_text(60.0) if direction == 'upload'
              else HEADER + '[  5]   0.00-1.00   sec  6 MBytes  52.0 Mbits/sec  5210\n'}

    assert 'rate_exceeded' not in judge_udp_step(SENT, report, REQUESTED, direction)


def test_the_highest_end_is_shown():
    report = {**client_intervals((1, 60.0)), 'server_output_text': receiver_text(170.0)}

    judged = judge_udp_step(SENT, report, REQUESTED, 'upload')

    assert judged['peak_mbps'] == 170.0 and judged['peak_source'] == 'received'
