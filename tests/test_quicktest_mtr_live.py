"""The MTR followed probe by probe while it runs, at rest and under load."""
import json

import pytest
from conftest import FakeProcess
from pages import needs_node, run_page
from test_quicktest_live import PLAN, step
from test_quicktest_mtr_load import install, results, run
from test_quicktest_mtr_views import COMPARISON, history, udp

import web.servers
from measure import hop_lookup, mtr_live
from quicktest.broadcast import QuickTestBroadcast

# As printed by mtr 0.95 --raw: the destination answers at once, the second probe
# overshoots it in the first cycle only.
REACHED = """x 0 33000
h 0 127.0.0.1
h 0 127.0.0.1
p 0 53 33000
x 1 33001
h 1 127.0.0.1
d 1 localhost
p 1 64 33001
x 0 33002
d 0 localhost
p 0 44 33002
x 0 33003
"""
# Only the gateway answers: mtr goes on probing further, and shows one silent hop.
UNREACHED = """x 0 1
h 0 192.168.0.1
p 0 361 1
x 1 2
x 2 3
x 3 4
x 0 5
p 0 500 5
x 1 6
x 2 7
x 3 8
"""


def read(text):
    state = mtr_live.empty()
    for line in text.splitlines():
        state = mtr_live.feed(state, line)
    return state


def test_a_reached_destination_ends_the_path():
    hubs = mtr_live.hubs(read(REACHED), 20, settled=True)

    assert hubs == [{'count': 1, 'host': 'localhost (127.0.0.1)', 'ASN': 'AS???', 'Loss%': 33.333,
                     'Snt': 3, 'Last': 0.044, 'Avg': 0.049, 'Best': 0.044, 'Wrst': 0.053,
                     'StDev': 0.006}]


def test_a_probe_still_in_flight_is_not_counted_lost_while_running():
    hub = mtr_live.hubs(read(REACHED), 20, settled=False)[0]

    assert (hub['Snt'], hub['Loss%']) == (2, 0)


def test_an_unreached_destination_leaves_one_silent_hop():
    hubs = mtr_live.hubs(read(UNREACHED), 20, settled=True)

    assert [(h['count'], h['host'], h['Loss%']) for h in hubs] == [
        (1, '192.168.0.1', 0), (2, '???', 100)]


def test_the_series_of_the_destination_keeps_its_lost_probes():
    assert mtr_live.samples(read(REACHED), 20, settled=True) == [0.053, 0.044, None]


def test_damaged_lines_are_ignored():
    state = read('x\np a b c\nh 0\nzz 1 2\nm 0 1\n')

    assert mtr_live.hubs(state, 20, settled=True) == []


@pytest.fixture
def favorite_server(app):
    web.servers.save_servers([{'name': 'Lab', 'host': '192.0.2.10', 'port': 5300, 'favorite': True}])


def live(events):
    return [d for n, d in events if n == 'quicktest_mtr']


@pytest.mark.usefixtures('favorite_server')
def test_each_traced_step_is_followed_to_its_end(send, monkeypatch):
    commands, _ = install(monkeypatch)

    events = run(send)

    assert sum('--raw' in c for c in commands) == 3
    assert {m['step'] for m in live(events)} == {1, 2, 3}
    last = [m for m in live(events) if m['step'] == 3][-1]
    assert (last['state'], last['cycles'], last['rest_avg']) == ('done', 59, 10)
    assert last['hops'][-1]['avg'] == 45 and 45 in last['samples']
    # About one message per round of probes, not one per probe.
    assert len([m for m in live(events) if m['step'] == 3]) <= 60


@pytest.mark.usefixtures('favorite_server')
def test_each_recorded_hop_has_the_as_number_of_its_own_address(app, send, monkeypatch):
    monkeypatch.setattr(hop_lookup, 'as_of', lambda ip: f'AS-{ip}')
    install(monkeypatch)

    found = results(run(send))

    for hubs in (found[1]['hubs'], found[2]['loaded_mtr']['hubs']):
        assert len(hubs) == 2 and len({hub['ip'] for hub in hubs}) == 2
        assert [hub['asn'] for hub in hubs] == [f'AS-{hub["ip"]}' for hub in hubs]
        assert [hub['mpls'] for hub in hubs] == [None, None]  # as with the JSON report


def test_a_reopened_page_replays_only_the_latest_state_of_the_trace():
    broadcast = QuickTestBroadcast(lambda name, payload: None)
    broadcast.begin()
    for cycle in (1, 2, 3):
        broadcast.emit('quicktest_mtr', {'cycle': cycle})

    assert broadcast.state()['events'] == [['quicktest_mtr', {'cycle': 3}]]


def mtr_event(number, state='running', **extra):
    hop = {'hop': 1, 'hostname': 'gw<b>', 'ip': '10.0.0.1', 'loss': 8, 'loss_class': 'degraded',
           'last': 12.0, 'avg': 11.0, 'best': 9.0, 'wrst': 30.0}
    return ('quicktest_mtr', {'step': number, 'state': state, 'cycle': 3, 'cycles': 59,
                              'hops': [hop], 'samples': [9.0, None, 12.0], 'rest_avg': 4.5,
                              **extra})


def screen(*events, lang='fr'):
    started = {'total_steps': 8, 'test_name': 't', 'pause_seconds': 10, 'plan': PLAN}
    driver = (f'fire("quicktest_started", {json.dumps(started)});'
              f'{json.dumps(events)}.forEach(e => fire(e[0], e[1]));')
    probe = ('({shown: document.getElementById("qt-mtr").style.display,'
             ' title: document.getElementById("qt-mtr-title").innerHTML,'
             ' status: document.getElementById("qt-mtr-status").textContent,'
             ' rows: document.getElementById("qt-mtr-rows").innerHTML,'
             ' summary: document.getElementById("qt-mtr-summary").textContent,'
             ' canvas: document.getElementById("qt-mtr-canvas").getAttribute("aria-label"),'
             ' sets: charts.length ? charts[charts.length - 1].data.datasets : [],'
             ' sentence: document.getElementById("qt-step-label").textContent,'
             ' list: document.getElementById("qt-results-list").innerHTML})')
    return run_page('speedtest.html', driver, probe=probe,
                    storage={'speedbox_lang': lang})['probe']


@needs_node
def test_the_udp_step_says_that_an_mtr_runs_with_it_before_and_during():
    before = screen()
    during = screen(step(2))

    assert before['list'].count('+ MTR en charge') == 2  # one UDP step per server
    assert 'UDP 100M + MTR en charge sur A' in during['sentence']
    assert during['shown'] == '' and 'MTR en charge' in during['title']
    assert 'Démarrage' in during['status']
    assert screen(step(3))['shown'] == 'none'  # TCP has none


@needs_node
def test_the_table_and_the_curve_follow_the_probes():
    view = screen(step(2), mtr_event(2))

    assert all(text in view['rows'] for text in ('gw&lt;b&gt;', '8.0%', '12.0', '11.0', '30.0'))
    latency, lost, rest = view['sets']
    assert [p['y'] for p in latency['data']] == [9, None, 12]
    assert lost['data'] == [{'x': 2, 'y': 0}]
    assert [p['y'] for p in rest['data']] == [4.5, 4.5]
    assert '1 perdue' in view['summary'] and '4.5 ms' in view['summary']


@needs_node
@pytest.mark.parametrize('events, words', [
    ([mtr_event(2, 'failed', error='timeout', error_key='qtp.mtr_timeout', hops=[],
                samples=[])], 'trop long'),
    ([mtr_event(2), step(2, 'error', error='boom', will_retry=True)], 'Arrêté'),
    ([mtr_event(2), step(2, 'error', error='boom', will_retry=True),
      step(2, attempt=2)], 'Relancé'),
])
def test_the_panel_says_when_the_mtr_failed_stopped_or_started_again(events, words):
    assert words in screen(step(2), *events)['status']


@needs_node
def test_the_trace_at_rest_is_followed_too():
    view = screen(step(1), mtr_event(1, rest_avg=None))

    assert 'MTR au repos' in view['title'] and len(view['sets']) == 2


@needs_node
def test_the_panel_is_translated_and_nothing_announces_each_probe():
    view = screen(step(2), mtr_event(2), lang='en')

    assert 'MTR under load' in view['title'] and 'lost' in view['summary']
    from test_templates_accessibility import elements
    nodes = {n['attrs'].get('id'): n['attrs'] for n in elements('speedtest.html')}
    for name in ('qt-mtr', 'qt-mtr-status', 'qt-mtr-rows', 'qt-mtr-summary'):
        assert nodes[name].get('role') != 'status' and 'aria-live' not in nodes[name]


def loaded(direction='upload', **extra):
    hubs = [{'hop': 1, 'ip': '10.0.0.2', 'loss': 8, 'avg': 45}]
    return udp(2, direction, loaded_mtr={'dst': 'dst.example', 'cycles': 59, 'hubs': hubs},
               path_comparison=COMPARISON, **extra)


def card(result):
    message = {'status': 'done', 'result': result, 'step': 2, 'total': 7}
    written = run_page('speedtest.html', f'fire("quicktest_step", {json.dumps(message)})',
                       storage={'speedbox_lang': 'fr'})['written']
    return [block for block in written if 'qt-result' in block][-1]


@needs_node
def test_each_udp_result_shows_its_loaded_mtr_and_the_gap():
    block = card(loaded('download'))

    assert 'MTR en charge — 1 hops, 59 cycles' in block and 'dst.example' in block
    assert '45.0 ms' in block and '+35.0 ms' in block and '+8.0 pt' in block


@needs_node
def test_a_udp_result_says_why_its_mtr_is_missing():
    block = card(udp(2, 'upload', loaded_mtr={'error': 'boom'}))

    assert block.count('boom') == 1 and 'MTR en charge montante non mesuré' in block


@needs_node
def test_a_one_way_result_shows_only_its_direction():
    block = card(udp(2, 'upload', upload_mbps=99))

    assert 'Montant' in block and 'Descendant <span' not in block


@needs_node
def test_the_history_shows_the_loaded_mtr_of_each_udp_result():
    html = history(loaded())

    assert html.count('MTR en charge —') == 2  # table and card layouts
    assert 'Descendant <span' not in html


def test_the_fake_raw_output_reads_back():
    report = {'report': {'hubs': [{'count': 1, 'host': 'a (10.0.0.1)', 'Avg': 2, 'Snt': 4,
                                   'Loss%': 25}]}}
    fake = FakeProcess(json.dumps(report), text=False)

    hub = mtr_live.hubs(read(fake.stdout.read().decode()), 20, settled=True)[0]

    assert (hub['host'], hub['Snt'], hub['Loss%'], hub['Avg']) == ('a (10.0.0.1)', 4, 25, 2)
