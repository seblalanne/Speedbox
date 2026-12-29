"""Findings of the lot 5 reviews: blockers, TCP, connection, second site, MTR and start-up."""
import subprocess
import time

import pytest
from conftest import FakeProcess
from qualification_fakes import Box, answer, attempt, codes, line, snapshot

from qualification import model, preflight, sheet
from qualification.runner import QualificationError


@pytest.fixture
def box(tmp_path, monkeypatch, app):
    return Box(tmp_path, monkeypatch)


@pytest.fixture
def commands(fake_popen):
    return fake_popen(answer)


def is_tcp(cmd):
    return cmd[0] == 'iperf3' and '-u' not in cmd and '--version' not in cmd


def is_ramp(cmd):
    return cmd[0] == 'iperf3' and '-u' in cmd and cmd[cmd.index('-t') + 1] != '1'


def stop_during(box, monkeypatch, matches):
    """Ask to stop while the first command that `matches` is running."""
    stopped = []

    class Stopping(FakeProcess):
        def communicate(self, timeout=None):
            if not stopped:
                stopped.append(box.runner.stop())
            return super().communicate()

    def popen(cmd, **kwargs):
        kind = Stopping if matches(cmd) else FakeProcess
        return kind(text=kwargs.get('text', False), **answer(cmd))

    monkeypatch.setattr(subprocess, 'Popen', popen)


def context_sheet(campaign):
    return sheet.render(campaign, '2026-12-23T10:00:00+00:00')


# E2 -----------------------------------------------------------------------------------------

def test_errors_increasing_are_recorded_as_a_blocker(box, commands, monkeypatch):
    seen = []

    def growing():
        seen.append(1)
        return snapshot(counters={**snapshot()['counters'], 'rx_errors': len(seen)})

    monkeypatch.setattr(preflight, 'interface_snapshot', growing)

    campaign = box.run(box.create())

    check = campaign['positions']['termination']['preflights'][-1]
    assert check['blockers'] == ['errors_increasing']


# E3 -----------------------------------------------------------------------------------------

def interrupted_tcp(box, monkeypatch, fake_popen):
    stop_during(box, monkeypatch, is_tcp)
    campaign = box.run(box.create(), lines=['T2'])
    commands = fake_popen(answer)
    return campaign, commands


def test_an_interrupted_tcp_test_is_reported(box, monkeypatch, fake_popen, app):
    campaign, _ = interrupted_tcp(box, monkeypatch, fake_popen)

    assert line(campaign, 'T2')['status'] == 'done'
    assert model.tcp_pending(campaign) is True
    assert 'T2: TCP test missing' in sheet.gaps(campaign)
    assert 'T2: TCP test missing' in context_sheet(campaign)


def test_an_interrupted_tcp_test_is_run_again_without_redoing_t2(box, monkeypatch, fake_popen,
                                                                 app):
    campaign, commands = interrupted_tcp(box, monkeypatch, fake_popen)

    campaign = box.run(campaign, lines=[])

    assert not any(is_ramp(c) for c in commands)
    assert [t['sessions'] for t in campaign['tcp']['tests']] == [1, 10] * 2
    assert len(line(campaign, 'T2')['attempts']) == 1
    assert model.tcp_pending(campaign) is False


def test_the_resume_of_a_position_runs_the_missing_tcp_first(box, monkeypatch, fake_popen, app):
    campaign, commands = interrupted_tcp(box, monkeypatch, fake_popen)

    campaign = box.run(campaign)

    tools = [c for c in commands if is_tcp(c) or is_ramp(c)]
    assert is_tcp(tools[0]) and is_ramp(tools[-1])
    assert len(campaign['tcp']['tests']) == 4


def test_lines_all_done_without_tcp_are_not_a_finished_campaign(box, monkeypatch, fake_popen,
                                                                app):
    stop_during(box, monkeypatch, is_tcp)
    campaign = box.create(second_site='no')
    campaign = box.run(campaign, position='lan')
    campaign = box.run(campaign, lines=['T3', 'T4'])
    campaign = box.run(campaign, lines=['T2'])

    assert {item['status'] for item in campaign['lines']} == {'done'}
    assert campaign['status'] == 'interrupted'


# E4 -----------------------------------------------------------------------------------------

def test_each_attempt_keeps_the_connection_declared_for_it(box, commands, fake_popen):
    fake_popen(lambda cmd: {'stdout': '{"error": "x"}'} if is_ramp(cmd) else answer(cmd))
    campaign = box.run(box.create(), connection='behind_equipment', lines=['T3'])
    fake_popen(answer)
    campaign = box.run(campaign, connection='direct', lines=['T3'])
    campaign = box.run(campaign, connection='unknown', lines=['T4'])

    assert [a['connection'] for a in line(campaign, 'T3')['attempts']] == [
        'behind_equipment', 'direct']
    rows = context_sheet(campaign)
    block_t3 = rows[rows.index('T3 ('):rows.index('T4 (')]
    block_t4 = rows[rows.index('T4 ('):rows.index('T5 (')]
    assert 'Branchement / Connection: direct' in block_t3
    assert 'Branchement / Connection: unknown' in block_t4


# M2 -----------------------------------------------------------------------------------------

def test_the_list_says_when_a_draft_already_holds_measures(box, commands):
    campaign = box.create()
    assert box.store.list()[0]['partial'] is False

    box.run(campaign, lines=['T2'])

    assert box.store.list()[0]['partial'] is True


# M4 -----------------------------------------------------------------------------------------

def failing_mtr(cmd):
    return {'returncode': 1, 'stderr': 'denied'} if cmd[0] == 'mtr' and '-c' in cmd else answer(cmd)


def test_a_line_whose_mtr_failed_can_be_run_again(box, fake_popen):
    fake_popen(failing_mtr)
    campaign = box.run(box.create(), lines=['T3'])
    fake_popen(answer)

    campaign = box.run(campaign, lines=['T3'])

    assert len(line(campaign, 'T3')['attempts']) == 2
    assert not [gap for gap in sheet.gaps(campaign) if gap.startswith('T3')]


def test_a_complete_line_is_not_run_again(box, commands):
    campaign = box.run(box.create(), lines=['T3'])

    with pytest.raises(QualificationError) as error:
        box.run(campaign, lines=['T3'])

    assert error.value.message_key == 'srv.qualif_nothing_to_run'


def test_a_failed_rerun_keeps_the_measures_already_made(box, fake_popen):
    fake_popen(failing_mtr)
    campaign = box.run(box.create(), lines=['T3'])
    fake_popen(lambda cmd: {'stdout': '{"error": "gone"}'} if is_ramp(cmd) else answer(cmd))

    campaign = box.run(campaign, lines=['T3'])

    assert line(campaign, 'T3')['status'] == 'done'
    assert model.counted_attempt(line(campaign, 'T3'))['status'] == 'done'
    assert 'T3: MTR idle missing' in sheet.gaps(campaign)


def test_a_rerun_cut_by_a_restart_keeps_the_line_done(box, commands):
    campaign = box.run(box.create(), lines=['T3'])
    done = attempt(campaign, 'T3')
    campaign = model.add_attempt(campaign, 'T3', {**done, 'status': 'running'})

    recovered = model.interrupted(campaign)

    assert line(recovered, 'T3')['status'] == 'done'
    assert attempt(recovered, 'T3')['status'] == 'interrupted'


# M5 -----------------------------------------------------------------------------------------

def test_the_second_site_must_be_answered(box):
    for value in (None, 'unknown'):
        with pytest.raises(ValueError):
            box.create(second_site=value)


def test_without_a_second_site_there_is_no_t5_nor_t6_and_the_dossier_completes(box, commands):
    campaign = box.create(second_site='no', site_b_host='b', site_b_port=5201)
    assert [item['id'] for item in campaign['lines']] == ['T1', 'T2', 'T3', 'T4']

    for position in ('lan', 'termination'):
        campaign = box.run(campaign, position=position)

    assert campaign['status'] == 'done'
    assert sheet.gaps(campaign) == []
    assert campaign['context']['site_b_server'] is None


def test_with_a_second_site_and_no_server_t6_is_reported(box):
    campaign = box.create()

    assert 'T6: not proposed (no iperf3 server on the other site)' in sheet.gaps(campaign)


# M6 -----------------------------------------------------------------------------------------

def test_an_mtr_stopped_by_the_code_is_not_reported_as_failed(box, monkeypatch, app):
    class Killed(FakeProcess):
        returncode = None

        def __init__(self, **output):
            super().__init__(**output)
            self.returncode = None

        def communicate(self, timeout=None):
            while self.returncode is None:
                time.sleep(0.001)
            return '', ''

        def terminate(self):
            self.returncode = -15

        kill = terminate

    def popen(cmd, **kwargs):
        if cmd[0] == 'mtr' and '950' in cmd:
            return Killed(text=kwargs.get('text', False), **answer(cmd))
        if is_ramp(cmd):
            return FakeProcess(stdout='{"error": "lost"}')
        return FakeProcess(text=kwargs.get('text', False), **answer(cmd))

    monkeypatch.setattr(subprocess, 'Popen', popen)

    campaign = box.run(box.create(), lines=['T3'])

    assert line(campaign, 'T3')['status'] == 'failed'
    assert 'mtr_failed' not in codes(campaign)
