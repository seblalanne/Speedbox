"""Lot 6: translated messages, file names, confirmations, visible errors, partial results."""
import json
import re

import pytest
from pages import ROOT, expanded, needs_node, run_page

from measure.mtr_tools import LOSS_DEGRADED_MAX, LOSS_WARN_MAX

pytestmark = needs_node

LOG = 'document.getElementById("log").value'
TOASTS = 'document.getElementById("toast-container").children.map(c => c.textContent)'
OFFLINE = 'fetch = () => Promise.reject(new Error("offline"));'
STAMP = '2026-01-01T00:00:00+00:00'


def text(element_id, prop='textContent'):
    return f'document.getElementById("{element_id}").{prop}'


def test_the_start_message_has_no_raw_placeholder():
    message = {'message_key': 'srv.test_started', 'direction': 'upload', 'protocol': 'udp',
               'server': 'h.test'}

    log = run_page('speedtest.html', f'fire("iperf3_started", {json.dumps(message)})',
                   probe=LOG)['probe']

    assert log == 'Test Montant UDP vers h.test...\n'


@pytest.mark.parametrize('template', sorted(p.name for p in (ROOT / 'templates').glob('*.html')))
def test_no_escape_sequence_is_displayed_as_text(template):
    markup = re.sub(r'<script>.*?</script>', '', expanded(template), flags=re.DOTALL)

    assert not re.search(r'\\u[0-9a-fA-F]{4}', markup)


@pytest.mark.parametrize('item, prefix', [
    ({'test_type': 'mtr'}, 'speedbox_mtr_'),
    ({'test_type': 'ping'}, 'speedbox_ping_'),
    ({'test_type': 'iperf3'}, 'speedbox_iperf3_'),
    ({}, 'speedbox_iperf3_'),
    ({'test_type': 'iperf3', 'quicktest': True}, 'speedbox_quicktest_'),
])
def test_the_downloaded_file_is_named_after_its_test(item, prefix):
    record = {**item, 'file': 'a.json', 'timestamp': STAMP}
    driver = ('var names = []; saveJson = (data, name) => names.push(name); downloadResult(0)')

    names = run_page('history.html', driver, {'/api/history': [record]}, probe='names')['probe']

    assert names[0].startswith(prefix)


def history_page(items):
    written = run_page('history.html', responses={'/api/history': items})['written']
    return ''.join(written)


def quicktest_item(**extra):
    return {'quicktest': True, 'quicktest_id': 'q', 'test_type': 'iperf3', 'type': 'iperf3',
            'protocol': 'tcp', 'timestamp': STAMP, **extra}


def test_an_interrupted_quicktest_shows_no_zero_measure():
    mtr = quicktest_item(test_type='mtr', type='mtr', hubs=[], total_steps=4)

    page = history_page([mtr])

    assert '0.0' not in page.split('qt-detail')[0]
    assert not re.search(r'(?<![\d.])0%', page)
    assert 'Incomplet : 1/4' in page


def test_a_complete_quicktest_is_not_marked_incomplete():
    page = history_page([quicktest_item(upload_mbps=50, total_steps=1)])

    assert 'Incomplet' not in page and '50.0' in page


def test_a_failed_step_is_announced_at_the_end_of_a_quicktest():
    driver = ('fire("quicktest_started", {total_steps: 2});'
              'fire("quicktest_step", {status: "done", step: 1, total: 2,'
              ' result: {type: "iperf3", protocol: "tcp", server_name: "a"}});'
              'fire("quicktest_step", {status: "error", step: 2, total: 2, label: "x"});'
              'fire("quicktest_complete", {test_name: "T", total_steps: 2})')
    probe = f'[{text("qt-complete-title")}, {text("qt-complete-msg")}]'

    title, message = run_page('speedtest.html', driver, probe=probe)['probe']

    assert 'échecs' in title and '1/2' in message


def test_a_failed_manual_test_says_there_is_no_measure():
    driver = 'fire("iperf3_error", {message: "boom"})'
    probe = f'[{text("test-failure")}, {text("test-failure", "style.display")}]'

    message, display = run_page('speedtest.html', driver, probe=probe)['probe']

    assert 'aucune mesure' in message and 'boom' in message and display == 'block'


def test_a_failed_mtr_says_there_is_no_measure():
    driver = 'fire("diag_error", {tool: "mtr", message_key: "srv.mtr_timeout"})'

    meta = run_page('diagnostic.html', driver, probe=text('mtr-meta'))['probe']

    assert 'aucune mesure' in meta


@pytest.mark.parametrize('driver', [
    'document.getElementById("ip-mode").value = "dhcp"; applyIP()', 'addVlan()', 'delVlan()',
])
def test_a_network_change_is_confirmed_first(driver):
    spy = 'var asked = []; confirm = m => { asked.push(m); return false; };'
    probe = '[asked, requests.filter(r => r.method === "POST").length]'

    asked, posts = run_page('network.html', spy + driver, probe=probe)['probe']

    assert len(asked) == 1 and 'coup' in asked[0].lower()
    assert posts == 0


@pytest.mark.parametrize('driver, target', [
    ('ftpTest()', 'ftpStatus'), ('ftpSave()', 'ftpStatus'), ('ftpSend()', 'sendStatus'),
    ('addVlan()', 'vlan-result'), ('delVlan()', 'vlan-result'),
    ('loadFtpConfig()', 'ftpStatus'), ('loadNetConfig()', 'ip-result'),
])
def test_an_unreachable_box_is_reported_on_the_network_page(driver, target):
    shown = run_page('network.html', OFFLINE + driver, probe=text(target))['probe']

    assert 'SpeedBox' in shown


@pytest.mark.parametrize('template, driver, target', [
    ('speedtest.html', 'loadServers()', 'server-list'),
    ('speedtest.html', 'loadPublicServers()', 'pub-empty-msg'),
    ('speedtest.html', 'openQuickTest()', 'qt-fav-chips'),
    ('history.html', 'loadHistory()', 'history-error'),
])
def test_a_failed_load_is_visible(template, driver, target):
    probe = f'[{text(target)}, {text(target, "innerHTML")}]'

    shown = run_page(template, OFFLINE + driver, probe=probe)['probe']

    assert 'SpeedBox' in ''.join(shown)


@pytest.mark.parametrize('template, driver', [
    ('index.html', 'refreshStatus()'), ('network.html', 'refreshNet()'),
])
def test_a_stale_status_is_flagged(template, driver):
    shown = run_page(template, OFFLINE + driver,
                     probe=text('status-error', 'style.display'))['probe']

    assert shown == 'block'


@pytest.mark.parametrize('response, expected', [
    ({'success': True, 'message_key': 'srv.static_applied', 'iface': 'eth0'}, 'sur eth0'),
    ({'success': True, 'message_key': 'srv.vlan_deleted', 'vlan_id': 7}, 'VLAN 7'),
])
def test_network_messages_are_filled(response, expected):
    responses = {'/api/network/apply': response}

    shown = run_page('network.html', 'applyIP()', responses, text('ip-result'))['probe']

    assert expected in shown and '{' not in shown


@pytest.mark.parametrize('loss, loss_class', [
    (0, 'good'), (LOSS_WARN_MAX, 'warn'), (LOSS_DEGRADED_MAX, 'degraded'),
    (LOSS_DEGRADED_MAX + 1, 'critical'),
])
def test_pages_judge_loss_like_the_server(loss, loss_class):
    assert run_page('history.html', probe=f'lossClass({loss})')['probe'] == loss_class


@pytest.mark.parametrize('template', ['diagnostic.html', 'history.html'])
def test_mtr_results_come_with_a_legend(template):
    markup = expanded(template)

    assert 'data-i18n="mtr.legend"' in markup and 'data-i18n="mtr.intermediate"' in markup


def test_both_languages_have_the_same_keys():
    probe = ('[Object.keys(TRANSLATIONS.fr).filter(k => !(k in TRANSLATIONS.en)),'
             ' Object.keys(TRANSLATIONS.en).filter(k => !(k in TRANSLATIONS.fr))]')

    assert run_page('index.html', probe=probe)['probe'] == [[], []]


def test_every_key_used_by_a_page_exists():
    markup = ''.join(expanded(p.name) for p in (ROOT / 'templates').glob('*.html'))
    keys = sorted(set(re.findall(r'data-i18n(?:-[a-z]+)?="([\w.]+)"', markup))
                  | set(re.findall(r"\bt\('([a-z]+\.\w+)'", markup)))
    probe = f'{json.dumps(keys)}.filter(k => !(k in TRANSLATIONS.fr))'

    assert run_page('index.html', probe=probe)['probe'] == []
