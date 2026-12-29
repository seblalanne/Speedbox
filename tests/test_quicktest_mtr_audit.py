"""After the accessibility and QA audit: what the table and the errors say."""
import json
import subprocess

import pytest
from conftest import FakeProcess, read_fixture
from pages import needs_node, run_page
from test_quicktest_live import PLAN, step
from test_quicktest_mtr_load import results, run, steps
from test_quicktest_mtr_views import COMPARISON, popup, udp

import web.servers
from measure import mtr_tools

UNKNOWN = 'mtr: Failed to resolve host: nowhere.example: Name or service not known'


@pytest.fixture
def favorite_server(app):
    web.servers.save_servers([{'name': 'Lab', 'host': 'nowhere.example', 'port': 5300,
                       'favorite': True}])


def unresolved(monkeypatch, at_rest_only=False):
    """mtr exits 0 with nothing on stdout when it cannot resolve the host."""
    def popen(cmd, **kwargs):
        if cmd[0] == 'mtr' and not (at_rest_only and '-G' in cmd):
            return FakeProcess('', UNKNOWN + '\n', text=kwargs.get('text', False))
        if cmd[0] == 'mtr':
            return FakeProcess(read_fixture('mtr_json_loopback.json'), text=kwargs.get('text', False))
        name = 'udp_upload.json' if '-u' in cmd else 'tcp_upload.json'
        return FakeProcess(read_fixture(name), text=False)

    monkeypatch.setattr(subprocess, 'Popen', popen)


def test_the_cause_given_on_stderr_replaces_the_parse_error():
    assert mtr_tools.mtr_outcome('', UNKNOWN + '\n', 0, 5) == {'error': UNKNOWN}


@pytest.mark.usefixtures('favorite_server')
def test_an_unknown_host_is_said_at_rest_and_under_load(send, monkeypatch):
    unresolved(monkeypatch)

    events = run(send)

    failed = steps(events, 'error')[0]
    assert (failed['error'], failed['error_key'], failed['detail']) == (
        UNKNOWN, 'qtp.mtr_failed', UNKNOWN)
    assert results(events)[2]['loaded_mtr'] == {'error': UNKNOWN, 'error_key': 'qtp.mtr_failed'}


@pytest.mark.usefixtures('favorite_server')
def test_a_failed_mtr_at_rest_explains_the_empty_column(send, monkeypatch):
    unresolved(monkeypatch, at_rest_only=True)

    errors = results(run(send))[3]['path_comparison']['errors']

    assert errors == {'idle': {'error': UNKNOWN, 'error_key': 'qtp.mtr_failed'}}


def table(lang='fr'):
    return popup(udp(3, 'download', path_comparison=COMPARISON), lang=lang)


@needs_node
@pytest.mark.parametrize('lang, heads, bad', [
    ('fr', ('Charge montante', 'Charge descendante'), 'défavorable'),
    ('en', ('Upload load', 'Download load'), 'unfavourable')])
def test_the_table_has_full_headings_and_says_its_mark(lang, heads, bad):
    block = table(lang)

    assert all(head in block for head in heads)
    assert f'<span class="sr-only">{bad}</span>' in block
    assert '<h4 class="path-title">' in block and '<caption class="sr-only">' in block
    assert 'class="path-legend"' in block
    assert 'tabindex' not in block.split('class="path-cmp"')[1]


@needs_node
def test_the_table_is_reachable_by_keyboard_only_when_it_scrolls():
    probe = """[900, 100].map(function(width) {
        var attributes = {};
        pathUpdateScroll({scrollWidth: width, clientWidth: 100,
            setAttribute: function(n, v) { attributes[n] = v; },
            removeAttribute: function(n) { delete attributes[n]; },
            getAttribute: function() { return 'title'; }});
        return attributes;
    })"""

    wide, narrow = run_page('speedtest.html', probe=probe)['probe']

    assert wide == {'tabindex': '0', 'role': 'region', 'aria-label': 'title'} and narrow == {}


@needs_node
def test_the_live_texts_speak_the_direction_once():
    plan = [{**PLAN[1], 'name': 'UDP 100M ↓', 'direction': 'download'}]
    started = {'total_steps': 1, 'test_name': 't', 'pause_seconds': 10, 'plan': plan}
    events = [step(1), ('quicktest_interval',
                        {'step': 1, 'second': 1.0, 'mbps': 9, 'sender': False})]
    driver = (f'fire("quicktest_started", {json.dumps(started)});'
              f'{json.dumps(events)}.forEach(e => fire(e[0], e[1]));')
    probe = ('["qt-step-label", "qt-live-label"]'
             '.map(id => document.getElementById(id).innerHTML)')

    texts = run_page('speedtest.html', driver, probe=probe)['probe']

    spoken = '<span aria-hidden="true">↓</span><span class="sr-only">Descendant</span>'
    assert all(spoken in text and '(descendant)' not in text for text in texts)
