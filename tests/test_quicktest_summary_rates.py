"""The end of a QuickTest shows the throughput measured by each UDP and TCP step."""
import json

from pages import needs_node, run_page


def udp(direction, mbps, **values):
    way = 'upload_mbps' if direction == 'upload' else 'download_mbps'
    return {'type': 'iperf3', 'protocol': 'udp', 'server_name': 'Lab', 'direction': direction,
            way: mbps, 'jitter_ms': 0.4, 'lost_percent': 0.2, 'requested_mbps': 100,
            'streams': 1, **values}


def tcp(direction, mbps, streams=1, **values):
    way = 'upload_mbps' if direction == 'upload' else 'download_mbps'
    return {'type': 'iperf3', 'protocol': 'tcp', 'server_name': 'Lab', 'direction': direction,
            way: mbps, 'retransmits': 7, 'streams': streams, **values}


def done(number, result, server='Lab'):
    return {'step': number, 'total': 7, 'label': f'step {number}', 'attempt': 1, 'status': 'done',
            'server_name': server, 'protocol': result['protocol'], 'result': result}


def summary(*events, plan=None):
    start = {'test_name': 't', 'total_steps': 7, **({'plan': plan} if plan else {})}
    driver = (f'fire("quicktest_started", {json.dumps(start)});'
              f'{json.dumps(events)}.forEach(m => fire("quicktest_step", m));'
              'fire("quicktest_complete", {test_name: "t", total_steps: 7})')
    written = run_page('speedtest.html', driver)['written']
    return [block for block in written if 'qt-issues' in block][-1]


def rows(block):
    return block.split('qt-rates')[1].split('</tbody>')[0].split('<tbody>')[1].split('</tr>')[:-1]


@needs_node
def test_shows_one_row_per_test_with_both_directions():
    block = summary(done(2, udp('upload', 99.1)), done(3, udp('download', 98.7)),
                    done(4, tcp('upload', 94.2)), done(5, tcp('download', 93.3)),
                    done(6, tcp('upload', 95.4, 4)), done(7, tcp('download', 96.5, 4)))

    first, second, third = rows(block)
    assert 'UDP 100M' in first and first.index('99.1') < first.index('98.7')
    assert 'TCP x1' in second and second.index('94.2') < second.index('93.3')
    assert 'TCP x4' in third and third.index('95.4') < third.index('96.5')
    assert '0.2%' in first and '0.4 ms' in first and '7' in second


@needs_node
def test_a_failed_step_says_so_and_a_missing_one_stays_blank():
    plan = [{'server_index': 0, 'server_name': 'Lab', 'kind': kind, 'name': kind, 'duration': 1,
             'streams': 1, 'direction': way}
            for kind, way in (('udp', 'upload'), ('tcp', 'upload'))]
    failed = {'step': 2, 'total': 7, 'label': 'TCP', 'attempt': 3, 'status': 'error',
              'server_name': 'Lab', 'protocol': 'tcp', 'error': 'boom'}

    first, second = rows(summary(done(1, udp('upload', 99.1)), failed, plan=plan))

    assert '99.1' in first and '<td>-</td>' in first
    assert 'TCP x1' in second and 'Échec' in second


@needs_node
def test_an_unknown_figure_is_a_dash_and_never_zero():
    result = udp('download', None, lost_percent=None, jitter_ms=None)

    [row] = rows(summary(done(3, result)))

    assert '0 Mbps' not in row and 'null' not in row and '- Mbps' in row


@needs_node
def test_each_server_has_its_own_table_and_names_are_escaped():
    other = udp('upload', 50, server_name='<img src=x>')

    block = summary(done(2, udp('upload', 99.1)), done(9, other, server='<img src=x>'))

    assert block.count('qt-rates') == 2 and '<img' not in block
