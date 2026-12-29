"""Untrusted data written to the page is escaped (page scripts run in node with a fake DOM)."""
import html
import json
import re

import pytest
from pages import needs_node, run_page

pytestmark = needs_node

EVIL = 'PWN\'"><img src=x onerror=alert(1)>'


def render(template, driver='', responses=None):
    return run_page(template, driver, responses)['written']


def assert_escaped(written):
    page = '\n'.join(written)
    assert 'PWN' in page, 'the data was never rendered'
    assert '<img' not in page
    assert 'PWN\'"' not in page
    for handler in re.findall(r'on\w+="([^"]*)"', page):
        assert 'PWN' not in html.unescape(handler)


def server(**extra):
    return {'name': EVIL, 'host': EVIL, 'port': EVIL, 'favorite': True, **extra}


def test_saved_servers():
    written = render('speedtest.html', responses={'/api/servers': [server()]})

    assert_escaped(written)


def test_quicktest_favorite_chips():
    written = render('speedtest.html', 'openQuickTest()', {'/api/servers': [server()]})

    assert_escaped(written)


def test_public_servers():
    entry = {'hostname': EVIL, 'port': EVIL, 'location': EVIL, 'speed': EVIL, 'region': EVIL}
    driver = 'switchPubRegion(typeof publicRegions === "undefined" ? publicServers[0].region : 0)'

    written = render('speedtest.html', driver, {'/api/public-servers': {'servers': [entry]}})

    assert_escaped(written)


def test_public_server_update_error():
    written = render('speedtest.html', 'updatePublicServers()',
                     {'/api/public-servers/update': {'success': False, 'message': EVIL}})

    assert_escaped(written)


def test_quicktest_progress_results_and_errors():
    mtr = {'type': 'mtr', 'server_name': EVIL, 'dst': EVIL, 'hops': EVIL, 'cycles': EVIL,
           'last_hop_loss': 1, 'last_hop_avg': 1,
           'hubs': [{'hop': EVIL, 'ip': EVIL, 'loss': 1, 'avg': 1, 'spike': True}]}
    udp = {'type': 'iperf3', 'server_name': EVIL, 'label': EVIL, 'protocol': 'udp',
           'sent_mbps': EVIL, 'received_mbps': EVIL, 'jitter_ms': EVIL, 'lost_percent': EVIL,
           'lost_packets': EVIL, 'total_packets': EVIL}
    tcp = {**udp, 'protocol': 'tcp', 'retransmits': EVIL, 'streams': EVIL}
    steps = [{'status': 'done', 'result': r, 'step': 1, 'total': 4} for r in (mtr, udp, tcp)]
    steps.append({'status': 'error', 'label': EVIL, 'error': EVIL, 'step': 1, 'total': 4})

    written = render('speedtest.html',
                     f'{json.dumps(steps)}.forEach(m => fire("quicktest_step", m))')

    assert_escaped(written)


def test_manual_test_stats():
    data = {'direction': 'upload', 'sent_mbps': EVIL, 'received_mbps': EVIL, 'duration': EVIL,
            'protocol': EVIL, 'jitter_ms': EVIL, 'lost_percent': EVIL, 'retransmits': 3}
    driver = (f'const d = {json.dumps(data)}; fire("iperf3_complete", {{data: d}});'
              'document.getElementById("stat-grid").children'
              '.forEach(c => { document.getElementById("x").innerHTML = c.innerHTML; });')

    assert_escaped(render('speedtest.html', driver))


def test_ftp_listing():
    written = render('network.html', 'ftpTest()',
                     {'/api/ftp/test': {'success': True, 'listing': [EVIL]}})

    assert_escaped(written)


def history_item(**extra):
    fields = ['test_name', 'server', 'server_name', 'direction', 'protocol', 'sent_mbps',
              'received_mbps', 'retransmits', 'jitter_ms', 'lost_packets', 'total_packets',
              'lost_percent', 'cycles', 'hops', 'dst', 'target', 'packets_sent',
              'packets_received', 'loss_percent', 'rtt_min', 'rtt_avg', 'rtt_max', 'rtt_mdev',
              'label', 'streams']
    return {**{name: EVIL for name in fields}, 'timestamp': '2026-01-01T00:00:00', **extra}


HUB = {'hop': EVIL, 'hostname': EVIL, 'ip': EVIL, 'asn': EVIL, 'loss': 1, 'avg': 1,
       'best': 1, 'wrst': 1, 'stdev': 1, 'spike': True}


@pytest.mark.parametrize('items', [
    [history_item(test_type='iperf3')],
    [history_item(test_type='iperf3', protocol='udp')],
    [history_item(test_type='mtr', hubs=[HUB])],
    [history_item(test_type='ping')],
    [history_item(quicktest=True, test_type='mtr', type='mtr', hubs=[HUB]),
     history_item(quicktest=True, test_type='iperf3'),
     history_item(quicktest=True, test_type='iperf3', protocol='udp', jitter_ms=1)],
], ids=['iperf3-tcp', 'iperf3-udp', 'mtr', 'ping', 'quicktest'])
def test_history(items):
    assert_escaped(render('history.html', responses={'/api/history': items}))


def test_diagnostic_mtr_table():
    data = {'src': EVIL, 'dst': EVIL, 'cycles': EVIL,
            'hubs': [{**HUB, 'snt': EVIL, 'last': 1, 'loss_class': 'warn',
                      'mpls': [{'Label': EVIL, 'TTL': EVIL}]}]}
    driver = (f'fire("mtr_result", {json.dumps(data)});'
              'document.getElementById("mtr-tbody").children'
              '.forEach(c => { document.getElementById("x").innerHTML = c.innerHTML; });')

    assert_escaped(render('diagnostic.html', driver))
