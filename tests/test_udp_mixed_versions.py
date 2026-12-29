"""iperf3 3.18 client against a 3.12 server: what the client totals leave out.

Real captures (10 s at 10 Mbit/s, datagrams dropped for 3 s in the middle). Upwards, the
client says 0 lost and only the text of the server holds the holes. Downwards, it says that
the server sent 0 datagrams.
"""
import json

import pytest
from conftest import read_fixture
from pages import run_page

from measure.iperf_tools import summarize_manual_end, summarize_quicktest_end
from qualification import measures

SENT = 10418


def capture(direction):
    return json.loads(read_fixture(f'udp_mixed_cut_{direction}.json'))


def figures(report, direction, summarize=summarize_quicktest_end):
    return summarize(report['end'], 'udp', direction, report)


@pytest.mark.parametrize('summarize', [summarize_manual_end, summarize_quicktest_end])
@pytest.mark.parametrize('direction, lost', [('upload', 3216), ('download', 3204)])
def test_a_mixed_pair_reports_the_cut(summarize, direction, lost):
    found = figures(capture(direction), direction, summarize)

    assert (found['lost_packets'], found['total_packets']) == (lost, SENT)
    assert found['lost_percent'] == pytest.approx(100 * lost / SENT, abs=0.001)
    assert found['jitter_ms'] is not None


@pytest.mark.parametrize('direction, lost', [('upload', 3216), ('download', 3204)])
def test_the_qualification_reports_it_too(direction, lost):
    assert measures._udp_figures(capture(direction), direction)['lost_packets'] == lost


def without_summary(report):
    text = report['server_output_text'].split('- - -')[0]
    return {**report, 'server_output_text': text}


def test_without_a_summary_the_intervals_of_the_receiver_are_added_up():
    assert figures(without_summary(capture('upload')), 'upload')['lost_packets'] == 3216


def test_the_holes_of_a_json_server_report_are_read():
    server = {'intervals': [], 'end': {'sum': {'lost_packets': 3216}}}
    report = {**capture('upload'), 'server_output_json': server, 'server_output_text': ''}

    assert figures(report, 'upload')['lost_packets'] == 3216


def with_total_lost(report, lost, received_datagrams):
    end = report['end']
    received = {**end['sum_received'], 'bytes': received_datagrams * 1200}
    return {**report, 'end': {**end, 'sum': {**end['sum'], 'lost_packets': lost},
                              'sum_received': received}}


def test_a_total_above_what_the_text_says_is_kept():
    found = figures(with_total_lost(capture('upload'), 4000, SENT - 4000), 'upload')

    assert found['lost_packets'] == 4000


def test_a_total_the_bytes_contradict_is_unknown():
    found = figures(with_total_lost(capture('upload'), 4000, SENT - 3216), 'upload')

    assert found['lost_percent'] is None


@pytest.mark.parametrize('text', ['', 'unreadable'])
def test_without_the_server_lines_the_total_gives_what_was_sent(text):
    found = figures({**capture('download'), 'server_output_text': text}, 'download')

    assert (found['lost_packets'], found['total_packets']) == (3204, SENT)


def test_a_two_way_upload_reads_the_receiving_lines_of_the_server():
    line = '[  5][RX-S]   0.00-10.00  sec  8 MBytes  7 Mbits/sec  0.079 ms  30/100 (30%)  receiver'
    sent = '[  7][TX-S]   0.00-10.00  sec  9 MBytes  8 Mbits/sec  0.000 ms  0/100 (0%)  sender'
    one = {'packets': 100, 'lost_packets': 0, 'jitter_ms': 1, 'bytes': 1, 'bits_per_second': 1}
    end = {'sum': one, 'sum_sent': one, 'sum_received': one}

    found = summarize_manual_end(end, 'udp', 'bidir',
                                 {'server_output_text': f'- - -\n{sent}\n{line}\n'})

    assert found['lost_packets'] == 30


def item(number, loss, protocol='udp', **extra):
    return {'quicktest': True, 'quicktest_id': 'q', 'type': 'iperf3', 'test_type': 'iperf3',
            'protocol': protocol, 'step': number, 'total_steps': 2, 'server_name': 'Lab',
            'direction': 'upload', 'upload_mbps': 5, 'lost_percent': loss, 'jitter_ms': loss,
            'timestamp': f'2026-01-01T00:0{number}:00+00:00', **extra}


def history(*items):
    return ''.join(run_page('history.html', responses={'/api/history': list(items)})['written'])


def summary_cell(page):
    """The value of the 'max loss' row of the mobile card."""
    start = page.index('Perte max')
    return page[start:page.index('</div>', start)]


@pytest.mark.parametrize('losses, shown', [
    ((0, None), '>-<'), ((None, None), '>-<'), ((2.0, None), '>≥ 2.0%<'), ((0, 0), '>0%<'),
])
def test_the_history_summary_does_not_hide_an_unknown_loss(losses, shown):
    page = history(*(item(number, loss) for number, loss in enumerate(losses, 1)))

    assert shown in summary_cell(page)


def test_a_tcp_step_without_loss_figure_is_not_unknown():
    page = history(item(1, 0), item(2, None, protocol='tcp'))

    assert '>0%<' in summary_cell(page)


@pytest.mark.parametrize('extra', [{}, {'quicktest': False}])
def test_the_history_never_shows_a_unit_without_a_value(extra):
    page = history(item(1, None, **extra))

    assert '-%' not in page and '- %' not in page and '- ms' not in page
    assert 'color:#10b981;">-<' not in page


def test_a_real_two_way_test_against_an_older_server():
    report = json.loads(read_fixture('udp_mixed_loss_bidir.json'))

    found = summarize_manual_end(report['end'], 'udp', 'bidir', report)

    assert (found['lost_packets'], found['download_lost_packets']) == (91, 96)
    assert (found['total_packets'], found['download_total_packets']) == (8335, 8335)
