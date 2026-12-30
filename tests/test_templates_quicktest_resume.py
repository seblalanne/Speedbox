"""The page follows a QuickTest it did not start, or lost for a while."""
import json

from pages import run_page

STARTED = {'total_steps': 7, 'test_name': 'away', 'pause_seconds': 10,
           'plan': [{'server_index': 0, 'server_name': 'Lab', 'kind': 'mtr', 'name': 'MTR',
                     'duration': 60, 'streams': 1}]}
RUNNING = {'running': True, 'events': [
    ['quicktest_started', STARTED],
    ['quicktest_step', {'step': 1, 'status': 'running', 'label': 'MTR - Lab', 'total': 7,
                        'attempt': 1, 'server_name': 'Lab'}]]}
IDLE = {'running': False, 'events': []}
SHOWN = ('[quickTestRunning, document.getElementById("qt-running").style.display,'
         ' document.getElementById("qt-config").style.display,'
         ' document.getElementById("qt-progress").style.display]')
TOASTS = 'document.getElementById("toast-container").children.map(c => c.textContent)'


def page(driver, probe=SHOWN):
    return run_page('speedtest.html', driver, probe=probe)['probe']


def state(value):
    return f'fire("quicktest_state", {json.dumps(value)});'


def test_the_page_asks_for_the_state_when_it_connects():
    assert page('fire("connect")', probe='emitted') == ['quicktest_sync']


def test_a_running_quicktest_is_announced_and_can_be_opened():
    running, banner, config, progress = page(state(RUNNING) + 'openQuickTest()')

    assert (running, banner, config, progress) == (True, '', 'none', 'block')


def test_the_replay_draws_the_progress():
    counter = 'document.getElementById("qt-step-counter").textContent'

    assert '1' in page(state(RUNNING), probe=counter) and '7' in page(state(RUNNING), probe=counter)


def test_the_stop_of_the_banner_stops():
    assert page(state(RUNNING) + 'stopQuickTest()', probe='[emitted, quickTestRunning]') == [
        ['stop_quicktest'], False]


LOST = 'Connexion perdue : l\'état du QuickTest s\'affichera à la reconnexion.'
LAUNCH_THEN_LOSE = 'openQuickTest(); qtServers = [{}]; startQuickTest(); fire("disconnect");'


def test_a_lost_connection_does_not_claim_what_the_page_cannot_know():
    running, _, config, progress = page(LAUNCH_THEN_LOSE)

    assert (running, config, progress) == (True, 'none', 'block')
    assert page(LAUNCH_THEN_LOSE, probe=TOASTS) == [LOST]


def test_the_english_message_does_not_claim_it_either():
    driver = 'localStorage.setItem("speedbox_lang", "en");' + LAUNCH_THEN_LOSE

    assert page(driver, probe=TOASTS) == [
        'Connection lost: the QuickTest status will show once reconnected.']


def test_the_return_of_the_connection_removes_the_message():
    driver = state(RUNNING) + 'fire("disconnect"); fire("connect");' + state(RUNNING)

    running, *_ = page(driver)

    assert running is True
    assert page(driver, probe=TOASTS) == []


def test_a_quicktest_that_ended_meanwhile_is_said_alone():
    driver = state(RUNNING) + 'fire("disconnect"); fire("connect");' + state(IDLE)

    running, banner, config, _ = page(driver)
    toasts = page(driver, probe=TOASTS)

    assert (running, banner, config) == (False, 'none', 'block')
    assert len(toasts) == 1 and 'historique' in toasts[0]


def test_an_idle_state_changes_nothing():
    assert page(state(IDLE), probe=TOASTS) == []


def test_the_refusal_of_a_second_one_shows_the_first():
    error = json.dumps({'message_key': 'srv.quicktest_running'})
    driver = f'openQuickTest(); qtServers = [{{}}]; startQuickTest(); fire("quicktest_error", {error})'

    emitted, progress = page(driver, probe='[emitted, document.getElementById("qt-progress").style.display]')

    assert emitted == ['start_quicktest', 'quicktest_sync'] and progress == 'block'
    assert 'déjà en cours' in page(driver, probe=TOASTS)[-1]


def test_hiding_the_window_does_not_stop():
    driver = state(RUNNING) + 'openQuickTest(); closeQuickTest()'

    assert page(driver, probe='[emitted, quickTestRunning]') == [[], True]


def test_the_end_hides_the_banner():
    done = 'fire("quicktest_complete", {total_steps: 7, test_name: "away"})'

    assert page(state(RUNNING) + done)[1] == 'none'
