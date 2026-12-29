"""A line cut until the end of a measure: only the receiver can say what arrived.

Real captures (iperf 3.18, 30 s, datagrams dropped by the receiver from the 21st second on).
`end.sum.packets` holds the count of the sender (36623); 25644 arrived (25659 downwards).
"""
import json

import pytest
from conftest import read_fixture, saved_results
from pages import run_page

import web.iperf3
import web.servers
from measure import iperf_stream
from measure.iperf_tools import summarize_manual_end, summarize_quicktest_end
from qualification import measures

SENT = 36623
RECEIVED = {'upload': 25644, 'download': 25659}
NAMES = {'upload': 'up', 'download': 'down'}
UNKNOWN = ('jitter_ms', 'lost_packets', 'total_packets', 'lost_percent')
DIRECTIONS = ['upload', 'download']


def capture(direction):
    return read_fixture(f'sam_tail_{NAMES[direction]}.jsonl')


def report_of(direction):
    report, error = iperf_stream.decode_stream(capture(direction), '', 0, 'x', 'y')
    assert error is None
    return report


def check_missing(found, direction):
    missing = SENT - RECEIVED[direction]
    assert (found['lost_packets'], found['total_packets']) == (missing, SENT)
    assert found['lost_percent'] == pytest.approx(100 * missing / SENT, abs=0.001)


@pytest.mark.parametrize('summarize', [summarize_manual_end, summarize_quicktest_end])
@pytest.mark.parametrize('direction', DIRECTIONS)
def test_datagrams_missing_at_the_end_are_lost(summarize, direction):
    report = report_of(direction)

    check_missing(summarize(report['end'], 'udp', direction, report), direction)


@pytest.mark.parametrize('direction', DIRECTIONS)
def test_the_qualification_counts_them(direction):
    check_missing(measures._udp_figures(report_of(direction), direction), direction)


@pytest.mark.parametrize('direction', DIRECTIONS)
def test_a_receiver_counter_above_its_own_intervals_is_not_believed(direction):
    report = report_of(direction)
    received = {**report['end']['sum_received'], 'packets': SENT}
    end = {**report['end'], 'sum_received': received}

    found = summarize_quicktest_end(end, 'udp', direction, report)

    assert found['lost_percent'] > 29


def test_intervals_cut_short_invent_no_figure():
    report = report_of('download')
    end = {**report['end'], 'sum_received': {**report['end']['sum_received'], 'packets': SENT}}

    found = summarize_quicktest_end(end, 'udp', 'download',
                                    {**report, 'intervals': report['intervals'][:10]})

    # The counter says all arrived, the bytes say not: neither 0 % nor a guess.
    assert found['lost_percent'] is None


def test_losses_inside_the_run_and_at_its_end_add_up():
    sent = {'packets': 1000, 'bytes': 1}
    end = {'sum': {'packets': 1000, 'lost_packets': 50, 'jitter_ms': 1}, 'sum_sent': sent,
           'sum_received': {'packets': 900, 'lost_packets': 50, 'bytes': 1,
                            'bits_per_second': 1e6}}

    assert summarize_quicktest_end(end, 'udp')['lost_packets'] == 150


def test_the_download_of_a_two_way_test_counts_them_too():
    one_way = {'sum': {'packets': 100, 'lost_packets': 0, 'jitter_ms': 1},
               'sum_sent': {'packets': 100}, 'sum_received': {'packets': 100}}
    end = {**one_way, **{f'{key}_bidir_reverse': value for key, value in one_way.items()},
           'sum_received_bidir_reverse': {'packets': 60}}

    found = summarize_manual_end(end, 'udp', 'bidir')

    assert found['lost_percent'] == 0 and found['download_lost_percent'] == 40


TOTAL = {'packets': 100, 'lost_packets': 0, 'jitter_ms': 0, 'bits_per_second': 1e6, 'bytes': 9}


@pytest.mark.parametrize('end', [
    {'sum': TOTAL},
    {'sum': TOTAL, 'sum_sent': TOTAL},
    {'sum': TOTAL, 'sum_sent': TOTAL, 'sum_received': {'bytes': 9}},
    {'sum': {'jitter_ms': 0}, 'sum_sent': {}, 'sum_received': {}},
])
@pytest.mark.parametrize('summarize', [summarize_manual_end, summarize_quicktest_end])
def test_what_is_unknown_is_never_zero(end, summarize):
    found = summarize(end, 'udp')

    assert [found[name] for name in UNKNOWN] == [None] * 4


def test_without_a_receiver_there_is_no_received_rate():
    found = summarize_manual_end({'sum': TOTAL, 'sum_sent': TOTAL}, 'udp')

    assert (found['received_mbps'], found['upload_mbps'], found['received_bytes']) == (
        None, None, None)


def test_nothing_received_is_a_full_loss_without_jitter():
    end = {'sum': TOTAL, 'sum_sent': TOTAL,
           'sum_received': {'packets': 0, 'bytes': 0, 'bits_per_second': 0}}

    found = summarize_quicktest_end(end, 'udp')

    assert (found['lost_percent'], found['jitter_ms']) == (100, None)


def test_the_quicktest_records_the_loss(app, fake_popen, send, monkeypatch):
    web.servers.save_servers([{'name': 'Lab', 'host': 'lab.lan', 'port': 5201, 'favorite': True}])
    monkeypatch.setattr(iperf_stream, 'supported', lambda: True)
    fake_popen(lambda cmd: {'stdout': capture('download' if '-R' in cmd else 'upload')}
               if '-u' in cmd else {'returncode': 1})

    send('start_quicktest', {'test_name': 'cut', 'target_bitrate': 5})

    udp = [r for r in saved_results(app).values() if r.get('protocol') == 'udp']
    assert len(udp) == 2 and all(r['lost_percent'] > 29 for r in udp)


@pytest.mark.parametrize('direction', DIRECTIONS)
def test_the_manual_test_records_the_loss(app, direction):
    options = {'server': 'lab.lan', 'port': 5201, 'duration': 30, 'direction': direction,
               'protocol': 'udp', 'bandwidth': '4550781', 'threads': 1}

    result = web.iperf3.manual_result(options, report_of(direction), 'cut', None)

    check_missing(result, direction)


LOST = {'protocol': 'udp', 'type': 'iperf3', 'server_name': 'Lab', 'direction': 'upload',
        'upload_mbps': None, 'sent_bytes': 9_437_184, 'received_bytes': None, 'jitter_ms': None,
        'lost_packets': None, 'total_packets': None, 'lost_percent': None}


def quicktest_page():
    message = {'status': 'done', 'result': LOST, 'step': 2, 'total': 4}
    driver = (f'fire("quicktest_step", {json.dumps(message)});'
              'fire("quicktest_complete", {total_steps: 4})')
    return ''.join(run_page('speedtest.html', driver)['written'])


def test_the_quicktest_shows_an_unknown_loss_as_such():
    page = quicktest_page()

    assert 'null' not in page and '0.0 ' not in page
    assert 'perte inconnue' in page


def test_the_manual_test_shows_no_zero_volume_for_what_is_unknown():
    data = json.dumps({'data': LOST})
    probe = 'document.getElementById("stat-grid").children.length'

    written = ''.join(run_page('speedtest.html', f'fire("iperf3_complete", {data})',
                               probe=probe)['written'])

    assert 'null' not in written and '0.0 Mo' not in written


def delayed(name='udp_delay_download_clean'):
    return json.loads(read_fixture(f'{name}.json'))


def download_figures(report):
    return summarize_quicktest_end(report['end'], 'udp', 'download', report)


@pytest.mark.parametrize('extra', [{}, {'server_output_text': ''}])
def test_what_the_server_sends_after_the_end_is_not_lost(extra):
    """300 ms away, a clean link: 1250 datagrams left the server after the box stopped."""
    found = download_figures({**delayed(), **extra})

    assert (found['lost_packets'], found['lost_percent']) == (0, 0)


def test_a_cut_before_the_end_is_still_counted():
    found = download_figures(delayed('udp_cut_download'))

    assert found['lost_packets'] == 16669 - 12532 + 1
    assert found['total_packets'] == 16669


def with_counted(report, packets):
    end = report['end']
    received = {**end['sum_received'], 'packets': packets, 'bytes': packets * 1200}
    return {**report, 'intervals': [], 'end': {**end, 'sum_received': received}}


def test_a_cut_on_a_delayed_link_counts_only_what_left_in_time():
    found = download_figures(with_counted(delayed(), 12669))

    assert (found['lost_packets'], found['total_packets']) == (4000, 16669)


@pytest.mark.parametrize('missing, lost', [(1, 0), (2, 0), (21, 21)])
def test_the_last_datagrams_still_on_their_way_are_not_a_loss(missing, lost):
    """2083 datagrams a second: 2 of them are 1 ms."""
    found = download_figures(with_counted(delayed(), 16669 - missing))

    assert found['lost_packets'] == lost
