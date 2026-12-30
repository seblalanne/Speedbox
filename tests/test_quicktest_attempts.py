"""A step that had to be played again says so, in the results and in the history."""
import json

import pytest
from conftest import saved_results
from pages import needs_node, run_page
from test_quicktest import HOST, loopback, run, steps

import web.servers

RESULT = {'protocol': 'udp', 'label': 'UDP 100M ↑ - Lab', 'direction': 'upload'}


def fail_first_udp(failures):
    left = [failures]

    def answer(cmd):
        if '-u' in cmd and left[0]:
            left[0] -= 1
            return {'stdout': '{"error": "server busy"}'}
        return loopback(cmd)
    return answer


@pytest.mark.parametrize('failures, attempt', [(1, 2), (2, 3)])
def test_a_replayed_step_keeps_the_attempt_that_succeeded(app, send, fake_popen, failures,
                                                          attempt):
    web.servers.save_servers([{'name': 'Lab', 'host': HOST, 'port': 5300, 'favorite': True}])
    fake_popen(fail_first_udp(failures))

    events = run(send)

    done = {d['step']: d['result'] for d in steps(events, 'done')}
    assert done[2]['attempt'] == attempt
    assert [step for step, result in done.items() if 'attempt' in result] == [2]
    stored = [data for data in saved_results(app).values() if 'attempt' in data]
    assert [(data['step'], data['attempt']) for data in stored] == [(2, attempt)]


@needs_node
@pytest.mark.parametrize('extra, shown', [({}, 'UDP 100M ↑ - Lab'),
                                          ({'attempt': 1}, 'UDP 100M ↑ - Lab'),
                                          ({'attempt': 2}, 'UDP 100M ↑ - Lab · 2e essai'),
                                          ({'attempt': 3}, 'UDP 100M ↑ - Lab · 3e essai')])
def test_the_label_of_a_result_names_the_attempt_only_after_the_first(extra, shown):
    result = run_page('history.html', probe=f'resultLabel({json.dumps({**RESULT, **extra})})')

    assert result['probe'] == shown


@needs_node
def test_the_history_shows_the_attempt_on_both_screen_sizes():
    item = {**RESULT, 'type': 'iperf3', 'attempt': 2, 'quicktest_id': 'q', 'server_name': 'Lab',
            'server': 'lab', 'step': 2, 'total_steps': 2, 'timestamp': '2026-12-30T10:00:00Z',
            '_idx': 0}
    probe = ('[document.getElementById("quicktest-cards").innerHTML,'
             ' document.getElementById("quicktest-body").children'
             '.map(row => row.children.map(cell => cell.innerHTML).join("")).join("")]')

    cards, table = run_page('history.html', f'renderQuicktest([{json.dumps(item)}])',
                            probe=probe)['probe']

    assert '2e essai' in cards
    assert '2e essai' in table


def test_the_attempt_is_translated():
    with open('static/js/i18n.js') as f:
        content = f.read()

    assert "'common.attempt_no': '{n}e essai'" in content
    assert "'common.attempt_no': 'attempt {n}'" in content


@needs_node
@pytest.mark.parametrize('attempt, named', [(1, False), (3, True)])
def test_a_step_that_never_succeeded_names_its_last_attempt(attempt, named):
    step = {'status': 'error', 'step': 2, 'attempt': attempt, 'server_name': 'Lab',
            'label': 'UDP 100M ↑ - Lab', 'error': 'server busy'}
    probe = 'qtFailuresHtml(qtServerKey(2, "Lab"))'

    html = run_page('speedtest.html', f'qtView.steps[2] = {json.dumps(step)}',
                    probe=probe)['probe']

    assert 'UDP 100M' in html
    assert (f'{attempt}e essai' in html) is named
