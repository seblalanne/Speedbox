"""Lot 5, step 1: shared helpers reused by the qualification mode."""
import pytest

import web.diagnostics
from core.jobs import JobRegistry, launch
from core.validation import clean_text, parse_circuit_ref
from measure import link_info
from measure.mtr_tools import mtr_command, mtr_timeout
from measure.ping_tools import parse_ping_summary


def test_mtr_interval_is_added_only_when_asked():
    assert '-i' not in mtr_command('192.0.2.1', 10, 20)
    cmd = mtr_command('192.0.2.1', 950, 30, interval=0.2)

    assert cmd[cmd.index('-i') + 1] == '0.2'
    assert cmd[-1] == '192.0.2.1'


@pytest.mark.parametrize('cycles, interval, seconds', [(10, 1, 80), (950, 0.2, 440),
                                                       (500, 0.2, 260)])
def test_mtr_timeout_follows_the_interval(cycles, interval, seconds):
    assert mtr_timeout(cycles, interval) == seconds


@pytest.fixture
def sysfs(tmp_path, monkeypatch):
    monkeypatch.setattr(link_info, 'SYS_NET', str(tmp_path))
    interface = tmp_path / 'eth0'
    (interface / 'statistics').mkdir(parents=True)
    return interface


@pytest.mark.parametrize('content, expected', [('full\n', 'full'), ('half\n', 'half'),
                                               ('unknown\n', None), ('', None)])
def test_duplex_is_read_from_sysfs(sysfs, content, expected):
    (sysfs / 'duplex').write_text(content)

    assert link_info.duplex('eth0') == expected


def test_duplex_of_a_virtual_or_missing_interface_is_unknown(sysfs):
    assert link_info.duplex('eth0') is None
    assert link_info.duplex(None) is None


def test_counters_are_read_and_an_unreadable_one_is_unknown(sysfs):
    (sysfs / 'statistics' / 'rx_errors').write_text('3\n')
    (sysfs / 'statistics' / 'rx_crc_errors').write_text('garbage')

    counters = link_info.counters('eth0')

    assert counters['rx_errors'] == 3
    assert counters['rx_crc_errors'] is None
    assert counters['tx_dropped'] is None
    assert set(counters) == {'rx_errors', 'tx_errors', 'rx_crc_errors', 'rx_dropped',
                             'tx_dropped'}


@pytest.mark.parametrize('marker', ['wireless', 'phy80211'])
def test_wireless_interfaces_are_detected(sysfs, marker):
    assert link_info.is_wireless('eth0') is False
    (sysfs / marker).mkdir()

    assert link_info.is_wireless('eth0') is True
    assert link_info.is_wireless(None) is False


def test_registry_tells_whether_a_test_runs():
    jobs = JobRegistry()
    assert jobs.has_active() is False
    job = jobs.add('a', 'ping')
    assert jobs.has_active() is True
    jobs.remove(job)

    assert jobs.has_active() is False


def test_launch_attaches_the_process_and_returns_its_output(fake_popen):
    commands = fake_popen(lambda cmd: {'stdout': 'out', 'stderr': 'err', 'returncode': 2})
    job = JobRegistry().add('a', 'iperf3')

    result = launch(job, ['tool'], 5, lambda elapsed: None, text=True)

    assert result == ('out', 'err', 2)
    assert commands == [['tool']]
    assert job.process is not None


@pytest.mark.parametrize('value', ['REF-1', 'LIA-654321', 'a.b_c', 'x' * 64])
def test_circuit_reference_accepts_safe_names(value):
    assert parse_circuit_ref(value) == value


@pytest.mark.parametrize('value', ['', ' ', 'a b', 'ref ', ' ref', 'a/b', 'a\\b', 'a..b', '..',
                                   'a;b', '<x>', 'a"b', "a'b", 'é', 'x' * 65, 'a\n', None, 7])
def test_circuit_reference_refuses_anything_else(value):
    assert parse_circuit_ref(value) is None


def test_free_text_is_cleaned():
    assert clean_text('  a\x00b\x1b\r\nc  ', 20) == 'ab c'
    assert clean_text('a\r\nb\tc', 20, multiline=True) == 'a\nb c'
    assert clean_text(None, 20) == ''


@pytest.mark.parametrize('value', ['x' * 21, 12, ['a']])
def test_free_text_too_long_or_not_a_string_is_refused(value):
    assert clean_text(value, 20) is None


def test_ping_summary_parser_moved_to_its_module(app):
    output = ('100 packets transmitted, 99 received, 1% packet loss, time 1ms\n'
              'rtt min/avg/max/mdev = 1.0/2.0/3.0/0.5 ms\n')

    assert parse_ping_summary(output) == {
        'packets_sent': 100, 'packets_received': 99, 'loss_percent': 1.0,
        'rtt_min': 1.0, 'rtt_avg': 2.0, 'rtt_max': 3.0, 'rtt_mdev': 0.5}
    assert web.diagnostics.parse_ping_summary is parse_ping_summary
