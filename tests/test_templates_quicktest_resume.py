"""The page follows a QuickTest it did not start, or lost for a while."""
import json
import re

import pytest
from pages import ROOT, run_page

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


LABEL = 'document.getElementById("qt-step-label").textContent'
LOST_WINDOW = ('Connexion perdue : état du QuickTest inconnu. Ci-dessous, le dernier état reçu.')
LOST_EMPTY = 'Connexion perdue : état du QuickTest inconnu.'
LAUNCH_THEN_LOSE = 'openQuickTest(); qtServers = [{}]; startQuickTest(); fire("disconnect");'


def test_a_lost_connection_does_not_claim_what_the_page_cannot_know():
    running, _, config, progress = page(LAUNCH_THEN_LOSE)

    assert (running, config, progress) == (True, 'none', 'block')
    assert page(LAUNCH_THEN_LOSE, probe=LABEL) == LOST_EMPTY
    assert page(LAUNCH_THEN_LOSE, probe=TOASTS) == []


def test_a_hidden_window_is_told_by_the_banner_alone():
    driver = state(RUNNING) + 'fire("disconnect")'

    assert page(driver, probe=TOASTS) == []
    assert page(driver, probe=BANNER) == LOST_BANNER


def test_the_english_message_does_not_claim_it_either():
    driver = 'localStorage.setItem("speedbox_lang", "en");' + LAUNCH_THEN_LOSE

    assert page(driver, probe=LABEL) == (
        'Connection lost: QuickTest status unknown.')


def test_the_return_of_the_connection_leaves_no_message():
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


# === The banner during an outage, and the keyboard once the connection is back ===

BANNER = 'document.getElementById("qt-running-text").textContent'
FOCUSED = 'document.activeElement.id'
BACK_IDLE = 'fire("disconnect"); fire("connect");' + state(IDLE)
RUNNING_BANNER = 'Un QuickTest est en cours sur la SpeedBox.'
LOST_BANNER = 'Connexion perdue : impossible de savoir si le QuickTest tourne encore.'


def test_the_banner_does_not_claim_a_quicktest_runs_during_an_outage():
    driver = state(RUNNING) + 'fire("disconnect")'

    assert page(driver, probe=BANNER) == LOST_BANNER


def test_the_english_banner_does_not_claim_it_either():
    driver = 'localStorage.setItem("speedbox_lang", "en");' + state(RUNNING) + 'fire("disconnect")'

    assert page(driver, probe=BANNER) == (
        'Connection lost: cannot tell whether the QuickTest is still running.')


def test_the_banner_says_it_again_once_the_box_confirms_it():
    driver = state(RUNNING) + 'fire("disconnect"); fire("connect");' + state(RUNNING)

    assert page(driver, probe=BANNER) == RUNNING_BANNER
    assert page(driver)[1] == ''


def test_the_banner_of_a_later_quicktest_is_not_the_one_of_the_outage():
    driver = state(RUNNING) + BACK_IDLE + state(RUNNING)

    assert page(driver, probe=BANNER) == RUNNING_BANNER


@pytest.mark.parametrize('focused', ['qt-btn-stop', 'qt-results-list'])
def test_a_quicktest_ended_during_an_outage_leaves_the_focus_in_the_window(focused):
    driver = (state(RUNNING) + f'openQuickTest(); document.getElementById("{focused}").focus();'
              + BACK_IDLE)

    assert page(driver, probe=FOCUSED) == 'qt-name'


def test_a_closed_window_does_not_take_the_focus():
    driver = state(RUNNING) + 'document.getElementById("manual-host").focus();' + BACK_IDLE

    assert page(driver, probe=FOCUSED) == 'manual-host'


# As a browser does: a hidden button takes no focus, and the window holds its controls.
FOLLOW_BUTTON = """
var banner = document.getElementById("qt-running");
var follow = document.getElementById("follow");
var takeFocus = follow.focus;
follow.focus = function() { if (banner.style.display !== "none") takeFocus(); };
banner.contains = function(el) { return el === follow; };
document.getElementById("quicktest-overlay").contains = function(el) {
    return el.id.indexOf("qt-") === 0;
};
"""


def test_closing_the_window_opened_from_the_gone_banner_keeps_the_focus_visible():
    driver = (FOLLOW_BUTTON + state(RUNNING) + 'follow.focus(); openQuickTest();' + BACK_IDLE
              + 'document.getElementById("qt-cancel").focus(); closeQuickTest()')

    assert page(driver, probe=FOCUSED) == 'btn-quicktest'


# === The window left open during an outage ===

COUNTDOWN = ('fire("quicktest_countdown", {phase: "measure", step: 1, duration: 60,'
             ' elapsed: 12});')
OPENED = state(RUNNING) + 'openQuickTest();' + COUNTDOWN
LOSE = 'fire("disconnect");'
WINDOW = ('["qt-step-label", "qt-step-counter", "qt-remaining", "qt-countdown", "qt-explain"]'
          '.map(id => document.getElementById(id).textContent)')
DOT = 'document.getElementById("qt-now").style.display'
LIST = 'document.getElementById("qt-results-list").innerHTML'
BANNER_VOICE = 'document.getElementById("qt-running").getAttribute("aria-live")'


def test_the_open_window_stops_claiming_the_quicktest_runs():
    label, counter, remaining, countdown, explain = page(OPENED + LOSE, probe=WINDOW)

    assert label == LOST_WINDOW
    assert counter.startswith('Dernier état reçu\u00a0: Test 1 sur 7')
    assert (remaining, countdown, explain) == ('', '', '')
    assert page(OPENED + LOSE, probe=DOT) == 'none'


def test_no_step_is_shown_as_running_during_an_outage():
    shown = page(OPENED + LOSE, probe=LIST)

    assert 'état inconnu' in shown
    assert 'en cours' not in shown and 'qt-state-running' not in shown


def test_the_window_is_restored_once_the_box_confirms():
    driver = OPENED + LOSE + 'fire("connect");' + state(RUNNING) + COUNTDOWN

    label, counter, remaining, countdown, _ = page(driver, probe=WINDOW)

    assert 'Test 1 sur 7' in label and counter.startswith('Test 1 sur 7')
    assert remaining and countdown == 'temps écoulé 12 s / 60 s'
    assert page(driver, probe=DOT) == ''
    assert 'en cours' in page(driver, probe=LIST)


def test_a_finished_step_does_not_keep_the_message_of_the_outage():
    done = {'running': True, 'events': [
        ['quicktest_step', {'step': 1, 'status': 'done', 'label': 'MTR - Lab', 'total': 7}]]}
    driver = OPENED + LOSE + 'fire("connect");' + state(done)

    assert page(driver, probe=LABEL) != LOST_WINDOW


@pytest.mark.parametrize('redraw', ['onLanguageChange()', 'closeQuickTest(); openQuickTest()'])
def test_a_redraw_during_an_outage_does_not_bring_back_the_running_state(redraw):
    assert page(OPENED + LOSE + redraw, probe=LABEL) == LOST_WINDOW
    assert page(OPENED + LOSE + redraw, probe=WINDOW)[3] == ''


def test_a_window_opened_during_an_outage_says_it():
    driver = state(RUNNING) + LOSE + 'openQuickTest()'

    assert page(driver, probe=LABEL) == LOST_WINDOW


def test_the_outage_is_announced_by_the_window_alone():
    assert page(OPENED + LOSE, probe=TOASTS) == []
    assert page(OPENED + LOSE, probe=BANNER_VOICE) == 'off'
    assert page(state(RUNNING) + LOSE, probe=BANNER_VOICE) == 'polite'


# === The form shown after a QuickTest that ended during an outage ===

FAVORITE = {'/api/servers': [{'name': 'Lab', 'host': '192.0.2.1', 'port': 5201,
                              'favorite': True}]}


def test_the_favorites_are_loaded_for_the_form_shown_after_an_outage():
    result = run_page('speedtest.html', OPENED + BACK_IDLE, FAVORITE,
                      probe='(startQuickTest(), [emitted, requests.map(r => r.url)])')

    emitted, urls = result['probe']
    assert emitted[-1] == 'start_quicktest'
    assert urls.count('/api/link-alert') == 2


# === What is read aloud, and how the outage looks ===

COUNT_BANNER_WRITES = """
var text = document.getElementById("qt-running-text"), writes = [];
var plain = Object.getOwnPropertyDescriptor(text, "textContent");
Object.defineProperty(text, "textContent", {get: plain.get, set: function(value) {
    writes.push(value); plain.set.call(text, value);
}});
"""


def test_the_banner_is_written_only_when_its_text_changes():
    driver = COUNT_BANNER_WRITES + state(RUNNING) + state(RUNNING) + 'openQuickTest()'

    assert page(driver, probe='writes') == [RUNNING_BANNER]


@pytest.mark.parametrize('driver, voice', [
    (state(RUNNING) + 'openQuickTest()', 'off'),
    ('openQuickTest(); qtServers = [{}]; startQuickTest()', 'off'),
    (state(RUNNING) + 'openQuickTest(); fire("disconnect"); fire("connect");' + state(RUNNING),
     'off'),
    (state(RUNNING) + 'openQuickTest(); closeQuickTest()', 'polite'),
    (state(RUNNING) + 'openQuickTest();'
     'fire("quicktest_complete", {total_steps: 7, test_name: "a"})', 'polite'),
])
def test_the_banner_is_silent_while_the_window_is_open(driver, voice):
    assert page(driver, probe=BANNER_VOICE) == voice


def test_an_outage_before_any_status_promises_none():
    driver = state({'running': True, 'events': []}) + 'openQuickTest();' + LOSE

    assert page(driver, probe=LABEL) == LOST_EMPTY


def test_the_unknown_mtr_status_is_a_sentence():
    status = 'document.getElementById("qt-mtr-status").textContent'

    assert page(OPENED + LOSE, probe=status) == 'État inconnu.'
    assert page('localStorage.setItem("speedbox_lang", "en");' + OPENED + LOSE,
                probe=status) == 'Status unknown.'


LOOK = ('[document.getElementById("qt-step-label").classList.contains("qt-lost"),'
        ' document.getElementById("qt-time").style.display]')


def test_the_outage_stands_out_and_the_time_bar_leaves():
    back = OPENED + LOSE + 'fire("connect");' + state(RUNNING)

    assert page(OPENED + LOSE, probe=LOOK) == [True, 'none']
    assert page(back, probe=LOOK) == [False, '']


@pytest.mark.parametrize('rule', [
    r'\.qt-state-retry, \.qt-state-partial, \.qt-state-unknown \{ color: #f59e0b; \}',
    r'\.qt-sentence\.qt-lost \{ color: #f59e0b; \}',
])
def test_the_unknown_state_has_the_colour_of_a_warning(rule):
    assert re.search(rule, (ROOT / 'static/css/style.css').read_text())
