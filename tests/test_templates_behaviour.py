"""Page behaviour: request bodies sent to the API, error events, saved-password hint."""
import json

import pytest
from pages import needs_node, run_page

pytestmark = needs_node

JSON_URLS = {'/api/network/apply', '/api/network/vlan', '/api/network/vlan/delete',
             '/api/ftp/config', '/api/ftp/test', '/api/ftp/send', '/api/servers'}


def posts(template, driver, responses=None):
    requests = run_page(template, driver, responses, probe='requests')['probe']
    return [r for r in requests if r['method'] == 'POST' and r['url'] in JSON_URLS]


@pytest.mark.parametrize('template, driver, urls', [
    ('network.html', 'document.getElementById("ip-mode").value = "dhcp"; applyIP()',
     ['/api/network/apply']),
    ('network.html', 'addVlan(); delVlan()', ['/api/network/vlan', '/api/network/vlan/delete']),
    ('network.html', 'ftpSave(); ftpTest(); ftpSend()',
     ['/api/ftp/config', '/api/ftp/test', '/api/ftp/send']),
    ('speedtest.html', ('document.getElementById("save-name").value = "a";'
                        'document.getElementById("save-host").value = "b"; saveServer()'),
     ['/api/servers']),
])
def test_pages_send_a_json_object(template, driver, urls):
    sent = posts(template, driver)

    assert [r['url'] for r in sent] == urls
    for request in sent:
        assert request['headers'] == {'Content-Type': 'application/json'}
        assert isinstance(json.loads(request['body']), dict)


def test_apply_sends_an_explicit_mode():
    driver = 'document.getElementById("ip-mode").value = "static"; applyIP()'

    assert json.loads(posts('network.html', driver)[0]['body'])['mode'] == 'static'


def test_quicktest_error_shows_the_message_and_returns_to_the_setup():
    driver = ('openQuickTest();'
              'document.getElementById("qt-config").style.display = "none";'
              'document.getElementById("qt-progress").style.display = "block";'
              'fire("quicktest_error", {message_key: "srv.invalid_target"})')
    probe = ('[document.getElementById("qt-config").style.display,'
             ' document.getElementById("qt-progress").style.display,'
             ' document.getElementById("toast-container").children.map(c => c.textContent)]')

    result = run_page('speedtest.html', driver, probe=probe)['probe']

    assert result == ['block', 'none', ['Cible invalide']]


@pytest.mark.parametrize('saved, hint', [
    (True, 'Mot de passe enregistré (vide = inchangé)'), (False, '********'),
])
@pytest.mark.parametrize('action', ['ftpSave()', 'ftpTest()'])
def test_saving_refreshes_the_saved_password_hint(action, saved, hint):
    responses = {'/api/ftp/config': {'success': True, 'has_password': saved},
                 '/api/ftp/test': {'success': True}}
    driver = f'document.getElementById("ftpPass").placeholder = "stale"; {action}'

    result = run_page('network.html', driver, responses,
                      probe='document.getElementById("ftpPass").placeholder')['probe']

    assert result == hint


@needs_node
def test_a_hidden_page_stops_asking_and_catches_up_once_shown():
    driver = '''
        var asked = 0, tick, shown;
        setInterval = function(fn) { tick = fn; };
        document.addEventListener = function(name, fn) { shown = fn; };
        refreshWhileVisible(function() { asked += 1; }, 5000);
        document.hidden = true; tick(); shown();
        var whileHidden = asked;
        document.hidden = false; shown(); tick();'''

    assert run_page('index.html', driver, probe='[whileHidden, asked]')['probe'] == [1, 3]


@needs_node
def test_the_intervals_are_written_to_the_log_all_at_once():
    """Hundreds of them arrive together: writing one by one would freeze the page."""
    driver = '''
        var box = document.getElementById('log'), text = '', writes = 0;
        Object.defineProperty(box, 'value', {get() { return text; },
                                             set(v) { text = v; writes += 1; }});
        for (var i = 1; i <= 300; i++) fire('iperf3_interval', {seconds: i, mbps: 5, sender: true});
        var duringReplay = writes;
        fire('iperf3_stopped', {message_key: 'srv.stopped_by_user'});'''
    probe = '''[duringReplay, writes, (text.match(/Mbps/g) || []).length,
                text.indexOf('[300s]') < text.lastIndexOf('\\n', text.length - 2)]'''

    assert run_page('speedtest.html', driver, probe=probe)['probe'] == [0, 1, 300, True]
