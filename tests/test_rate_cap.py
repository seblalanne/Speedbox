"""Lot 4: a test never asks for more than 1 Gbit/s in total."""
import pytest
from conftest import read_fixture

import web.servers
from measure import iperf_tools

SERVER = '192.0.2.10'


def run(send, **options):
    return send('start_iperf3', {'server': SERVER, **options})


@pytest.mark.parametrize('options, total', [
    ({'bandwidth': '2G'}, 2000),
    ({'bandwidth': '1001'}, 1001),
    ({'bandwidth': '500M', 'threads': 4}, 2000),
    ({'bandwidth': '1G', 'threads': 2, 'protocol': 'udp'}, 2000),
    ({'bandwidth': '2000000K', 'direction': 'download'}, 2000),
    ({'bandwidth': '1.5g', 'direction': 'bidir'}, 1500),
])
def test_refuses_a_manual_total_above_the_limit(send, fake_popen, options, total):
    commands = fake_popen(lambda cmd: {})

    events = run(send, **options)

    assert events == [('iperf3_error', {'message_key': 'srv.bitrate_too_high',
                                        'total': total, 'max': 1000})]
    assert commands == []


@pytest.mark.parametrize('protocol', ['tcp', 'udp'])
@pytest.mark.parametrize('bandwidth', ['0', '', '0M'])
@pytest.mark.parametrize('threads, per_stream', [(1, '1000000000'), (4, '250000000')])
def test_max_shares_one_gigabit_between_the_streams(send, fake_popen, protocol, bandwidth,
                                                    threads, per_stream):
    commands = fake_popen(lambda cmd: {'stdout': read_fixture(f'{protocol}_upload.json')})

    run(send, protocol=protocol, bandwidth=bandwidth, threads=threads)

    [cmd] = commands
    assert cmd[cmd.index('-b') + 1] == per_stream


@pytest.mark.parametrize('options', [
    {'bandwidth': '1G'}, {'bandwidth': '1000'}, {'bandwidth': '250M', 'threads': 4},
])
def test_accepts_exactly_the_limit(send, fake_popen, options):
    commands = fake_popen(lambda cmd: {'stdout': read_fixture('tcp_upload.json')})

    run(send, **options)

    assert len(commands) == 1


@pytest.mark.parametrize('bitrate', [1001, '2000', 1e6])
def test_quicktest_refuses_a_target_above_the_limit(app, send, fake_popen, bitrate):
    web.servers.save_servers([{'name': 'x', 'host': 'ok.lan', 'favorite': True}])
    commands = fake_popen(lambda cmd: {})

    events = send('start_quicktest', {'target_bitrate': bitrate})

    assert events == [('quicktest_error', {'message_key': 'srv.bitrate_too_high',
                                           'total': float(bitrate), 'max': 1000})]
    assert commands == []


def test_quicktest_tcp_single_stream_is_capped_at_the_target(app, send, fake_popen):
    web.servers.save_servers([{'name': 'x', 'host': 'ok.lan', 'favorite': True}])
    commands = fake_popen(lambda cmd: {'stdout': '{}'})

    send('start_quicktest', {'target_bitrate': 1000})

    rates = [cmd[cmd.index('-b') + 1] for cmd in commands if cmd[0] == 'iperf3']
    assert rates == ['1000M', '1000M', '1000M', '1000M', '250M', '250M']


@pytest.mark.parametrize('tiny', ['0.0000001', '0.0000001K', '0.0000000001G'])
def test_rate_below_one_bit_per_second_is_bounded_like_max(tiny):
    # iperf3 truncates such a value to 0, which it reads as unlimited
    assert iperf_tools._stream_rate(tiny, 1) == str(iperf_tools.MAX_TOTAL_BPS)
    assert iperf_tools.total_requested_bps(tiny, 1) == iperf_tools.MAX_TOTAL_BPS


def test_quicktest_tcp_single_stream_never_exceeds_the_target(app, send, fake_popen):
    web.servers.save_servers([{'name': 'x', 'host': 'ok.lan', 'favorite': True}])
    commands = fake_popen(lambda cmd: {'stdout': '{}'})

    send('start_quicktest', {'target_bitrate': 100})

    rates = [cmd[cmd.index('-b') + 1] for cmd in commands if cmd[0] == 'iperf3']
    assert rates == ['100M', '100M', '100M', '100M', '25M', '25M']
