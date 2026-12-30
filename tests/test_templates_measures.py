"""Lot 2: what the pages show for each direction, for stops and for MTR hops."""
import json

import pytest
from pages import expanded, needs_node, run_page

pytestmark = needs_node

STATS = ('document.getElementById("stat-grid").children.map(c => c.innerHTML'
         '.replace(/<[^>]+>/g, "|").split("|").filter(Boolean))')


def stats_of(data):
    driver = f'fire("iperf3_complete", {{data: {json.dumps(data)}}})'
    shown = run_page('speedtest.html', driver, probe=STATS)['probe']
    return {label: value for value, label in shown}


BASE = {'protocol': 'tcp', 'duration': 10, 'sent_mbps': 11, 'received_mbps': 10,
        'sent_bytes': 2097152, 'received_bytes': 1048576}


def test_upload_is_the_default_direction():
    assert run_page('speedtest.html', probe='currentDirection')['probe'] == 'upload'


def test_a_download_shows_no_upload_rate():
    stats = stats_of({**BASE, 'direction': 'download', 'download_mbps': 10})

    assert stats['Débit descendant'] == '10 Mbps'
    assert stats['Débit émis par le serveur'] == '11 Mbps'
    assert stats['Volume émis par le serveur'] == '2.0 Mo'
    assert 'Débit montant' not in stats and 'Volume émis' not in stats


def test_an_upload_shows_no_download_rate():
    stats = stats_of({**BASE, 'direction': 'upload', 'upload_mbps': 10})

    assert stats['Débit montant'] == '10 Mbps'
    assert 'Débit descendant' not in stats


def test_bidir_udp_shows_both_directions():
    stats = stats_of({**BASE, 'protocol': 'udp', 'direction': 'bidir', 'upload_mbps': 10,
                      'download_mbps': 8, 'lost_percent': 1, 'jitter_ms': 2,
                      'download_lost_percent': 3, 'download_jitter_ms': 4})

    assert (stats['Débit montant'], stats['Débit descendant']) == ('10 Mbps', '8 Mbps')
    assert (stats['Perte descendante'], stats['Gigue descendante']) == ('3%', '4 ms')


def test_a_stop_is_neither_an_error_nor_a_completion():
    driver = 'fire("iperf3_stopped", {message_key: "srv.stopped_by_user"})'
    probe = ('[document.getElementById("log").value,'
             ' document.getElementById("toast-container").children.map(c => c.className),'
             ' document.getElementById("btn-start").disabled]')

    log, toasts, disabled = run_page('speedtest.html', driver, probe=probe)['probe']

    assert log == 'Test arrêté par utilisateur\n'
    assert toasts == ['toast info'] and disabled is False


@pytest.mark.parametrize('record, up, down', [
    ({'direction': 'upload', 'upload_mbps': 7}, 7, None),
    ({'direction': 'download', 'download_mbps': 7}, None, 7),
    ({'direction': 'bidir', 'upload_mbps': 7, 'download_mbps': 6}, 7, 6),
    # Results saved before this version
    ({'direction': 'download', 'sent_mbps': 8, 'received_mbps': 7}, None, 7),
    ({'direction': 'bidir', 'sent_mbps': 8, 'received_mbps': 7}, 7, None),
    ({'sent_mbps': 8, 'received_mbps': 7}, 7, None),
])
def test_history_rates_follow_the_direction(record, up, down):
    probe = f'directionRates({json.dumps(record)})'

    assert run_page('history.html', probe=probe)['probe'] == {'up': up, 'down': down}


HUBS = [{'hop': 2, 'hostname': 'silent.example', 'ip': '192.0.2.2', 'loss': 60, 'avg': 1,
         'best': 1, 'wrst': 1, 'stdev': 1, 'loss_class': 'good', 'spike': False},
        {'hop': 3, 'hostname': 'lossy.example', 'ip': '192.0.2.3', 'loss': 5, 'avg': 1,
         'best': 1, 'wrst': 1, 'stdev': 1, 'loss_class': 'warn', 'spike': False}]


def test_history_lists_only_retained_hops_by_name():
    item = {'quicktest': True, 'type': 'mtr', 'server_name': 'Lab', 'hubs': HUBS,
            'timestamp': '2026-01-01T00:00:00+00:00'}
    written = run_page('history.html', responses={'/api/history': [item]})['written']

    page = ''.join(written)
    assert 'lossy.example' in page and 'silent.example' not in page


def test_quicktest_lists_only_retained_hops_by_name():
    result = {'type': 'mtr', 'server_name': 'Lab', 'hubs': HUBS,
              'last_hop_loss': 5, 'last_hop_avg': 1}
    message = {'status': 'done', 'result': result, 'step': 1, 'total': 4}
    driver = f'fire("quicktest_step", {json.dumps(message)})'

    page = ''.join(run_page('speedtest.html', driver)['written'])

    assert 'lossy.example' in page and 'silent.example' not in page


def test_quicktest_summary_uses_the_received_rate_not_the_emitted_one():
    item = {'quicktest': True, 'type': 'iperf3', 'protocol': 'udp', 'direction': 'upload',
            'sent_mbps': 100, 'received_mbps': 61, 'timestamp': '2026-01-01T00:00:00+00:00'}

    page = ''.join(run_page('history.html', responses={'/api/history': [item]})['written'])

    assert '61.0 Mbps' in page and '100.0' not in page


def test_each_diagnostic_stop_button_names_its_tool():
    driver = ('var sent = []; socket.emit = (n, d) => sent.push([n, d]);'
              'stopDiag("ping"); stopDiag("mtr")')

    assert run_page('diagnostic.html', driver, probe='sent')['probe'] == [
        ['stop_diagnostic', {'tool': 'ping'}], ['stop_diagnostic', {'tool': 'mtr'}]]


TOASTS = 'document.getElementById("toast-container").children.map(c => c.textContent)'
LOST = 'Test interrompu : connexion avec la SpeedBox perdue'


def test_a_lost_connection_resets_a_manual_test():
    driver = ('document.getElementById("server").value = "h"; startTest(); fire("disconnect")')
    probe = (f'[{TOASTS}, document.getElementById("btn-start").disabled,'
             ' document.getElementById("btn-stop").disabled,'
             ' document.getElementById("log").value]')

    toasts, start, stop, log = run_page('speedtest.html', driver, probe=probe)['probe']

    assert (toasts, start, stop) == ([LOST], False, True)
    assert log.endswith(LOST + '\n')


def test_a_lost_connection_leaves_a_quicktest_running():
    driver = ('openQuickTest(); qtServers = [{}]; startQuickTest(); fire("disconnect")')
    probe = ('[document.getElementById("qt-step-label").textContent,'
             ' document.getElementById("qt-config").style.display,'
             ' document.getElementById("qt-progress").style.display]')

    result = run_page('speedtest.html', driver, probe=probe)['probe']

    # The window is open: it says it for good, instead of a passing message.
    notice = 'Connexion perdue : état du QuickTest inconnu.'
    assert result == [notice, 'none', 'block']


@pytest.mark.parametrize('template', ['speedtest.html', 'diagnostic.html'])
def test_a_lost_connection_says_nothing_when_idle(template):
    probe = '[' + TOASTS + ', document.getElementById("diag-output").textContent]'

    assert run_page(template, 'fire("disconnect")', probe=probe)['probe'] == [[], '']


def test_a_lost_connection_resets_the_diagnostic_tools():
    driver = ('document.getElementById("ping-host").value = "h"; runPing();'
              'document.getElementById("mtr-host").value = "h"; runMtr(); fire("disconnect")')
    probe = ('[document.getElementById("btn-ping").disabled,'
             ' document.getElementById("btn-mtr").disabled,'
             ' document.getElementById("diag-status").style.display,'
             ' document.getElementById("diag-output").textContent]')

    ping, mtr, status, output = run_page('diagnostic.html', driver, probe=probe)['probe']

    assert (ping, mtr, status) == (False, False, 'none')
    assert LOST in output


def test_the_quicktest_window_shows_upload_and_download():
    result = {'type': 'iperf3', 'protocol': 'tcp', 'server_name': 'Lab', 'direction': 'upload',
              'sent_mbps': 100, 'received_mbps': 61, 'upload_mbps': 61}
    message = {'status': 'done', 'result': result, 'step': 1, 'total': 4}

    page = ''.join(run_page('speedtest.html',
                            f'fire("quicktest_step", {json.dumps(message)})')['written'])

    assert 'Montant <span aria-hidden="true">↑</span>: <strong style="color:#10b981;">61 Mbps' in page
    assert 'Descendant <span' not in page  # a one way test says nothing of the other
    assert '100' not in page.split('Lab')[1].split('Streams')[0].replace('1000', '')


def test_the_target_rate_says_it_applies_to_each_stream():
    page = expanded('speedtest.html')

    assert 'data-i18n="speedtest.per_stream"' in page
    assert 'data-i18n="qt.bitrate_hint"' in page


def test_downloading_asks_for_the_full_result():
    item = {'file': 'a_1.json', 'test_type': 'iperf3', 'timestamp': '2026-01-01T00:00:00'}

    requests = run_page('history.html', 'downloadResult(0); downloadQtGroup([0])',
                        {'/api/history': [item]}, probe='requests')['probe']

    assert [r['url'] for r in requests][1:] == ['/api/history/a_1.json'] * 2
