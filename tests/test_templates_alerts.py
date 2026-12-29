"""Lot 4: what the pages say about the 1 Gbit/s limit and inconclusive runs."""
import json

import pytest
from pages import expanded, needs_node, run_page

pytestmark = needs_node

PI = {'raspberry_pi': True, 'interface': 'eth0', 'speed_mbps': 1000}
UDP = {'type': 'iperf3', 'protocol': 'udp', 'direction': 'upload', 'sent_mbps': 800,
       'received_mbps': 800, 'upload_mbps': 800, 'requested_mbps': 1000,
       'inconclusive': True, 'link_alert': PI, 'server_name': 'Lab',
       'timestamp': '2026-01-01T00:00:00+00:00'}
ENGLISH = 'localStorage.getItem = () => "en";'


def test_the_alert_text_names_the_causes():
    probe = f'linkAlertText({json.dumps(PI)})'

    text = run_page('speedtest.html', probe=probe)['probe']

    assert 'Raspberry Pi' in text and 'eth0' in text and '948 Mbit/s' in text


def test_the_alert_does_not_assert_an_unknown_speed():
    alert = {'raspberry_pi': True, 'interface': None, 'speed_mbps': None}

    text = run_page('speedtest.html', probe=f'linkAlertText({json.dumps(alert)})')['probe']

    assert 'Port réseau' not in text and 'Raspberry Pi' in text


def test_the_alert_is_shown_before_any_test_in_both_places():
    probe = ('["link-alert", "qt-link-alert"].map(id => { var e = document.getElementById(id);'
             ' return [e.style.display, e.textContent]; })')

    shown = run_page('speedtest.html', responses={'/api/link-alert': {'alert': PI}},
                     probe=probe)['probe']

    assert [display for display, _ in shown] == ['block', 'block']
    assert all('948' in text for _, text in shown)


def test_no_alert_keeps_the_banner_hidden():
    probe = 'document.getElementById("link-alert").style.display'

    shown = run_page('speedtest.html', responses={'/api/link-alert': {'alert': None}},
                     probe=probe)['probe']

    assert shown == 'none'


@pytest.mark.parametrize('setup, word', [('', 'non concluant'), (ENGLISH, 'inconclusive')])
def test_a_manual_result_says_it_is_inconclusive(setup, word):
    driver = f'{setup} fire("iperf3_complete", {{data: {json.dumps(UDP)}}})'
    probe = ('[document.getElementById("result-notes").textContent,'
             ' document.getElementById("log").value]')

    notes, log = run_page('speedtest.html', driver, probe=probe)['probe']

    assert word in notes.lower() and '948' in notes
    assert word in log.lower()


def test_an_old_result_has_no_note():
    assert run_page('speedtest.html', probe='resultNotes({protocol: "udp"})')['probe'] == []


def test_the_quicktest_window_shows_the_notes():
    message = {'status': 'done', 'result': UDP, 'step': 2, 'total': 4}

    page = ''.join(run_page('speedtest.html',
                            f'fire("quicktest_step", {json.dumps(message)})')['written'])

    assert 'non concluant' in page.lower() and '948' in page


@pytest.mark.parametrize('extra', [{}, {'quicktest': True}])
def test_the_history_shows_the_notes(extra):
    responses = {'/api/history': [{**UDP, **extra, 'test_type': 'iperf3'}]}

    page = ''.join(run_page('history.html', responses=responses)['written'])

    assert 'non concluant' in page.lower() and '948' in page


def test_the_quicktest_target_is_bounded_in_the_form():
    page = expanded('speedtest.html')

    assert 'id="qt-bitrate" value="100" min="1" max="1000"' in page
