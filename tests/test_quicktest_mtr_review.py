"""Homonym servers, a destination that is not the same, translated errors, a late stop."""
import json

import pytest
from conftest import FakeProcess, read_fixture, saved_results
from pages import needs_node, run_page
from test_quicktest_mtr_load import HOST, Trace, install, results, run
from test_quicktest_mtr_views import COMPARISON, cell, history, popup, udp

import quicktest.mtr
import web.runtime
import web.servers
from quicktest import path_comparison, sequence

HOSTS = ('a.example', 'b.example')


@pytest.fixture
def favorite_server(app):
    web.servers.save_servers([{'name': 'Lab', 'host': HOST, 'port': 5300, 'favorite': True}])


def names(servers):
    steps = sequence.build_steps(servers, 100)
    return list(dict.fromkeys(step['server_name'] for step in steps))


def test_servers_sharing_a_name_are_told_apart():
    servers = [{'name': 'France', 'host': 'a.example', 'port': 5201},
               {'name': 'France', 'host': 'b.example', 'port': 5201},
               {'name': 'Lab', 'host': 'c.example'}]

    assert names(servers) == ['France (a.example)', 'France (b.example)', 'Lab']


def test_servers_sharing_a_name_and_a_host_are_told_apart_by_port():
    servers = [{'name': 'France', 'host': 'a.example', 'port': 5201},
               {'name': 'France', 'host': 'a.example', 'port': 5300}]

    assert names(servers) == ['France (a.example:5201)', 'France (a.example:5300)']


@needs_node
def test_the_report_keeps_homonym_servers_apart():
    plan = [{'server_index': index, 'server_name': 'France', 'kind': 'udp', 'name': 'UDP ↑',
             'duration': 60, 'streams': 1, 'direction': 'upload'} for index in (0, 1)]
    found = [udp(number, 'upload', server_name='France', server=host,
                 path_comparison=COMPARISON) for number, host in enumerate(HOSTS, 1)]
    events = [{'step': r['step'], 'total': 2, 'label': r['label'], 'attempt': 1,
               'status': 'done', 'server_name': 'France', 'protocol': 'udp', 'result': r}
              for r in found]
    started = {'total_steps': 2, 'test_name': 't', 'pause_seconds': 1, 'plan': plan}
    driver = (f'fire("quicktest_started", {json.dumps(started)});'
              f'{json.dumps(events)}.forEach(m => fire("quicktest_step", m));'
              'fire("quicktest_complete", {test_name: "t", total_steps: 2})')

    written = run_page('speedtest.html', driver)['written']
    block = [b for b in written if 'qt-issues' in b][-1]

    assert block.count('class="path-cmp"') == 2
    assert all(f'France ({host})' in block for host in HOSTS)


@needs_node
def test_the_history_keeps_homonym_servers_apart():
    items = [udp(number, 'upload', server_name='France', server=host,
                 path_comparison=COMPARISON) for number, host in enumerate(HOSTS, 1)]

    html = history(*items)

    assert html.count('class="path-cmp"') == 4  # two servers, two layouts
    assert all(f'France ({host})' in html for host in HOSTS)


def trace(*hubs):
    return {'hubs': [{'hop': n, 'hostname': h, 'ip': h, 'loss': loss, 'avg': 5}
                     for n, h, loss in hubs]}


@pytest.mark.parametrize('end', [(20, '???', 100), (2, '???', 100), (2, 'other', 0)])
def test_another_end_of_the_path_is_not_compared(end):
    idle = trace((1, 'gw', 0), (2, 'dst', 0))

    found = path_comparison.compare({'idle': idle, 'upload': trace((1, 'gw', 0), end)})
    upload = found['destination']['upload']

    assert upload['comparable'] is False and 'loss_delta' not in upload


def test_the_same_host_one_hop_further_is_compared():
    idle, loaded = trace((2, 'dst', 0)), trace((3, 'dst', 4))

    upload = path_comparison.compare({'idle': idle, 'upload': loaded})['destination']['upload']

    assert upload['loss_delta'] == 4


@needs_node
@pytest.mark.parametrize('lang, words', [('fr', 'non calculé'), ('en', 'not computed')])
def test_the_report_says_why_there_is_no_gap(lang, words):
    other = {**cell(100, None), 'hop': 20, 'host': '???', 'comparable': False}
    compared = {**COMPARISON, 'destination': {'idle': cell(0, 10), 'upload': other}}

    block = popup(udp(2, 'upload', path_comparison=compared), lang=lang)

    assert words in block and '20' in block


@pytest.mark.parametrize('output, key', [
    ({'stdout': '', 'stderr': 'no route', 'returncode': 1}, 'qtp.mtr_failed'),
    ({'stdout': '', 'returncode': 1}, 'qtp.mtr_silent'),
    ({'stdout': 'garbage'}, 'qtp.mtr_invalid'),
])
@pytest.mark.usefixtures('favorite_server')
def test_an_mtr_error_can_be_translated(send, monkeypatch, output, key):
    install(monkeypatch, loaded=lambda number: Trace(**output))

    found = results(run(send))

    assert found[2]['loaded_mtr']['error_key'] == key
    assert found[2]['path_comparison']['errors']['upload']['error_key'] == key


@pytest.mark.usefixtures('favorite_server')
def test_a_timeout_can_be_translated(app, send, monkeypatch):
    monkeypatch.setattr(quicktest.mtr, 'LOADED_MTR_WAIT_SECONDS', 0.05)
    install(monkeypatch, loaded=lambda number: Trace(ticks=10_000))

    assert results(run(send))[2]['loaded_mtr'] == {'error': 'timeout',
                                                   'error_key': 'qtp.mtr_timeout'}


@needs_node
@pytest.mark.parametrize('lang, words', [('fr', 'trop long'), ('en', 'took too long')])
def test_the_screen_translates_the_mtr_error(lang, words):
    failed = {'error': 'timeout', 'error_key': 'qtp.mtr_timeout'}
    compared = {**COMPARISON, 'errors': {'upload': failed}}

    block = popup(udp(2, 'upload', loaded_mtr=failed, path_comparison=compared), lang=lang)

    assert block.count(words) == 2 and 'timeout' not in block


@pytest.mark.usefixtures('favorite_server')
def test_a_stop_while_the_mtr_is_awaited_after_iperf_ends_it(app, monkeypatch):
    client = app.socketio.test_client(app.app)
    measured = []

    class Stopping(Trace):
        def communicate(self, timeout=None):
            if self.ticks == 9_997:
                assert measured, 'iperf3 is over: only the MTR is still awaited'
                client.emit('stop_quicktest')
            return super().communicate(timeout)

    class Measured(FakeProcess):
        def communicate(self, timeout=None):
            measured.append(True)
            return super().communicate()

    _, traces = install(
        monkeypatch, iperf=lambda cmd: Measured(read_fixture('udp_upload.json'), text=False),
        loaded=lambda number: Stopping(ticks=10_000))

    client.emit('start_quicktest', {})

    assert [t.signals for t in traces] == [['terminate']] and traces[0].ticks > 9_900
    assert not web.runtime.jobs.has_active()
    assert [r['type'] for r in saved_results(app).values()] == ['mtr']
