"""Characterization of the manual iperf3 test (socket event `start_iperf3`)."""
import json
import subprocess

import pytest
from conftest import FakeProcess, read_fixture, saved_results

SERVER = '192.0.2.10'
BASE = ['iperf3', '-c', SERVER, '-p', '5201', '-t', '10', '-J', '--forceflush',
        '--connect-timeout', '3000']


def ok(fixture):
    return lambda cmd: {'stdout': read_fixture(fixture)}


def run(send, **options):
    return send('start_iperf3', {'server': SERVER, **options})


def final_result(events):
    return dict(events)['iperf3_complete']['data']


@pytest.mark.parametrize('options, extra', [
    ({}, ['-b', '1000000000']),
    ({'direction': 'download'}, ['-R', '-b', '1000000000']),
    ({'direction': 'bidir'}, ['--bidir', '-b', '1000000000']),
    ({'direction': 'upload', 'bandwidth': '100'}, ['-b', '100M']),
    ({'direction': 'upload', 'bandwidth': '1G'}, ['-b', '1G']),
    ({'direction': 'upload', 'bandwidth': ''}, ['-b', '1000000000']),
    ({'direction': 'upload', 'threads': '4'}, ['-b', '250000000', '-P', '4']),
    ({'direction': 'upload', 'protocol': 'udp', 'bandwidth': '20M'}, ['-u', '-l', '1200', '--get-server-output', '-b', '20M']),
    ({'direction': 'download', 'protocol': 'udp', 'bandwidth': '20', 'threads': '2'},
     ['-R', '-u', '-l', '1200', '--get-server-output', '-b', '20M', '-P', '2']),
])
def test_builds_the_expected_command(send, fake_popen, options, extra):
    commands = fake_popen(ok('tcp_upload.json'))

    run(send, **options)

    assert commands == [BASE + extra]


def test_refuses_a_missing_server(send):
    assert send('start_iperf3', {}) == [('iperf3_error', {'message_key': 'srv.server_required'})]


def test_summarizes_a_tcp_upload_and_saves_it(app, send, fake_popen):
    fake_popen(ok('tcp_upload.json'))

    events = run(send, direction='upload', test_name=' site A ')

    result = final_result(events)
    assert result == {
        'server': SERVER, 'port': 5201, 'duration': 10, 'direction': 'upload', 'protocol': 'tcp',
        'sent_mbps': 50.33, 'received_mbps': 50.32,
        'sent_bytes': 18874368, 'received_bytes': 18874368, 'retransmits': 0,
        'upload_mbps': 50.32,
        'test_name': 'site A', 'timestamp': result['timestamp'], 'test_type': 'iperf3',
    }
    [(name, stored)] = saved_results(app).items()
    assert name.startswith('site_A_iperf3_')
    assert {k: v for k, v in stored.items() if k != 'iperf3'} == result


def test_emits_one_event_per_tcp_interval(send, fake_popen):
    fake_popen(ok('tcp_upload.json'))

    events = run(send, direction='upload')

    intervals = [data for name, data in events if name == 'iperf3_interval']
    assert [name for name, _ in events] == [
        'iperf3_started', *['iperf3_interval'] * 3, 'iperf3_complete']
    assert intervals[0] == {
        'seconds': 1.0, 'mbps': 50.33, 'bytes': 6291456, 'retransmits': 0, 'sender': True}


def test_summarizes_udp_with_jitter_and_loss(send, fake_popen):
    fake_popen(ok('udp_reverse.json'))

    events = run(send, protocol='udp', bandwidth='20M', direction='download')

    result = final_result(events)
    assert result == {
        'download_mbps': 20.01, 'out_of_order': 0,
        'server': SERVER, 'port': 5201, 'duration': 10,
        'direction': 'download', 'protocol': 'udp',
        'sent_mbps': 20.01, 'received_mbps': 20.01,
        'sent_bytes': 7503872, 'received_bytes': 7503872, 'retransmits': 0,
        'jitter_ms': 0.074, 'lost_packets': 0, 'total_packets': 229, 'lost_percent': 0.0,
        'requested_mbps': 20.0, 'inconclusive': False,
        'test_name': '', 'timestamp': result['timestamp'], 'test_type': 'iperf3',
    }
    assert dict(events)['iperf3_interval'] == {
        'seconds': 3.0, 'mbps': dict(events)['iperf3_interval']['mbps'],
        'bytes': dict(events)['iperf3_interval']['bytes'], 'retransmits': None, 'sender': False,
        'jitter_ms': dict(events)['iperf3_interval']['jitter_ms'],
        'lost_packets': 0, 'packets': dict(events)['iperf3_interval']['packets'],
        'lost_percent': 0.0,
    }


def test_computes_udp_loss_percent_from_packet_counts(send, fake_popen):
    data = json.loads(read_fixture('udp_upload.json'))
    data['end']['sum'].update(lost_packets=5, packets=200, lost_percent=99)
    for name in ('sum_sent', 'sum_received'):
        data['end'][name].update(packets=200)
    blksize = data['start']['test_start']['blksize']
    data['end']['sum_received'].update(bytes=195 * blksize)
    fake_popen(lambda cmd: {'stdout': json.dumps(data)})

    result = final_result(run(send, protocol='udp', direction='upload'))

    assert (result['lost_percent'], result['lost_packets'], result['total_packets']) == (2.5, 5, 200)


@pytest.mark.parametrize('output, message', [
    ({'stdout': 'garbage'}, 'iperf3: invalid JSON output'),
    ({'stdout': '', 'stderr': ' boom \n', 'returncode': 1}, 'boom'),
    ({'stdout': '{"error": "unable to connect"}', 'returncode': 1}, 'unable to connect'),
    ({'stdout': '{}', 'returncode': 1}, 'iperf3 error'),
    ({'stdout': '{}', 'stderr': 'bad', 'returncode': 1}, 'bad'),
    ({'stdout': '[]'}, 'iperf3: invalid JSON output'),
])
def test_reports_iperf3_failures_without_saving(app, send, fake_popen, output, message):
    fake_popen(lambda cmd: output)

    events = run(send)

    assert events[-1] == ('iperf3_error', {'message': message})
    assert saved_results(app) == {}


def test_reports_a_timeout(send, monkeypatch):
    class Hanging(FakeProcess):
        def communicate(self, timeout=None):
            raise subprocess.TimeoutExpired('iperf3', timeout)

    monkeypatch.setattr(subprocess, 'Popen', lambda cmd, **kwargs: Hanging())

    assert run(send)[-1] == ('iperf3_error', {'message_key': 'srv.test_timeout'})


# --- Regressions fixed in lot 2 ------------------------------------------------

@pytest.mark.parametrize('fixture, protocol', [('tcp_bidir.json', 'tcp'),
                                               ('udp_bidir.json', 'udp')])
def test_bidir_download_rate_comes_from_the_reverse_direction(send, fake_popen, fixture, protocol):
    # The loopback capture is symmetric: make the reverse direction distinguishable.
    data = json.loads(read_fixture(fixture))
    data['end']['sum_sent_bidir_reverse']['bits_per_second'] = 8_100_000
    data['end']['sum_received_bidir_reverse']['bits_per_second'] = 8_000_000
    fake_popen(lambda cmd: {'stdout': json.dumps(data)})

    result = final_result(run(send, direction='bidir', protocol=protocol))

    # speedtest.html shows received_mbps as the download rate of a bidir test.
    assert result['received_mbps'] == 8.0


def test_udp_max_never_requests_an_unlimited_rate(send, fake_popen):
    commands = fake_popen(ok('udp_upload.json'))

    run(send, protocol='udp', bandwidth='0')

    [cmd] = commands
    assert '-b' in cmd and cmd[cmd.index('-b') + 1] != '0'
