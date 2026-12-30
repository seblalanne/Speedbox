"""One rendering of the QuickTest detail, laid out for a wide screen and for a phone."""
import json

from pages import needs_node, run_page

RESULT = {'type': 'iperf3', 'protocol': 'udp', 'direction': 'upload', 'label': 'UDP 100M',
          'upload_mbps': 94.2, 'jitter_ms': 0.1, 'lost_percent': 0, 'lost_packets': 3,
          'total_packets': 9000, 'sent_bytes': 7503872, 'quicktest_id': 'q', 'test_name': 'Essai',
          'server_name': 'Lab', 'server': 'lab', 'step': 2, 'timestamp': '2026-12-30T10:00:00Z',
          '_idx': 0}
HOPS = [{'hop': n, 'hostname': f'node{n}', 'loss': 30, 'loss_class': 'x', 'avg': 2.0,
         'spike': False} for n in range(1, 6)]
TRACE = {**RESULT, 'type': 'mtr', 'step': 1, '_idx': 1, 'hubs': HOPS, 'dst': 'far.example'}


def rendered():
    probe = ('[document.getElementById("quicktest-body").children'
             '.map(row => row.children.map(cell => cell.innerHTML).join("")).join(""),'
             ' document.getElementById("quicktest-cards").innerHTML]')
    return run_page('history.html', f'renderQuicktest({json.dumps([TRACE, RESULT])})',
                    probe=probe)['probe']


@needs_node
def test_both_screens_show_the_same_measures():
    for html in rendered():
        for shown in ('UDP 100M', '94.2 Mbps', '0.1 ms', 'node1', 'node3'):
            assert shown in html


@needs_node
def test_the_phone_leaves_out_what_does_not_fit():
    wide, phone = rendered()

    for detail in ('far.example', '3/9000', '7.2', 'node4'):
        assert detail in wide
        assert detail not in phone
    assert 'node5' not in wide
