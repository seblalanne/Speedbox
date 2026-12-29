"""Lot 4: a UDP run that could not emit the requested rate proves nothing."""
import json

import pytest
from conftest import read_fixture, saved_results

import web.servers
from measure import link_info
from measure.iperf_tools import judge_udp_rate
from storage import results_store

SERVER = '192.0.2.10'
ALERT = {'raspberry_pi': True, 'interface': 'eth0', 'speed_mbps': 1000}


@pytest.mark.parametrize('result, inconclusive', [
    ({'sent_mbps': 100}, False),
    ({'sent_mbps': 98}, False),
    ({'sent_mbps': 97.99}, True),
    ({'sent_mbps': 101}, False),
    ({'sent_mbps': 100, 'download_sent_mbps': 90}, True),
    ({'sent_mbps': 90, 'download_sent_mbps': 100}, True),
    ({}, True),
])
def test_judges_the_emitted_rate_with_a_two_percent_margin(result, inconclusive):
    assert judge_udp_rate(result, 100_000_000) == {
        'requested_mbps': 100.0, 'inconclusive': inconclusive}


def final(send, app, fake_popen, fixture, **options):
    fake_popen(lambda cmd: {'stdout': read_fixture(fixture)})
    result = dict(send('start_iperf3', {'server': SERVER, **options}))['iperf3_complete']['data']
    [stored] = saved_results(app).values()
    assert {k: v for k, v in stored.items() if k != 'iperf3'} == result
    return result


@pytest.mark.parametrize('bandwidth, threads, requested, inconclusive', [
    ('20M', 1, 20.0, False), ('50M', 1, 50.0, True),
    ('10M', 2, 20.0, False), ('0', 1, 1000.0, True),
])
def test_marks_and_saves_a_manual_udp_result(app, send, fake_popen, bandwidth, threads,
                                             requested, inconclusive):
    result = final(send, app, fake_popen, 'udp_upload.json', protocol='udp',
                   bandwidth=bandwidth, threads=threads)

    assert (result['requested_mbps'], result['inconclusive']) == (requested, inconclusive)


def test_tcp_results_are_not_judged(app, send, fake_popen):
    result = final(send, app, fake_popen, 'tcp_upload.json')

    assert 'inconclusive' not in result and 'link_alert' not in result


def test_the_alert_is_saved_with_a_manual_result(app, send, fake_popen, monkeypatch):
    monkeypatch.setattr(link_info, 'detect_alert', lambda: ALERT)

    assert final(send, app, fake_popen, 'tcp_upload.json')['link_alert'] == ALERT


def test_quicktest_marks_udp_steps_and_keeps_the_alert(app, send, fake_popen, monkeypatch):
    monkeypatch.setattr(link_info, 'detect_alert', lambda: ALERT)
    web.servers.save_servers([{'name': 'x', 'host': 'ok.lan', 'favorite': True}])
    fake_popen(lambda cmd: {'stdout': read_fixture(
        'mtr_json_loopback.json' if cmd[0] == 'mtr'
        else 'udp_upload.json' if '-u' in cmd else 'tcp_upload.json')})

    events = send('start_quicktest', {'target_bitrate': 100})

    results = [d['result'] for n, d in events
               if n == 'quicktest_step' and d['status'] == 'done']
    _, udp, _, tcp, *_ = results
    assert (udp['requested_mbps'], udp['inconclusive']) == (100.0, True)
    assert 'inconclusive' not in tcp
    assert [r.get('link_alert') for r in results] == [None] + [ALERT] * 6
    stored = [r for r in saved_results(app).values() if r['step'] == 2]
    assert stored[0]['inconclusive'] is True and stored[0]['link_alert'] == ALERT


def test_old_results_still_load(tmp_path):
    old = {'test_type': 'iperf3', 'protocol': 'udp', 'timestamp': '2026-01-01T00:00:00'}
    (tmp_path / 'old.json').write_text(json.dumps(old))

    assert results_store.load(str(tmp_path)) == [{**old, 'file': 'old.json'}]
    assert results_store.load_one(str(tmp_path), 'old.json') == old
