"""Direction of every rate, and the path compared at rest and under load, on screen."""
import json
import re

from pages import needs_node, run_page
from test_quicktest_live import PLAN, step

SPOKEN = re.compile(r'<span class="sr-only">([^<]*)</span>')


def cell(loss, avg, **extra):
    return {'hop': 2, 'host': 'dst.example', 'ip': '10.0.0.2', 'loss': loss,
            'loss_class': 'good' if not loss else 'degraded', 'avg': avg, **extra}


DOWN = cell(8, 45, loss_delta=8, avg_delta=35, worse_loss=True, worse_delay=True)
UP = cell(0, 11, loss_delta=0, avg_delta=1, worse_loss=False, worse_delay=False)
COMPARISON = {'destination': {'idle': cell(0, 10), 'upload': UP, 'download': DOWN},
              'hops': [{'hop': 1, 'idle': cell(0, 1), 'upload': cell(0, 2),
                        'download': cell(0, 3, host='other<b>')}], 'errors': {}}


def udp(number, direction, **values):
    arrow = '↓' if direction == 'download' else '↑'
    return {'quicktest': True, 'quicktest_id': 'q', 'type': 'iperf3', 'test_type': 'iperf3',
            'protocol': 'udp', 'server_name': 'Lab', 'direction': direction, 'step': number,
            'total_steps': 3, 'label': f'UDP 100M {arrow} - Lab', 'sent_mbps': 100,
            'received_mbps': 99, 'jitter_ms': 0.1, 'lost_percent': 0,
            'timestamp': f'2026-01-01T00:0{number}:00+00:00', **values}


def popup(*found, lang='fr'):
    events = [{'step': r['step'], 'total': 3, 'label': r['label'], 'attempt': 1,
               'status': 'done', 'server_name': 'Lab', 'protocol': 'udp', 'result': r}
              for r in found]
    driver = (f'{json.dumps(events)}.forEach(m => fire("quicktest_step", m));'
              'fire("quicktest_complete", {test_name: "t", total_steps: 3})')
    written = run_page('speedtest.html', driver, storage={'speedbox_lang': lang})['written']
    return [block for block in written if 'qt-issues' in block][-1]


def history(*items):
    return ''.join(run_page('history.html', responses={'/api/history': list(items)})['written'])


@needs_node
def test_the_report_compares_the_destination_and_highlights_the_gap():
    block = popup(udp(2, 'upload'), udp(3, 'download', path_comparison=COMPARISON))

    # One comparison, apart from the throughput table of the same server
    assert block.count('<table') - block.count('qt-rates') == 1 and '<th scope="col"' in block
    assert 'Au repos' in block and 'Charge montante' in block
    assert '+8.0 pt' in block and '+35.0 ms' in block and 'path-worse' in block
    assert '45.0 ms' in block and 'other&lt;b&gt;' in block


@needs_node
def test_the_report_is_translated():
    block = popup(udp(3, 'download', path_comparison=COMPARISON), lang='en')

    assert 'At rest' in block and 'Upload load' in block and 'Download load' in block


@needs_node
def test_a_failed_loaded_mtr_is_said():
    failed = {**COMPARISON, 'destination': {'idle': cell(0, 10)}, 'hops': [],
              'errors': {'upload': {'error': 'boom'}}}

    block = popup(udp(2, 'upload', loaded_mtr={'error': 'boom'}, path_comparison=failed))

    assert 'non mesuré' in block and 'boom' in block


@needs_node
def test_the_history_shows_the_comparison_in_both_layouts():
    html = history(udp(3, 'download', path_comparison=COMPARISON))

    assert html.count('class="path-cmp"') == 2 and '+35.0 ms' in html


@needs_node
def test_an_older_result_has_no_comparison_and_still_shows_its_direction():
    old = udp(2, 'upload')
    old.update(label='UDP 100M - Lab')

    html = history(old)

    assert 'path-cmp' not in html
    assert 'UDP 100M - Lab <span aria-hidden="true">↑</span>' in html


@needs_node
def test_every_arrow_of_the_history_has_its_word():
    html = history(udp(2, 'upload'), udp(3, 'download'))

    arrows = html.count('↑') + html.count('↓')
    hidden = re.findall(r'<span aria-hidden="true">[↑↓]</span>', html)
    beside_a_word = re.findall(r'(?:Montant|Descendant) <span aria-hidden="true">[↑↓]</span>', html)
    with_hidden_word = re.findall(r'[↑↓]</span><span class="sr-only">(?:Montant|Descendant)<', html)
    assert arrows == len(hidden) == len(beside_a_word) + len(with_hidden_word) > 0


@needs_node
def test_the_live_view_names_the_direction_of_the_step_and_of_its_rate():
    plan = [{**PLAN[1], 'name': 'UDP 100M ↓', 'direction': 'download'}]
    started = {'total_steps': 1, 'test_name': 't', 'pause_seconds': 10, 'plan': plan}
    events = [step(1), ('quicktest_interval',
                        {'step': 1, 'second': 1.0, 'mbps': 9, 'sender': False})]
    driver = (f'fire("quicktest_started", {json.dumps(started)});'
              f'{json.dumps(events)}.forEach(e => fire(e[0], e[1]));')
    probe = ('[document.getElementById("qt-step-label").textContent,'
             ' document.getElementById("qt-live-label").textContent,'
             ' document.getElementById("qt-results-list").innerHTML]')

    sentence, live, steps = run_page('speedtest.html', driver, probe=probe,
                                     storage={'speedbox_lang': 'fr'})['probe']

    named = '<span aria-hidden="true">↓</span><span class="sr-only">Descendant</span>'
    assert 'UDP 100M ' + named in sentence and live.endswith(named)
    assert 'Descendant' in SPOKEN.findall(steps)
