"""A port that does not answer is given up after a few seconds for the next one."""
import pytest

from measure.iperf_ports import is_port_unavailable
from measure.iperf_tools import build_manual_command, build_quicktest_command
from qualification import line_run

TIMED_OUT = 'unable to connect to server: Connection timed out'


@pytest.mark.parametrize('command', [
    build_manual_command('h', 5201, 10, 'upload', '10M', 1, 'udp'),
    build_quicktest_command('h', 5201, {'protocol': 'tcp', 'duration': 10,
                                        'streams': 1, 'bitrate': '0'}),
])
def test_iperf3_gives_up_on_a_silent_connection_after_three_seconds(command):
    assert command[command.index('--connect-timeout') + 1] == '3000'


def test_a_connection_timeout_moves_to_the_next_port_of_a_range():
    assert is_port_unavailable(TIMED_OUT, has_range=True)


def test_a_connection_timeout_on_a_single_port_stays_an_error():
    assert not is_port_unavailable(TIMED_OUT, has_range=False)


@pytest.mark.parametrize('error', [
    'unable to connect to server: Name or service not known',
    'control socket has closed unexpectedly',
])
def test_other_errors_do_not_walk_the_range(error):
    assert not is_port_unavailable(error, has_range=True)


def test_a_busy_single_port_is_retried_after_three_seconds():
    assert line_run.RETRY_PAUSE_SECONDS == 3
