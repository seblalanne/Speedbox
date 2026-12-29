"""Keyboard focus after a QuickTest is stopped, and messages whose figure is unknown."""
import json

import pytest
from pages import needs_node, run_page

pytestmark = needs_node

# The fake DOM has no tree: say what the banner holds, and keep the hidden-element rule.
LAYOUT = '''
var el = id => document.getElementById(id);
var follow = el("follow"), bannerStop = el("banner-stop");
el("qt-running").contains = node => node === follow || node === bannerStop;
[follow, bannerStop].forEach(node => {
    var focus = node.focus;
    node.focus = () => { if (el("qt-running").style.display !== "none") focus(); };
});
fire("quicktest_started", {total_steps: 1, test_name: "t", pause_seconds: 1, plan: []});
'''
FOCUSED = 'document.activeElement.id'


def focused(driver):
    return run_page('speedtest.html', LAYOUT + driver, probe=FOCUSED)['probe']


def test_stopping_from_the_banner_moves_the_focus_to_the_quicktest_button():
    assert focused('bannerStop.focus(); stopQuickTest();') == 'btn-quicktest'


@pytest.mark.parametrize('stop', ['stopQuickTest();', 'fire("quicktest_stopped");'])
def test_stopping_from_the_followed_window_moves_the_focus_too(stop):
    driver = 'follow.focus(); openQuickTest(); el("qt-btn-stop").focus();' + stop

    assert focused(driver) == 'btn-quicktest'


def test_a_focus_elsewhere_is_left_alone():
    assert focused('el("server").focus(); fire("quicktest_stopped");') == 'server'


def test_closing_the_completion_popup_does_not_return_to_the_hidden_banner():
    driver = ('follow.focus(); openQuickTest();'
              'fire("quicktest_complete", {test_name: "t", total_steps: 1});'
              'closeCompletePopup();')

    assert focused(driver) == 'btn-quicktest'


UDP = {'protocol': 'udp', 'sent_mbps': 8, 'inconclusive': True}


@pytest.mark.parametrize('extra', [{}, {'requested_mbps': None},
                                   {'rate_exceeded': True, 'under_emitted': True}])
@pytest.mark.parametrize('language', ['fr', 'en'])
def test_an_unknown_rate_is_shown_as_a_dash(language, extra):
    result = json.dumps({**UDP, **extra})

    notes = run_page('speedtest.html', probe=f'resultNotes({result}).join(" ")',
                     storage={'speedbox_lang': language})['probe']

    assert '- Mbit/s' in notes
    assert 'undefined' not in notes and 'null' not in notes
