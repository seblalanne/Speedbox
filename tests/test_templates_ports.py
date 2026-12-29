"""Lot 3: the pages accept a port range and show the port used."""
import json

from pages import needs_node, run_page

pytestmark = needs_node

RANGED = {'name': 'n', 'host': 'h.test', 'port': 5200, 'port_end': 5209}
SENT = 'requests.filter(r => r.method === "POST").map(r => JSON.parse(r.body).port)'


def test_shows_a_saved_range():
    written = run_page('speedtest.html', responses={'/api/servers': [RANGED]})['written']
    driver = 'document.getElementById("server-list").children[0].children[1].onclick()'
    field = run_page('speedtest.html', driver, {'/api/servers': [RANGED]},
                     'document.getElementById("port").value')['probe']

    assert any('h.test:5200-5209' in html for html in written)
    assert field == '5200-5209'


def test_sends_a_typed_range_when_saving_a_server():
    driver = ('["save-name", "save-host"].forEach(i => document.getElementById(i).value = "x");'
              'document.getElementById("save-port").value = " 5200-5209 "; saveServer()')

    assert run_page('speedtest.html', driver, probe=SENT)['probe'] == ['5200-5209']


def test_keeps_the_range_of_a_public_server():
    public = {'servers': [{'hostname': 'p.test', 'port': 9200, 'port_end': 9240,
                           'region': 'Europe', 'location': 'x', 'speed': 'y'}]}

    probe = run_page('speedtest.html', 'addPublicToSaved(0)',
                     {'/api/public-servers': public}, SENT)['probe']

    assert probe == ['9200-9240']


def test_says_in_the_log_that_no_port_is_available():
    error = {'message_key': 'srv.ports_unavailable', 'ports': '5200-5209'}
    log = run_page('speedtest.html', f'fire("iperf3_error", {json.dumps(error)})',
                   probe='document.getElementById("log").value')['probe']

    assert '5200-5209' in log and 'srv.' not in log


def test_logs_the_change_of_port():
    retry = {'message_key': 'srv.port_retry', 'failed_port': 5200, 'port': 5201}
    log = run_page('speedtest.html', f'fire("iperf3_port_retry", {json.dumps(retry)})',
                   probe='document.getElementById("log").value')['probe']

    assert '5200' in log and '5201' in log


def test_history_shows_the_port_used():
    item = {'server': 'h.test', 'port': 5203, 'protocol': 'tcp', 'direction': 'upload'}

    written = run_page('history.html', responses={'/api/history': [item]})['written']

    assert any('h.test:5203' in html for html in written)
