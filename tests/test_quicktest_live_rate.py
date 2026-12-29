"""The rate shown while iperf3 runs: measured values only, always marked provisional."""
import json

import pytest
from pages import needs_node, run_page
from test_quicktest_live import STARTED, result, step, tick
from test_templates_accessibility import elements


def value(number, second, mbps, sender=True):
    return ('quicktest_interval', {'step': number, 'second': second, 'mbps': mbps,
                                   'sender': sender})


IDS = ['qt-live-label', 'qt-live-value', 'qt-live-note', 'qt-live-rows']


def shown(*events, lang='fr', driver=''):
    script = (f'fire("quicktest_started", {json.dumps(STARTED)});'
              f'{json.dumps(events)}.forEach(e => fire(e[0], e[1]));{driver}')
    probe = (f'[{json.dumps(IDS)}.map(id => document.getElementById(id).textContent),'
             ' document.getElementById("qt-live").style.display,'
             ' charts.filter(c => !c.destroyed).map(c => c.data.datasets[0].data),'
             ' document.getElementById("qt-live-canvas").getAttribute("aria-label"),'
             ' document.getElementById("qt-live-rows").innerHTML,'
             ' charts.filter(c => !c.destroyed).map(c => c.options.animation)]')
    texts, display, series, summary, rows, animation = run_page(
        'speedtest.html', script, probe=probe, storage={'speedbox_lang': lang})['probe']
    return {**dict(zip(IDS, texts)), 'display': display, 'series': series,
            'summary': summary, 'rows': rows, 'animation': animation}


@needs_node
def test_nothing_is_shown_without_a_measure():
    view = shown(step(2), tick(2, elapsed=30, remaining=30))

    assert view['display'] == 'none' and view['series'] == []


@needs_node
def test_the_last_measure_and_the_curve_are_the_received_values_only():
    view = shown(step(2), value(2, 1.0, 98.1), value(2, 2.0, 99.4), value(2, 4.0, 97.0))

    assert view['display'] == '' and view['qt-live-value'] == '97 Mbps'
    assert view['series'] == [[{'x': 1.0, 'y': 98.1}, {'x': 2.0, 'y': 99.4},
                               {'x': 4.0, 'y': 97.0}]]
    assert view['animation'] == [False]


@needs_node
@pytest.mark.parametrize('number, words', [
    (2, ['pas ce qui arrive au serveur', 'pertes']),
    (3, ['pas le débit reçu']),
])
def test_an_upload_is_never_presented_as_received(number, words):
    view = shown(step(number), value(number, 1.0, 99))

    assert view['qt-live-label'] == ('Débit émis par la SpeedBox <span aria-hidden="true">↑</span><span class="sr-only">Montant</span>')
    assert all(word in view['qt-live-note'] for word in words)


@needs_node
def test_a_download_is_presented_as_received():
    view = shown(step(3), value(3, 1.0, 99, sender=False))

    assert view['qt-live-label'] == ('Débit reçu par la SpeedBox <span aria-hidden="true">↓</span><span class="sr-only">Descendant</span>')


@needs_node
def test_the_curve_has_a_text_alternative():
    view = shown(step(2), value(2, 1.0, 98.1), value(2, 2.0, 99.4), value(2, 3.0, 97.0))

    for part in ('Mesures : 3', '97', '99.4', 'provisoire'):
        assert part in view['summary']
    assert view['rows'].count('<tr>') == 3 and '99.4' in view['rows']


@needs_node
@pytest.mark.parametrize('end', [
    result(2), step(2, 'error', error='boom', will_retry=True), step(3),
    ('quicktest_port_retry', {'step': 2, 'failed_port': 5201, 'port': 5202}),
])
def test_the_curve_of_an_abandoned_or_finished_run_is_removed(end):
    view = shown(step(2), value(2, 1.0, 50), end)

    assert view['display'] == 'none' and view['series'] == [] and view['rows'] == ''


@needs_node
def test_a_repeated_or_late_second_is_not_drawn_twice_and_another_step_is_ignored():
    view = shown(step(2), value(2, 1.0, 10), value(2, 1.0, 10), value(1, 2.0, 20))

    assert view['series'] == [[{'x': 1.0, 'y': 10}]]


@needs_node
def test_a_stopped_or_new_quicktest_starts_without_a_curve():
    view = shown(step(2), value(2, 1.0, 10), driver='qtResetView()')

    assert view['display'] == 'none' and view['series'] == []


@needs_node
def test_the_live_texts_follow_the_language():
    view = shown(step(2), value(2, 1.0, 99), driver='toggleLang()')

    assert view['qt-live-label'] == ('Rate sent by the SpeedBox <span aria-hidden="true">↑</span><span class="sr-only">Upload</span>')
    assert 'Provisional' in view['summary'] and 'not what reaches' in view['qt-live-note']


def test_the_values_are_not_announced_each_second():
    nodes = {n['attrs'].get('id'): n['attrs'] for n in elements('speedtest.html')}

    for element_id in ('qt-live', 'qt-live-label', 'qt-live-value', 'qt-live-note',
                       'qt-live-rows'):
        assert nodes[element_id].get('role') != 'status'
        assert 'aria-live' not in nodes[element_id]
    assert nodes['qt-live-canvas']['role'] == 'img'
