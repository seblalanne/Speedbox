"""The end of a QuickTest lists what failed or looks wrong, and assets are not served stale."""
import json

from pages import needs_node, run_page


def step(number, status, label, protocol=None, server='Lab', **extra):
    return {'step': number, 'total': 4, 'label': label, 'attempt': 1, 'status': status,
            'server_name': server, 'protocol': protocol, **extra}


def udp(**values):
    return {'type': 'iperf3', 'protocol': 'udp', 'server_name': 'Lab', 'sent_mbps': 100,
            'received_mbps': 100, 'jitter_ms': 0.1, 'lost_percent': 0, **values}


def mtr(last_loss=0, hubs=()):
    return {'type': 'mtr', 'server_name': 'Lab', 'dst': 'd', 'hops': 1, 'cycles': 60,
            'last_hop_loss': last_loss, 'last_hop_avg': 1, 'hubs': list(hubs)}


def summary(*events):
    driver = (f'{json.dumps(events)}.forEach(m => fire("quicktest_step", m));'
              'fire("quicktest_complete", {test_name: "t", total_steps: 4})')
    written = run_page('speedtest.html', driver)['written']
    return [block for block in written if 'qt-issues' in block][-1]


@needs_node
def test_lists_a_step_that_produced_nothing_once():
    failed = step(2, 'error', 'UDP 100M', 'udp', error='boom')

    block = summary(failed, {**failed, 'attempt': 2},
                    step(3, 'done', 'TCP x1', 'tcp', result={**udp(), 'protocol': 'tcp'}))

    assert block.count('UDP 100M') == 1 and 'boom' in block
    assert 'UDP' in block.split('boom')[1]  # the server answers in TCP: UDP may not be served


@needs_node
def test_forgets_a_failure_that_a_retry_solved():
    block = summary(step(2, 'error', 'UDP 100M', 'udp', error='boom'),
                    step(2, 'done', 'UDP 100M', 'udp', result=udp()))

    assert 'boom' not in block and '<li' not in block


@needs_node
def test_lists_udp_loss_jitter_and_an_inconclusive_run():
    result = udp(lost_percent=3.5, jitter_ms=12, inconclusive=True, requested_mbps=100)

    block = summary(step(2, 'done', 'UDP 100M', 'udp', result=result))

    assert '3.5' in block and '12' in block and block.count('<li') == 3


@needs_node
def test_lists_the_hop_where_loss_or_delay_stays():
    hubs = [{'hop': 4, 'ip': '10.0.0.4', 'loss': 8, 'loss_class': 'degraded', 'avg': 5},
            {'hop': 6, 'ip': '10.0.0.6', 'loss': 0, 'spike': True, 'avg': 80}]

    block = summary(step(1, 'done', 'MTR - Lab', result=mtr(8, hubs)))

    assert '10.0.0.4' in block and '10.0.0.6' in block


@needs_node
def test_a_silent_destination_is_not_called_a_failure():
    hubs = [{'hop': 7, 'ip': '???', 'loss': 100, 'loss_class': 'critical', 'avg': 0}]

    block = summary(step(1, 'done', 'MTR - Lab', result=mtr(100, hubs)))

    assert block.count('<li') == 1 and '???' not in block


def test_static_scripts_carry_a_version(app):
    page = app.app.test_client().get('/speedtest').get_data(as_text=True)

    assert '/static/js/i18n.js?v=' in page and '/static/css/style.css?v=' in page
