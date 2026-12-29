"""Lot 5, step 5: sequence, parallel MTR, busy ports, fallback, stop and resume."""
import subprocess
import threading
import time

import pytest
from conftest import FakeProcess
from qualification_fakes import (
    BUSY,
    IP,
    Box,
    answer,
    attempt,
    codes,
    line,
    snapshot,
    udp_report,
)

from qualification import preflight
from qualification.runner import QualificationError


@pytest.fixture
def box(tmp_path, monkeypatch, app):
    return Box(tmp_path, monkeypatch)


@pytest.fixture
def commands(fake_popen):
    return fake_popen(answer)


def is_ramp(cmd):
    return cmd[0] == 'iperf3' and '-u' in cmd and cmd[cmd.index('-t') + 1] != '1'


def free(box):
    return not box.lock.locked() and not box.jobs.has_active() and box.runner.running_id() is None


def test_a_position_runs_its_lines(box, commands):
    campaign = box.run(box.create())

    statuses = {item['id']: item['status'] for item in campaign['lines']}
    assert statuses == {'T1': 'pending', 'T2': 'done', 'T3': 'done', 'T4': 'done',
                        'T5': 'pending'}
    assert campaign['status'] == 'draft'
    assert campaign['versions']['iperf3'] == '3.17'
    assert free(box)


def test_content_of_a_line(box, commands):
    result = attempt(box.run(box.create(), lines=['T2']), 'T2')

    assert result['server'] == {'host': 'ping.online.net', 'ip': IP, 'fallback': False}
    assert (result['path_mtu'], result['reference_ping']['rtt_avg']) == (1500, 2.0)
    assert result['mtr']['idle']['cycles'] == 500
    assert result['mtr']['load']['hubs']
    assert [s['percent'] for s in result['steps']] == [10, 50, 90, 100] * 2
    assert [s['requested_mbps'] for s in result['steps']] == [2.0, 10.0, 18.0, 20.0] * 2
    assert result['interface_before'] == result['interface_after'] == snapshot()
    assert result['ended_at'] >= result['started_at']


def test_order_of_the_commands(box, commands):
    box.run(box.create(), lines=['T3'])

    tools = [(c[0], c[c.index('-t') + 1] if '-u' in c else '') for c in commands
             if '--version' not in c and c[0] != 'timedatectl']
    assert tools == [('iperf3', '1'), ('ping', ''), ('ping', ''), ('mtr', ''), ('mtr', ''),
                     ('iperf3', '30'), ('iperf3', '30'), ('iperf3', '60'), ('iperf3', '60'),
                     ('mtr', ''), ('iperf3', '30'), ('iperf3', '30'), ('iperf3', '60'),
                     ('iperf3', '60')]
    idle, load, _ = [c for c in commands if c[0] == 'mtr' and '-c' in c]
    assert (idle[idle.index('-c') + 1], load[load.index('-c') + 1]) == ('500', '950')
    assert all(IP in c for c in commands if '--version' not in c and c[0] != 'timedatectl')


def test_tcp_follows_a_clean_t2(box, commands):
    campaign = box.run(box.create())

    assert [t['sessions'] for t in campaign['tcp']['tests']] == [1, 10] * 2
    assert campaign['tcp']['line'] == 'T2'


def test_no_tcp_after_udp_loss(box, fake_popen):
    fake_popen(lambda cmd: udp_report(cmd, loss=1) if is_ramp(cmd) else answer(cmd))

    campaign = box.run(box.create(), lines=['T2'])

    assert campaign['tcp'] == {'line': 'T2', 'tests': [], 'skipped': 'udp_loss'}


def test_each_line_of_the_other_positions(box, commands):
    campaign = box.create(site_b_mbps=10, site_b_host='b.example', site_b_port=5201)
    campaign = box.run(campaign, position='site_b', connection='unknown')

    assert [s['requested_mbps'] for s in attempt(campaign, 'T5')['steps']] == [1, 5, 9, 10] * 2
    campaign = box.run(campaign, lines=['T6'])
    result = attempt(campaign, 'T6')
    assert result['server']['host'] == 'b.example'
    assert result['steps'][-1]['requested_mbps'] == 10
    assert result['steps'][-1]['port'] == 5201
    assert campaign['confidence_reducers'] == ['connection_site_b_unknown']


def test_port_capacity_makes_the_top_step_inconclusive(box, commands):
    campaign = box.run(box.create(subscribed_mbps=1000), lines=['T2'])

    steps = attempt(campaign, 'T2')['steps']
    assert [s['inconclusive_reasons'] for s in steps] == [[], [], [], ['port_limit']] * 2
    assert steps[-1]['inconclusive'] is True
    assert 'preliminary' in campaign['flags']


def test_progress_is_broadcast(box, commands):
    campaign = box.run(box.create(), lines=['T2'])

    names = {name for name, _ in box.events}
    payloads = [p for name, p in box.events
                if name == 'qualification_state' and p['status'] == 'running' and p['line']]
    assert names == {'qualification_state', 'qualification_mtr'}
    assert [p['phase'] for p in payloads][:4] == ['server', 'preflight', 'mtr_idle', 'ramp']
    assert all(p['remaining_s'] >= 0 and p['elapsed_s'] >= 0 for p in payloads)
    assert box.events[-1][1] == {
        'id': campaign['id'], 'status': 'draft', 'position': None, 'line': None,
        'phase': None, 'percent': None, 'elapsed_s': 0, 'remaining_s': 0, 'server': None,
        'mbps': None, 'duration': None, 'sessions': None, 'step_elapsed': 0,
        'closing': False}


def test_mtr_and_iperf_run_together_without_killing_each_other(box, monkeypatch, app):
    ramp_over, terminated, running = threading.Event(), [], []

    class Mtr(FakeProcess):
        returncode = None

        def communicate(self, timeout=None):
            assert ramp_over.wait(5)
            self.returncode = 0
            return super().communicate()

        def terminate(self):
            terminated.append(self)

    def popen(cmd, **kwargs):
        if cmd[0] == 'mtr' and '950' in cmd:
            process = Mtr(text=kwargs.get('text', False), **answer(cmd))
            process.returncode = None
            ramp_over.clear()
            running.append(process)
            return process
        if is_ramp(cmd):
            assert running and running[-1].returncode is None
            if cmd[cmd.index('-b') + 1] == '20000K':
                ramp_over.set()
        return FakeProcess(text=kwargs.get('text', False), **answer(cmd))

    monkeypatch.setattr(subprocess, 'Popen', popen)

    campaign = box.run(box.create(), lines=['T2'])

    assert attempt(campaign, 'T2')['mtr']['load']['covers_ramp'] is True
    assert terminated == []
    assert line(campaign, 'T2')['status'] == 'done'


def test_an_mtr_shorter_than_the_ramp_is_said(box, monkeypatch, app):
    def popen(cmd, **kwargs):
        if is_ramp(cmd):
            time.sleep(0.02)  # the ramp outlasts the MTR, read by its own thread
        return FakeProcess(text=kwargs.get('text', False), **answer(cmd))

    monkeypatch.setattr(subprocess, 'Popen', popen)
    campaign = box.run(box.create(), lines=['T2'])

    assert attempt(campaign, 'T2')['mtr']['load']['covers_ramp'] is False


def test_a_busy_port_is_skipped(box, fake_popen):
    fake_popen(lambda cmd: BUSY if '5200' in cmd else answer(cmd))

    result = attempt(box.run(box.create(), lines=['T2']), 'T2')

    assert [(s['port'], s['busy_ports']) for s in result['steps']] == [(5201, [5200])] * 8


def test_the_third_target_falls_back_to_another_server(box, fake_popen):
    fake_popen(lambda cmd: BUSY if '5002' in cmd else answer(cmd))

    campaign = box.run(box.create(), lines=['T4'])

    assert attempt(campaign, 'T4')['server'] == {
        'host': 'ch.iperf.014.fr', 'ip': IP, 'fallback': True}
    assert {s['port'] for s in attempt(campaign, 'T4')['steps']} == {15315}
    assert 'fallback_server' in codes(campaign)


def test_busy_range_interrupts_the_line_and_goes_on(box, fake_popen):
    fake_popen(lambda cmd: BUSY if is_ramp(cmd) and cmd[4].startswith('52') and
               cmd[cmd.index('-b') + 1] == '10000K' else answer(cmd))

    campaign = box.run(box.create(), lines=['T2', 'T4'])

    assert line(campaign, 'T2')['status'] == 'interrupted'
    assert attempt(campaign, 'T2')['error']['message_key'] == 'srv.ports_unavailable'
    assert len(attempt(campaign, 'T2')['steps']) == 1
    assert line(campaign, 'T4')['status'] == 'done'
    assert campaign['status'] == 'interrupted'


def test_a_single_port_is_retried_three_times(box, fake_popen):
    calls = []

    def respond(cmd):
        if is_ramp(cmd):
            calls.append(cmd)
        return BUSY if is_ramp(cmd) else answer(cmd)

    fake_popen(respond)

    campaign = box.run(box.create(site_b_host='b', site_b_port=5201), lines=['T6'])

    assert len(calls) == 4
    assert sum(box.slept) == 9
    assert line(campaign, 'T6')['status'] == 'interrupted'


@pytest.mark.parametrize('failing, message', [
    (lambda cmd: is_ramp(cmd), 'srv.qualif_step_failed'),
    (lambda cmd: cmd[0] == 'iperf3' and '-u' in cmd, 'srv.qualif_step_failed'),
])
def test_an_iperf_error_fails_the_line(box, fake_popen, failing, message):
    error = {'stdout': '{"error": "no route to host"}'}
    fake_popen(lambda cmd: error if failing(cmd) else answer(cmd))

    campaign = box.run(box.create(), lines=['T2'])

    assert line(campaign, 'T2')['status'] == 'failed'
    assert attempt(campaign, 'T2')['error'] == {
        'message_key': message, 'detail': 'no route to host'}
    assert campaign['tcp'] is None
    assert free(box)


def test_an_unresolved_name_fails_the_line(tmp_path, monkeypatch, commands):
    box = Box(tmp_path, monkeypatch, resolve=lambda host: None)

    campaign = box.run(box.create(), lines=['T2'])

    assert attempt(campaign, 'T2')['error']['message_key'] == 'srv.dns_failed'


def test_a_failed_mtr_does_not_lose_the_ramp(box, fake_popen):
    fake_popen(lambda cmd: {'returncode': 1, 'stderr': 'denied'}
               if cmd[0] == 'mtr' and '-c' in cmd else answer(cmd))

    campaign = box.run(box.create(), lines=['T2'])

    assert line(campaign, 'T2')['status'] == 'done'
    assert attempt(campaign, 'T2')['mtr']['idle']['error'] == 'denied'
    assert codes(campaign).count('mtr_failed') == 3


@pytest.mark.parametrize('state, blocker', [({'duplex': 'half'}, 'duplex_not_full'),
                                            ({'wireless': True}, 'wifi')])
def test_a_local_problem_blocks_the_position(box, commands, monkeypatch, state, blocker):
    monkeypatch.setattr(preflight, 'interface_snapshot', lambda: snapshot(**state))

    campaign = box.run(box.create())

    assert not any(is_ramp(c) for c in commands)
    assert campaign['positions']['termination']['preflights'][-1]['blockers'] == [blocker]
    assert campaign['status'] == 'draft'
    assert 'local_problem' in codes(campaign)
    assert free(box)


def test_errors_increasing_during_the_checks_block(box, commands, monkeypatch):
    seen = []

    def growing():
        seen.append(1)
        counters = {**snapshot()['counters'], 'rx_crc_errors': len(seen)}
        return snapshot(counters=counters)

    monkeypatch.setattr(preflight, 'interface_snapshot', growing)

    campaign = box.run(box.create())

    assert not any(is_ramp(c) for c in commands)
    assert line(campaign, 'T2')['status'] == 'failed'
    assert attempt(campaign, 'T2')['error']['message_key'] == 'srv.qualif_local_problem'
    assert line(campaign, 'T3')['status'] == 'pending'


def stop_at(box, monkeypatch, number):
    """Ask to stop while the `number`-th command of the run is running."""
    seen = []

    class Stopping(FakeProcess):
        def communicate(self, timeout=None):
            if len(seen) == number:
                seen.append(None)
                assert box.runner.stop() is True
            return super().communicate()

    def popen(cmd, **kwargs):
        seen.append(cmd)
        # A loaded MTR is waited for after the ramp, by its thread: stop as it starts.
        if len(seen) == number and cmd[0] == 'mtr' and '950' in cmd:
            seen.append(None)
            assert box.runner.stop() is True
        return Stopping(text=kwargs.get('text', False), **answer(cmd))

    monkeypatch.setattr(subprocess, 'Popen', popen)


# 3 commands describe the machine, then 9 make the line.
@pytest.mark.parametrize('number', range(1, 13))
def test_stop_then_resume_from_every_point(box, monkeypatch, app, fake_popen, number):
    stop_at(box, monkeypatch, number)

    campaign = box.run(box.create(), lines=['T3'])

    assert free(box)
    assert campaign['status'] in ('interrupted', 'draft')
    assert line(campaign, 'T3')['status'] in ('interrupted', 'pending')
    assert 'stopped_by_user' in codes(campaign)
    fake_popen(answer)

    campaign = box.run(campaign, lines=['T3'])

    assert line(campaign, 'T3')['status'] == 'done'
    assert [s['percent'] for s in attempt(campaign, 'T3')['steps']] == [10, 50, 90, 100] * 2


def test_an_unexpected_error_releases_the_lock(box, fake_popen):
    def respond(cmd):
        if cmd[0] == 'ping':
            raise RuntimeError('bug')
        return answer(cmd)

    fake_popen(respond)

    campaign = box.run(box.create(), lines=['T3'])

    assert free(box)
    assert 'internal_error' in codes(campaign)
    assert line(campaign, 'T3')['status'] == 'interrupted'


def test_the_lock_is_released_when_the_task_cannot_start(tmp_path, monkeypatch):
    def refuse(target, *args):
        raise RuntimeError('no greenlet')

    box = Box(tmp_path, monkeypatch, spawn=refuse)
    campaign = box.create()

    with pytest.raises(RuntimeError):
        box.run(campaign)

    assert free(box)
    assert box.store.load(campaign['id'])['status'] != 'running'


def start_error(box, *args):
    with pytest.raises(QualificationError) as error:
        box.runner.start(*args)
    return error.value.status, error.value.message_key


def test_refused_starts(box, commands):
    campaign = box.create()
    identifier = campaign['id']

    assert start_error(box, '20200101T000000Z-aaaa', 'lan', 'direct', None) == (
        404, 'srv.qualif_not_found')
    for args in (('roof', 'direct', None), ('lan', 'wifi', None), ('lan', 'direct', ['T2']),
                 ('lan', 'direct', 'T1'), (['lan'], 'direct', None), ('lan', 'direct', [1])):
        assert start_error(box, identifier, *args) == (400, 'srv.qualif_invalid_field')
    job = box.jobs.add('someone', 'ping')
    assert start_error(box, identifier, 'lan', 'direct', None) == (409, 'srv.test_busy')
    box.jobs.remove(job)
    box.lock.acquire()
    assert start_error(box, identifier, 'lan', 'direct', None) == (409, 'srv.test_busy')
    box.lock.release()
    box.run(campaign, position='lan')
    assert start_error(box, identifier, 'lan', 'direct', None) == (
        409, 'srv.qualif_nothing_to_run')


def test_the_whole_matrix_ends_done(box, commands):
    campaign = box.create(site_b_host='b', site_b_port=5201, connection='direct')
    for position in ('lan', 'termination', 'site_b'):
        campaign = box.run(campaign, position=position)

    assert campaign['status'] == 'done'


def test_nothing_to_stop(box):
    assert box.runner.stop() is False
    assert box.runner.stop('20200101T000000Z-aaaa') is False
    assert box.runner.interrupt('reboot') is True


def test_delete_is_refused_while_running(tmp_path, monkeypatch, commands):
    pending = []
    box = Box(tmp_path, monkeypatch, spawn=lambda target, *args: pending.append((target, args)))
    campaign = box.create()
    box.run(campaign)

    with pytest.raises(QualificationError) as error:
        box.runner.delete(campaign['id'])

    assert error.value.status == 409
    assert box.runner.interrupt('reboot', timeout=0) is False
    target, args = pending[0]
    target(*args)
    assert 'interrupted_by_reboot' in codes(box.store.load(campaign['id']))
    box.runner.delete(campaign['id'])
    assert box.store.load(campaign['id']) is None


def test_lock_taken_here_and_released_by_a_gevent_task(tmp_path, monkeypatch, app, commands):
    tasks = []

    def spawn(target, *args):
        tasks.append(app.socketio.start_background_task(target, *args))

    box = Box(tmp_path, monkeypatch, spawn=spawn)
    campaign = box.create()
    box.runner.start(campaign['id'], 'lan', 'direct', None)
    assert box.lock.locked()

    tasks[0].join(timeout=5)

    assert free(box)
    assert line(box.store.load(campaign['id']), 'T1')['status'] == 'done'


def test_recovery_at_start_up(box):
    campaign = box.create()
    box.store.save({**campaign, 'status': 'running'})

    box.runner.recover()

    assert box.store.load(campaign['id'])['status'] == 'interrupted'
