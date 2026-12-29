"""Second review and accessibility audit of the live MTR."""
import json
import subprocess
import time

import pytest
from pages import needs_node, run_page
from test_quicktest_mtr_live import card, history, loaded, mtr_event, screen
from test_quicktest_mtr_views import udp

from measure import hop_lookup, mtr_follow

LINES = ('x 0 1', 'h 0 10.0.0.1', 'p 0 100 1')


class Job:
    stopped = False


def test_the_end_waits_once_and_tells_what_is_recorded(monkeypatch):
    def slow_name(address):
        time.sleep(30)

    monkeypatch.setattr(hop_lookup, 'name_of', slow_name)
    monkeypatch.setattr(hop_lookup, 'WAIT_SECONDS', 0.3)
    told = []
    follower = mtr_follow.Follower(Job(), lambda name, message: told.append(message), 1, 5)
    for line in LINES:
        follower.read(line)

    start = time.monotonic()
    report = follower.conclude(follower.report('10.0.0.1', '', 0))

    assert 0.3 <= time.monotonic() - start < 0.5
    assert told[-1]['state'] == 'done'
    assert [hub['hostname'] for hub in told[-1]['hops']] == [
        hub['hostname'] for hub in report['hubs']]


@pytest.mark.parametrize('failure', [
    FileNotFoundError('dig'), subprocess.TimeoutExpired('dig', 3), PermissionError('dig')])
def test_a_missing_or_slow_dig_leaves_the_hop_unnamed(monkeypatch, failure):
    def run(cmd, **kwargs):
        assert kwargs['timeout'] > 0
        raise failure

    monkeypatch.setattr(subprocess, 'run', run)

    assert hop_lookup.name_of('10.0.0.1') is None and hop_lookup.as_of('8.8.8.8') is None


@pytest.mark.parametrize('output, name', [
    ('gw.example.\n', 'gw.example'), ('', None), (';; connection timed out\n', None)])
def test_the_name_is_asked_to_the_dns_within_a_delay(monkeypatch, output, name):
    asked = []

    def run(cmd, **kwargs):
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, output, '')

    monkeypatch.setattr(subprocess, 'run', run)

    assert hop_lookup.name_of('10.0.0.1') == name
    assert asked[0][0] == 'dig' and asked[0][-2:] == ['-x', '10.0.0.1']
    assert hop_lookup.name_of('???') is None


@needs_node
def test_a_trace_at_rest_without_hops_says_so_in_both_layouts_of_the_history():
    rest = {'quicktest': True, 'quicktest_id': 'q', 'type': 'mtr', 'test_type': 'mtr',
            'server_name': 'Lab', 'step': 1, 'total_steps': 3, 'hops': 0, 'hubs': [],
            'last_hop_loss': 0, 'last_hop_avg': 0, 'timestamp': '2026-01-01T00:00:00+00:00'}

    html = history(rest, udp(2, 'upload'))

    assert html.count('pas de mesure') == 2 and '0.0 ms' not in html


@needs_node
def test_the_tab_trap_reaches_the_folded_results():
    probe = """(function() { var asked;
        keepFocusInside({shiftKey: false, preventDefault: function() {}},
            {querySelectorAll: function(s) { asked = s; return []; }, contains: function() {}});
        return asked; })()"""

    assert 'summary' in run_page('speedtest.html', probe=probe)['probe']


@needs_node
def test_the_focus_stays_on_its_summary_when_the_list_is_redrawn():
    driver = """var focused = [];
        document.activeElement = {getAttribute: function() { return 'summary-server-0'; }};
        document.querySelector = function(selector) {
            return {focus: function() { focused.push(selector); }}; };
        qtRenderList();"""

    found = run_page('speedtest.html', driver, probe='focused')['probe']

    assert found == ['[data-focus="summary-server-0"]']


def alert(*events):
    started = {'total_steps': 8, 'test_name': 't', 'pause_seconds': 10, 'plan': [
        {'server_index': 0, 'server_name': 'A', 'kind': 'udp', 'name': 'UDP ↑', 'duration': 60,
         'streams': 1, 'direction': 'upload'}]}
    step = ('quicktest_step', {'step': 1, 'total': 8, 'status': 'running', 'attempt': 1,
                               'label': 'x', 'server_name': 'A'})
    driver = (f'fire("quicktest_started", {json.dumps(started)});'
              f'{json.dumps([step, *events])}.forEach(e => fire(e[0], e[1]));')
    probe = 'document.getElementById("qt-mtr-alert").textContent'
    return run_page('speedtest.html', driver, probe=probe,
                    storage={'speedbox_lang': 'fr'})['probe']


@needs_node
def test_only_the_failure_of_an_mtr_is_announced():
    failed = mtr_event(1, 'failed', error='timeout', error_key='qtp.mtr_timeout', hops=[],
                       samples=[])
    done = ('quicktest_step', {'step': 1, 'total': 8, 'status': 'done', 'attempt': 1,
                               'label': 'x', 'server_name': 'A'})

    assert alert(mtr_event(1)) == ''
    assert 'trop long' in alert(failed) and 'trop long' in alert(failed, done)
    from test_templates_accessibility import elements
    nodes = {n['attrs'].get('id'): n['attrs'] for n in elements('speedtest.html')}
    assert nodes['qt-mtr-alert']['role'] == 'status'


def test_the_curve_has_a_short_name_and_is_described_by_its_summary():
    from test_templates_accessibility import elements
    nodes = {n['attrs'].get('id'): n['attrs'] for n in elements('speedtest.html')}

    canvas = nodes['qt-mtr-canvas']

    assert canvas['aria-describedby'] == 'qt-mtr-summary' and len(canvas['aria-label']) < 50


@needs_node
def test_the_loaded_block_has_a_heading_a_mute_icon_and_says_what_the_gaps_compare():
    block = card(loaded('download'))

    assert '<h4 class="path-mtr-title"><span aria-hidden="true">' in block
    assert block.count('<span class="sr-only"> par rapport au repos</span>') == 2
    assert screen()['shown'] == 'none'
