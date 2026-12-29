"""Characterization of the QuickTest sequence (socket event `start_quicktest`)."""
import re
import socket

import pytest
from conftest import read_fixture, saved_results

import web.servers

HOST = '192.0.2.10'
MTR_CMD = ['mtr', '--raw', '-e', '-b', '-c', '60', '-m', '20', HOST]
LOADED_MTR_CMD = [*MTR_CMD[:5], '59', '-m', '20', '-G', '1', HOST]
IPERF = ['iperf3', '-c', HOST, '-p', '5300', '-t', '60', '-J', '--connect-timeout', '3000']


@pytest.fixture(autouse=True)
def favorite_server(app):
    web.servers.save_servers([{'name': 'Lab', 'host': HOST, 'port': 5300, 'favorite': True}])


def loopback(cmd):
    if cmd[0] == 'mtr':
        return {'stdout': read_fixture('mtr_json_loopback.json')}
    return {'stdout': read_fixture('udp_upload.json' if '-u' in cmd else 'tcp_upload.json')}


def steps(events, status):
    return [d for n, d in events if n == 'quicktest_step' and d['status'] == status]


def run(send, **options):
    return send('start_quicktest', {'test_name': 'site A', 'target_bitrate': 100, **options})


def test_requires_a_favorite_server(app, send):
    web.servers.save_servers([{'host': HOST}])

    assert run(send) == [('quicktest_error', {'message_key': 'srv.no_favorites'})]


def test_runs_mtr_then_each_rate_both_ways(send, fake_popen):
    commands = fake_popen(loopback)

    events = run(send)

    udp = ['-u', '-l', '1200', '--get-server-output', '-b', '100M']
    single = ['-b', '100M', '--fq-rate', '100M', '-l', '31250']
    four = ['-P', '4', '-b', '25M', '--fq-rate', '25M', '-l', '7812']
    assert commands == [
        MTR_CMD,
        LOADED_MTR_CMD, IPERF + udp,
        LOADED_MTR_CMD, IPERF + ['-R', *udp],
        IPERF + single,
        IPERF + ['-R', *single],
        IPERF + four,
        IPERF + ['-R', *four],
    ]
    assert events[-1] == ('quicktest_complete', {'test_name': 'site A', 'total_steps': 7})


def test_builds_the_step_results(app, send, fake_popen):
    fake_popen(loopback)

    events = run(send)

    mtr, udp, _, tcp, *_ = [step['result'] for step in steps(events, 'done')]
    common = {'server': HOST, 'server_name': 'Lab', 'test_name': 'site A',
              'quicktest': True, 'quicktest_id': mtr['quicktest_id'], 'total_steps': 7}
    assert mtr == {
        **common, 'type': 'mtr', 'step': 1, 'label': 'MTR - Lab',
        'src': socket.gethostname(), 'dst': HOST, 'cycles': 60, 'hops': 1,
        'last_hop_loss': 0.0, 'last_hop_avg': 0.056,
        'hubs': mtr['hubs'],
        'timestamp': mtr['timestamp'], 'test_type': 'mtr',
    }
    (hop,) = mtr['hubs']
    assert (hop['hostname'], hop['ip'], hop['avg'], hop['snt'], hop['loss']) == (
        'localhost', '127.0.0.1', 0.056, 5, 0)
    iperf = {**common, 'type': 'iperf3', 'duration': 60, 'streams': 1,
             'port': 5300, 'direction': 'upload', 'test_type': 'iperf3'}
    assert udp == {
        **iperf, 'protocol': 'udp', 'step': 2, 'label': 'UDP 100M ↑ - Lab',
        'loaded_mtr': udp['loaded_mtr'], 'path_comparison': udp['path_comparison'],
        'sent_mbps': 20.01, 'received_mbps': 20.01, 'upload_mbps': 20.01,
        'jitter_ms': 0.047, 'lost_percent': 0,
        'lost_packets': 0, 'total_packets': 229,
        'sent_bytes': 7503872, 'received_bytes': 7503872, 'timestamp': udp['timestamp'],
        'requested_mbps': 100.0, 'inconclusive': True,
    }
    assert tcp == {
        **iperf, 'protocol': 'tcp', 'step': 4, 'label': 'TCP x1 ↑ - Lab',
        'sent_mbps': 50.33, 'received_mbps': 50.32, 'upload_mbps': 50.32,
        'sent_bytes': 18874368,
        'received_bytes': 18874368, 'retransmits': 0, 'timestamp': tcp['timestamp'],
    }


def test_saves_one_file_per_step(app, send, fake_popen):
    fake_popen(loopback)

    events = run(send)

    stored = saved_results(app)
    names = sorted(re.sub(r'\d{8}_\d{6}', 'TS', name) for name in stored)
    assert names == ['site_A_iperf3_tcp_TSZ_step4_up.json',
                     'site_A_iperf3_tcp_TSZ_step5_down.json',
                     'site_A_iperf3_tcp_TSZ_step6_up.json',
                     'site_A_iperf3_tcp_TSZ_step7_down.json',
                     'site_A_iperf3_udp_TSZ_step2_up.json',
                     'site_A_iperf3_udp_TSZ_step3_down.json',
                     'site_A_mtr_TSZ.json']
    by_step = {data['step']: {k: v for k, v in data.items() if k != 'iperf3'}
               for data in stored.values()}
    assert [by_step[n] for n in range(1, 8)] == [s['result'] for s in steps(events, 'done')]


@pytest.mark.parametrize('output, message', [
    ({'stdout': 'garbage'}, 'iperf3: sortie JSON invalide'),
    ({'stdout': 'garbage', 'stderr': 'boom\n'}, 'boom'),
    ({'stdout': '{"error": "server busy"}'}, 'server busy'),
    ({'stdout': '{}', 'returncode': 1}, 'iperf3 returned error'),
])
def test_retries_a_failing_iperf3_step_three_times(send, fake_popen, output, message):
    fake_popen(lambda cmd: loopback(cmd) if cmd[0] == 'mtr' else output)

    events = run(send)

    errors = [e for e in steps(events, 'error') if e['step'] == 2]
    assert [(e['attempt'], e['error']) for e in errors] == [(n, message) for n in (1, 2, 3)]


@pytest.mark.parametrize('output, message', [
    ({'stdout': '', 'stderr': 'no route', 'returncode': 1}, 'no route'),
    ({'stdout': '', 'returncode': 1}, 'MTR error'),
])
def test_does_not_retry_a_failing_mtr_step(send, fake_popen, output, message):
    fake_popen(lambda cmd: output if cmd[0] == 'mtr' else loopback(cmd))

    events = run(send)

    assert [(e['step'], e['error']) for e in steps(events, 'error')] == [(1, message)]
    assert [s['step'] for s in steps(events, 'done')] == [2, 3, 4, 5, 6, 7]
