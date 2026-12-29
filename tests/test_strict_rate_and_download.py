"""The target rate is a ceiling in both directions: upload first, then download (`-R`)."""
import pytest

from measure import iperf_tools
from quicktest import sequence

SERVER = {'name': 'Lab', 'host': 'ok.lan', 'favorite': True}


def option(cmd, name):
    return cmd[cmd.index(name) + 1]


def bits(value):
    return iperf_tools.total_requested_bps(value, 1)


def iperf_steps(target):
    return [s for s in sequence.build_steps([SERVER], target) if s['type'] == 'iperf3']


def test_each_rate_is_measured_upwards_then_downwards():
    directions = [s['direction'] for s in iperf_steps(100)]

    assert directions == ['upload', 'download'] * 3


@pytest.mark.parametrize('target', [1, 2, 3, 3.9, 10, 101, 999.9, 1000])
def test_no_step_asks_for_more_than_the_target(target):
    for step in iperf_steps(target):
        assert 0 < bits(step['bitrate']) * step['streams'] <= target * 1_000_000


def test_download_steps_use_reverse_and_upload_steps_do_not():
    for step in iperf_steps(100):
        cmd = iperf_tools.build_quicktest_command('ok.lan', 5201, step)
        assert ('-R' in cmd) == (step.get('direction') == 'download')
        assert '--bidir' not in cmd


@pytest.mark.parametrize('rate, block', [('100M', '31250'), ('25M', '7812'),
                                         ('250K', '512'), ('1000M', '65536')])
def test_tcp_is_paced_by_the_system_with_small_blocks(rate, block):
    step = {'protocol': 'tcp', 'bitrate': rate, 'duration': 60, 'streams': 1}

    cmd = iperf_tools.build_quicktest_command('ok.lan', 5201, step)

    assert (option(cmd, '-b'), option(cmd, '--fq-rate'), option(cmd, '-l')) == (rate, rate, block)


def test_udp_is_not_paced_on_the_wire():
    """Wire pacing would count the headers and make every UDP run look short."""
    step = {'protocol': 'udp', 'bitrate': '100M', 'duration': 60, 'streams': 1}

    assert '--fq-rate' not in iperf_tools.build_quicktest_command('ok.lan', 5201, step)


def test_the_plan_tells_the_browser_the_direction_of_every_rate():
    plan = sequence.describe_steps(sequence.build_steps([SERVER], 100))

    assert [(p['name'], p.get('direction')) for p in plan] == [
        ('MTR', None), ('UDP 100M ↑', 'upload'), ('UDP 100M ↓', 'download'),
        ('TCP x1 ↑', 'upload'), ('TCP x1 ↓', 'download'),
        ('TCP x4 @25M ↑', 'upload'), ('TCP x4 @25M ↓', 'download')]
