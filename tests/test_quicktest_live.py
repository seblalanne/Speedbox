"""The QuickTest window says what is being done while it runs."""
import json

import pytest
from pages import needs_node, run_page
from test_templates_accessibility import elements

SERVERS = ('A', 'B')
KINDS = (('mtr', 'MTR', 1), ('udp', 'UDP 100M', 1), ('tcp', 'TCP x1', 1),
         ('tcp_parallel', 'TCP x4 @25M', 4))
PLAN = [{'server_index': index, 'server_name': server, 'kind': kind, 'name': name,
         'duration': 60, 'streams': streams}
        for index, server in enumerate(SERVERS) for kind, name, streams in KINDS]
STARTED = {'total_steps': 8, 'test_name': 't', 'pause_seconds': 10, 'plan': PLAN}


def step(number, status='running', **extra):
    entry = PLAN[number - 1]
    return ('quicktest_step', {
        'step': number, 'total': 8, 'status': status, 'attempt': 1, 'attempts': 3,
        'label': f"{entry['name']} - {entry['server_name']}",
        'server_name': entry['server_name'], **extra})


def tick(number, phase='measure', **values):
    return ('quicktest_countdown', {'step': number, 'total': 8, 'phase': phase,
                                    'duration': 60, 'label': 'x', **values})


def result(number):
    entry = PLAN[number - 1]
    value = {'type': 'iperf3', 'protocol': 'udp', 'server_name': entry['server_name'],
             'label': entry['name'], 'upload_mbps': 99.5, 'jitter_ms': 0.1,
             'lost_percent': 0, 'sent_bytes': 1, 'received_bytes': 1}
    return step(number, 'done', result=value)


def shown(*events, driver='', lang='fr'):
    """Texts of the window after the events, by element id."""
    ids = ['qt-step-label', 'qt-step-counter', 'qt-remaining', 'qt-countdown', 'qt-explain',
           'qt-attempt-info', 'qt-port-info']
    script = (f'fire("quicktest_started", {json.dumps(STARTED)});'
              f'{json.dumps(events)}.forEach(e => fire(e[0], e[1]));{driver}')
    probe = (f'[{json.dumps(ids)}.map(id => document.getElementById(id).textContent),'
             ' document.getElementById("qt-results-list").innerHTML,'
             ' document.getElementById("qt-time-bar").style.width,'
             ' document.getElementById("qt-progressbar").getAttribute("aria-valuetext")]')
    texts, steps, width, value_text = run_page(
        'speedtest.html', script, probe=probe, storage={'speedbox_lang': lang})['probe']
    return {**dict(zip(ids, texts)), 'list': steps, 'width': width, 'value_text': value_text}


@needs_node
def test_the_start_lists_the_steps_of_every_server_and_the_time_left():
    view = shown()

    assert 'Préparation du test 1 sur 8' in view['qt-step-label']
    assert view['list'].count('<li') == 8 and view['list'].count('à venir') == 8
    assert '9 min 10 s' in view['qt-remaining'] and 'estimation' in view['qt-remaining']


@needs_node
def test_a_running_step_is_explained_in_plain_words():
    view = shown(step(2), tick(2, elapsed=18, remaining=42))

    assert 'Test 2 sur 8 : UDP 100M + MTR en charge sur A' in view['qt-step-label']
    assert 'à la fin' in view['qt-step-label']
    assert 'flux régulier' in view['qt-explain']
    assert view['qt-countdown'] == 'reste 42 s'
    assert 'Test 2 sur 8' in view['qt-step-counter'] and 'serveur 1 sur 2' in view['qt-step-counter']
    # 42 s of this step, then 6 steps of 60 s and 6 pauses of 10 s
    assert '7 min 42 s' in view['qt-remaining']
    assert view['width'] == '30%' and view['value_text'] == 'Test 2 sur 8'
    assert view['list'].count('en cours') == 2  # the step and its server


@needs_node
def test_the_path_step_shows_elapsed_time_not_a_cycle_count():
    view = shown(step(1), tick(1, elapsed=12))

    assert view['qt-countdown'] == 'temps écoulé 12 s / 60 s'


@needs_node
def test_the_time_bar_never_fills_before_the_result():
    assert shown(step(2), tick(2, elapsed=59, remaining=1))['width'] == '95%'


@needs_node
def test_the_end_of_a_measure_says_it_is_calculating():
    view = shown(step(2), tick(2, 'calculating', elapsed=60, remaining=0))

    assert view['qt-step-label'] == 'Fin du test, calcul du résultat…'
    assert view['qt-countdown'] == ''


@needs_node
def test_a_result_shows_under_its_server_as_soon_as_the_step_ends():
    view = shown(step(2), result(2))

    assert '99.5' in view['list'] and view['list'].index('99.5') < view['list'].index('>B<')
    assert 'terminé' in view['list']


@needs_node
def test_no_rate_is_shown_before_it_is_measured():
    view = shown(step(2), tick(2, elapsed=30, remaining=30))

    assert 'Mbps' not in view['list']


@needs_node
def test_a_pause_names_the_next_step():
    view = shown(step(2), result(2), tick(2, 'pause', remaining=7, duration=10))

    assert 'Pause de 10 s avant : TCP x1 sur A' in view['qt-step-label']
    assert 'Test 2 terminé' in view['qt-step-label']
    assert '7 s' in view['qt-countdown'] and view['qt-explain'] == ''
    # 7 s of pause, 6 steps of 60 s and the 5 pauses between them
    assert '6 min 57 s' in view['qt-remaining']


@needs_node
def test_a_retry_and_a_port_change_are_told_apart():
    view = shown(step(2), step(2, 'error', error='boom', will_retry=True),
                 tick(2, 'retry', remaining=10, duration=10), step(2, attempt=2),
                 ('quicktest_port_retry', {'step': 2, 'failed_port': 5201, 'port': 5202}))

    assert 'tentative 2 sur 3' in view['qt-attempt-info']
    assert '5201' in view['qt-port-info'] and '5202' in view['qt-port-info']


@needs_node
def test_a_retry_pause_announces_the_new_attempt_and_no_failure():
    view = shown(step(2), step(2, 'error', error='boom', will_retry=True),
                 tick(2, 'retry', remaining=10, duration=10))

    assert 'nouvel essai' in view['qt-step-label']
    assert '✕' not in view['list'] and '↻' in view['list']


@needs_node
def test_a_final_failure_is_said_with_its_reason_and_the_test_goes_on():
    view = shown(step(2, attempt=3), step(2, 'error', attempt=3, error='boom', will_retry=False),
                 tick(2, 'pause', remaining=10, duration=10))

    assert 'boom' in view['qt-step-label'] and 'continue' in view['qt-step-label']
    assert '✕' in view['list'] and 'échec' in view['list'] and 'boom' in view['list']


@needs_node
def test_a_new_step_clears_the_retry_and_port_notices():
    view = shown(step(2, attempt=2),
                 ('quicktest_port_retry', {'step': 2, 'failed_port': 1, 'port': 2}),
                 result(2), step(3))

    assert view['qt-attempt-info'] == '' and view['qt-port-info'] == ''


@needs_node
def test_the_language_switch_translates_the_running_window():
    view = shown(step(2), tick(2, elapsed=18, remaining=42), driver='toggleLang()')

    assert 'Test 2 of 8: UDP 100M + MTR under load on A' in view['qt-step-label']
    assert view['qt-countdown'] == '42 s left' and 'queued' in view['list']


@needs_node
def test_a_stopped_quicktest_says_what_is_kept():
    script = ('fire("quicktest_stopped", {})')
    probe = 'document.getElementById("toast-container").children.map(c => c.textContent)'

    toasts = run_page('speedtest.html', script, probe=probe)['probe']

    assert toasts == ["Test arrêté. Les tests terminés restent dans l'historique."]


def test_only_single_announcements_are_live():
    nodes = {n['attrs'].get('id'): n['attrs'] for n in elements('speedtest.html')}

    for element_id in ('qt-step-label', 'qt-attempt-info', 'qt-port-info'):
        assert nodes[element_id]['role'] == 'status'
    for element_id in ('qt-countdown', 'qt-remaining', 'qt-step-counter', 'qt-results-list'):
        assert nodes[element_id].get('role') != 'status'
        assert 'aria-live' not in nodes[element_id]
    assert nodes['qt-progressbar']['role'] == 'progressbar'


@pytest.mark.parametrize('rule', ['.qt-dot', '.qt-bar-fill'])
def test_motion_is_cut_on_request(rule):
    with open('static/css/style.css') as sheet:
        reduced = sheet.read().split('/* === QUICKTEST : MOUVEMENT REDUIT === */')[1]

    assert 'prefers-reduced-motion' in reduced and rule in reduced


@needs_node
def test_a_reason_that_ends_with_a_period_is_not_doubled():
    view = shown(step(2, attempt=3),
                 step(2, 'error', attempt=3, error='No port left.', will_retry=False),
                 tick(2, 'pause', remaining=10, duration=10))

    assert 'No port left. ' in view['qt-step-label'] and '..' not in view['qt-step-label']


@needs_node
def test_a_port_change_stays_shown_when_the_attempt_then_fails():
    view = shown(step(2),
                 ('quicktest_port_retry', {'step': 2, 'failed_port': 5900, 'port': 5901}),
                 step(2, 'error', error='boom', will_retry=True))

    assert '5901' in view['qt-port-info']


def server_done():
    return [event for number in range(1, 5) for event in (step(number), result(number))]


@needs_node
def test_a_finished_server_folds_its_results_to_leave_room_for_the_current_one():
    view = shown(*server_done(), step(5), result(5))
    first, second = view['list'].split('>B<')

    assert '<details class="qt-results" ontoggle' in first and '99.5' in first
    assert '<details' not in second and '99.5' in second


@needs_node
def test_opened_results_stay_open_when_the_list_is_redrawn():
    events = [*server_done(), step(5)]
    driver = f'qtKeepOpen("server-0", true); fire("quicktest_step", {json.dumps(step(6)[1])})'

    assert '<details class="qt-results" open' in shown(*events, driver=driver)['list']


@needs_node
def test_opening_the_window_translates_its_texts():
    # the window is declared after the page has been translated
    driver = 'var calls = 0; applyTranslations = () => { calls += 1; }; openQuickTest()'

    assert run_page('speedtest.html', driver, probe='calls')['probe'] == 1


@needs_node
@pytest.mark.parametrize('end', [result(2), step(2, 'error', error='boom', will_retry=False)])
def test_the_end_of_a_step_is_announced_once_with_the_pause(end):
    before = 'Test 2 sur 8 : UDP 100M + MTR en charge sur A.'

    assert shown(step(2), end)['qt-step-label'].startswith(before)
