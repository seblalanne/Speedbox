"""Real UDP captures with losses: what is shown is what was RECEIVED in each direction."""
import json

import pytest
from conftest import read_fixture

from measure.iperf_tools import summarize_manual_end, summarize_quicktest_end

# Values read in the captures. `packets` are those of end.sum, against which iperf3
# computes its percentage (sum_received may count a few datagrams less).
UPLOAD = {'mbps': 2052.63, 'lost': 55143, 'packets': 482786, 'percent': 11.422, 'jitter': 0.003}
REVERSE = {'mbps': 2032.87, 'lost': 26879, 'packets': 450491, 'percent': 5.967, 'jitter': 0.001}
BIDIR_UP = {'mbps': 1807.05, 'lost': 13490, 'packets': 390035, 'percent': 3.459, 'jitter': 0.001}
BIDIR_DOWN = {'mbps': 1807.03, 'lost': 1704, 'packets': 378180, 'percent': 0.451, 'jitter': 0.0}


def end_of(name):
    return json.loads(read_fixture(name))['end']


def measured(result, direction, prefix=''):
    return {'mbps': result[f'{direction}_mbps'], 'lost': result[f'{prefix}lost_packets'],
            'packets': result[f'{prefix}total_packets'],
            'percent': result[f'{prefix}lost_percent'], 'jitter': result[f'{prefix}jitter_ms']}


@pytest.mark.parametrize('summarize', [summarize_manual_end, summarize_quicktest_end])
@pytest.mark.parametrize('name, direction, other, expected, emitted', [
    ('udp_loss_upload.json', 'upload', 'download', UPLOAD, 2317.36),
    ('udp_loss_reverse.json', 'download', 'upload', REVERSE, 2162.27),
])
def test_one_way_loss(summarize, name, direction, other, expected, emitted):
    result = summarize(end_of(name), 'udp', direction)

    assert measured(result, direction) == expected
    assert (result['received_mbps'], result['sent_mbps']) == (expected['mbps'], emitted)
    assert f'{other}_mbps' not in result


@pytest.mark.parametrize('summarize', [summarize_manual_end, summarize_quicktest_end])
def test_bidir_loss_of_each_direction(summarize):
    result = summarize(end_of('udp_loss_bidir.json'), 'udp', 'bidir')

    assert measured(result, 'upload') == BIDIR_UP
    assert measured(result, 'download', 'download_') == BIDIR_DOWN
    assert (result['sent_mbps'], result['download_sent_mbps']) == (1872.16, 1815.25)
