"""UDP seconds above the target: iperf3 catches up in a burst after its sender stalled."""
import json

import pytest
import test_qualification_measures as base
from pages import run_page

import web.servers
from measure.iperf_tools import judge_udp_step
from qualification import measures

recorder = base.recorder
REQUESTED = 50_000_000
SENT = {'sent_mbps': 50.0}


def intervals(*mbps, seconds=1.0, **extra):
    return {'intervals': [{'sum': {'bits_per_second': value * 1e6, 'seconds': seconds, **extra}}
                          for value in mbps]}


@pytest.mark.parametrize('peak', [50.0, 50.75, 52.49])
def test_the_measured_jitter_of_a_normal_run_is_accepted(peak):
    assert judge_udp_step(SENT, intervals(50.0, peak), REQUESTED) == {
        'requested_mbps': 50.0, 'inconclusive': False}


def test_a_burst_above_the_target_is_reported():
    judged = judge_udp_step(SENT, intervals(50.0, 3.0, 197.2, 50.0), REQUESTED)

    assert judged == {'requested_mbps': 50.0, 'inconclusive': True, 'rate_exceeded': True,
                      'peak_mbps': 197.2, 'under_emitted': False,
                      'peak_source': 'sent'}


def test_a_burst_does_not_hide_a_deficit():
    judged = judge_udp_step({'sent_mbps': 40.0}, intervals(80.0), REQUESTED)

    assert judged['under_emitted'] is True and judged['rate_exceeded'] is True


@pytest.mark.parametrize('report', [
    {}, {'intervals': [{}]}, intervals(200.0, seconds=0.01), intervals(200.0, omitted=True),
])
def test_what_is_not_a_whole_second_is_not_judged(report):
    assert 'rate_exceeded' not in judge_udp_step(SENT, report, REQUESTED)


def udp_output(*mbps):
    interval = {'start': 0, 'end': 1, 'seconds': 1, 'jitter_ms': 0.01, 'lost_packets': 0,
                'packets': 100}
    total = {'bits_per_second': 20e6, 'jitter_ms': 0.01, 'lost_packets': 0, 'packets': 100,
             'bytes': 1}
    report = {'intervals': [{'sum': {**interval, 'bits_per_second': value * 1e6}}
                               for value in mbps],
              'end': {'sum': total, 'sum_sent': total, 'sum_received': total}}
    return {'stdout': json.dumps(report)}


@pytest.mark.parametrize('direction, reason', [('upload', 'rate_exceeded'),
                                               ('download', 'received_above_rate')])
def test_a_qualification_step_above_its_rate_is_inconclusive(recorder, fake_popen, direction, reason):
    fake_popen(lambda cmd: udp_output(20.0, 60.0))
    result = measures.udp_step(recorder[0], '192.0.2.10', base.PORTS, base.STEP, lambda s: None,
                               direction)

    assert result['inconclusive'] is True and result['peak_mbps'] == 60.0
    assert result['inconclusive_reasons'] == [reason]


def test_a_quicktest_step_above_its_rate_is_recorded(app, fake_popen, send):
    web.servers.save_servers([{'name': 'Lab', 'host': 'lab.lan', 'port': 5201, 'favorite': True}])
    fake_popen(lambda cmd: udp_output(20.0, 60.0) if '-u' in cmd else {'returncode': 1})

    events = send('start_quicktest', {'test_name': 'burst', 'target_bitrate': 20})

    done = [data['result'] for name, data in events
            if name == 'quicktest_step' and data['status'] == 'done']
    assert done and all(r['rate_exceeded'] and r['peak_mbps'] == 60.0 for r in done)


BURST = {'protocol': 'udp', 'type': 'iperf3', 'requested_mbps': 50, 'inconclusive': True,
         'rate_exceeded': True, 'peak_mbps': 197.2, 'under_emitted': False,
         'server_name': 'Lab', 'direction': 'upload', 'lost_percent': 0, 'jitter_ms': 0}


def test_the_note_names_the_burst_and_not_the_machine():
    notes = run_page('speedtest.html', probe=f'resultNotes({json.dumps(BURST)})')['probe']

    assert len(notes) == 1 and '197.2' in notes[0] and 'limitante' not in notes[0]


def test_both_notes_when_both_happened():
    both = json.dumps({**BURST, 'under_emitted': True})

    assert len(run_page('speedtest.html', probe=f'resultNotes({both})')['probe']) == 2


def test_the_quicktest_summary_names_the_burst():
    message = {'status': 'done', 'result': BURST, 'step': 2, 'total': 4}
    driver = (f'fire("quicktest_step", {json.dumps(message)});'
              'fire("quicktest_complete", {total_steps: 4})')

    page = ''.join(run_page('speedtest.html', driver)['written'])

    assert '197.2' in page and 'inférieur au débit demandé' not in page


def test_one_datagram_more_is_not_a_burst():
    """100 kbit/s is 10.4 datagrams a second: 11 of them make 105.6 %."""
    report = intervals(11 * 1200 * 8 / 1e6)

    assert 'rate_exceeded' not in judge_udp_step({'sent_mbps': 0.1}, report, 100_000)


def test_three_datagrams_more_are_reported():
    report = intervals(14 * 1200 * 8 / 1e6)

    assert judge_udp_step({'sent_mbps': 0.1}, report, 100_000)['rate_exceeded'] is True


# Lines printed by iperf 3.18 on the sending server of a `-R` run
SERVER_TEXT = """Accepted connection from 127.0.0.1, port 32864
[ ID] Interval           Transfer     Bitrate         Total Datagrams
[  5]   0.00-1.00   sec  5.96 MBytes  50.0 Mbits/sec  5210
[  5]   1.00-2.00   sec  5.96 MBytes  {rate} Mbits/sec  5210
- - - - - - - - - - - - - - - - - - - - - - - - -
[ ID] Interval           Transfer     Bitrate         Jitter    Lost/Total Datagrams
[  5]   0.00-2.00   sec  11.9 MBytes  900 Mbits/sec  0.000 ms  0/10420 (0%)  sender
"""


def server_report(received, sent):
    return {**intervals(50.0, received), 'server_output_text': SERVER_TEXT.format(rate=sent)}


def server_json(received, sent):
    rows = [{'sum': {'bits_per_second': value * 1e6, 'seconds': 1, 'sender': True}}
            for value in (50.0, sent)]
    return {**intervals(50.0, received), 'server_output_json': {'intervals': rows}}


@pytest.mark.parametrize('build', [server_report, server_json])
def test_on_the_way_down_the_emitter_is_judged(build):
    jitter = judge_udp_step(SENT, build(60.0, 50.0), REQUESTED, 'download')
    burst = judge_udp_step(SENT, build(50.0, 197.0), REQUESTED, 'download')

    assert 'rate_exceeded' not in jitter
    assert burst['peak_mbps'] == 197.0 and burst['peak_source'] == 'sent'


@pytest.mark.parametrize('extra', [{}, {'server_output_text': 'unreadable'},
                                   {'server_output_json': {'intervals': 7}}])
def test_without_the_server_intervals_reception_has_a_wider_margin(extra):
    near = judge_udp_step(SENT, {**intervals(62.0), **extra}, REQUESTED, 'download')
    far = judge_udp_step(SENT, {**intervals(70.0), **extra}, REQUESTED, 'download')

    assert 'rate_exceeded' not in near
    assert far['rate_exceeded'] is True and far['peak_source'] == 'received'


@pytest.mark.parametrize('lang', ['fr', 'en'])
def test_a_received_peak_does_not_accuse_the_sender(lang):
    result = json.dumps({**BURST, 'direction': 'download', 'peak_source': 'received'})

    notes = run_page('speedtest.html', probe=f'resultNotes({result})',
                     storage={'speedbox_lang': lang})['probe']

    assert len(notes) == 1 and '197.2' in notes[0]
    assert 'iperf3' not in notes[0] and ('gigue' in notes[0].lower() or 'jitter' in notes[0].lower())
