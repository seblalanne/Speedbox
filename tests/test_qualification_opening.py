"""A test lost while it opens (lossy line) is tried again; one that has started never is."""
import json
import subprocess

import pytest
from conftest import FakeProcess, read_fixture
from pages import needs_node
from qualification_fakes import IP, Box, answer, attempt, codes, line
from test_qualification_page import translations

from core.jobs import JobRegistry
from core.validation import PortRange
from qualification import line_run, measures, opening, sheet
from qualification.plan import Step

LOST_REPLY = 'unable to read from stream socket: Resource temporarily unavailable'
NO_EMISSION = {'start': {'connected': []}, 'intervals': [], 'end': {}, 'error': LOST_REPLY}
FAILED_OPENING = {'stdout': json.dumps(NO_EMISSION), 'returncode': 1}
STARTED = {'stdout': json.dumps({**NO_EMISSION, 'start': {'test_start': {'protocol': 'UDP'}}}),
           'returncode': 1}
EMITTED = {'stdout': json.dumps({**NO_EMISSION, 'intervals': [{'sum': {'bytes': 1200}}]}),
           'returncode': 1}
NO_REPLY = '10 packets transmitted, 0 received, 100% packet loss, time 1ms\n'
STEP = Step(percent=10, kbps=20_000, duration=30)


@pytest.fixture
def box(tmp_path, monkeypatch, app):
    return Box(tmp_path, monkeypatch)


@pytest.fixture
def recorder():
    pauses = []
    built = measures.Recorder(JobRegistry().add('q', 'iperf3'), 'T2-a1', lambda name, _: name,
                              pauses.append)
    return built, pauses


def rate(cmd):
    return cmd[cmd.index('-b') + 1] if '-b' in cmd else None


def is_upload_step(cmd, kbps='10000K'):
    return cmd[0] == 'iperf3' and rate(cmd) == kbps and '-R' not in cmd


def failing(times, matches, response=FAILED_OPENING):
    """Answer `response` to the first `times` commands that match, then measure."""
    seen = []

    def respond(cmd):
        if matches(cmd) and len(seen) < times:
            seen.append(cmd)
            return response
        return answer(cmd)

    return respond


def udp(built):
    return measures.udp_step(built, IP, PortRange(5200, 5202), STEP, lambda elapsed: None)


# What is an opening failure ------------------------------------------------------------

@pytest.mark.parametrize('error', [
    LOST_REPLY, 'unable to read from stream socket: ',
])
def test_an_error_before_the_test_started_is_an_opening_failure(error):
    stdout = json.dumps({**NO_EMISSION, 'error': error})

    assert opening.is_opening_failure(stdout, error, has_range=True)


@pytest.mark.parametrize('response', [STARTED, EMITTED])
def test_a_test_that_started_is_never_an_opening_failure(response):
    assert not opening.is_opening_failure(response['stdout'], LOST_REPLY, has_range=True)


@pytest.mark.parametrize('stdout, error', [
    (json.dumps(NO_EMISSION), 'error - the server is busy running a test'),
    (json.dumps(NO_EMISSION), 'no route to host'),
    ('not json', LOST_REPLY),
    ('[]', LOST_REPLY),
])
def test_other_errors_and_unreadable_outputs_are_not_tried_again(stdout, error):
    assert not opening.is_opening_failure(stdout, error, has_range=False)


SILENT = 'unable to connect to server - firewall issue, etc.: Connection timed out'
NO_CONTROL = 'unable to receive control message - port may not be available: '
BUSY_REPLY = {'stdout': json.dumps({**NO_EMISSION,
                                    'error': 'error - the server is busy running a test'}),
              'returncode': 1}


def error_reply(error):
    return {'stdout': json.dumps({**NO_EMISSION, 'error': error}), 'returncode': 1}


@pytest.mark.parametrize('error, has_range, tried_again', [
    (NO_CONTROL, True, True),
    (NO_CONTROL, False, True),
    (SILENT, False, True),
    (SILENT, True, False),  # another port of the range is tried instead
    ('unable to connect to server: Connection refused', False, False),
])
def test_which_control_errors_are_tried_again(error, has_range, tried_again):
    stdout = json.dumps({**NO_EMISSION, 'error': error})

    assert opening.is_opening_failure(stdout, error, has_range) is tried_again


def test_a_server_still_busy_with_our_lost_test_is_waited_for(recorder, fake_popen):
    replies = [FAILED_OPENING, BUSY_REPLY]
    commands = fake_popen(lambda cmd: replies.pop(0) if replies else answer(cmd))

    result = measures.udp_step(recorder[0], IP, PortRange(5201, 5201), STEP, lambda _: None)

    assert len(commands) == 3
    assert (result['opening_attempts'], result['busy_ports']) == (3, [])


def test_a_server_that_stays_busy_after_a_lost_opening_is_given_up(recorder, fake_popen):
    replies = [FAILED_OPENING]
    fake_popen(lambda cmd: replies.pop(0) if replies else BUSY_REPLY)

    with pytest.raises(measures.OpeningFailed) as failure:
        measures.udp_step(recorder[0], IP, PortRange(5201, 5201), STEP, lambda _: None)

    assert failure.value.attempts == opening.ATTEMPTS


# One step ------------------------------------------------------------------------------

def test_a_lost_opening_is_tried_again_on_the_same_port_and_counted(recorder, fake_popen):
    built, pauses = recorder
    commands = fake_popen(failing(2, lambda cmd: cmd[0] == 'iperf3'))

    result = udp(built)

    assert commands == [measures.udp_command(IP, 5200, 20_000, 30)] * 3
    assert result['opening_attempts'] == 3
    assert sum(pauses) == 2 * opening.PAUSE_SECONDS


def test_a_clean_opening_counts_one_attempt(recorder, fake_popen):
    built, pauses = recorder
    fake_popen(answer)

    assert udp(built)['opening_attempts'] == 1
    assert pauses == []


def test_the_attempts_are_bounded(recorder, fake_popen):
    built, _ = recorder
    commands = fake_popen(lambda cmd: FAILED_OPENING)

    with pytest.raises(measures.OpeningFailed) as failure:
        udp(built)

    assert len(commands) == opening.ATTEMPTS == failure.value.attempts
    assert str(failure.value) == LOST_REPLY
    assert failure.value.used['port'] == 5200


@pytest.mark.parametrize('response', [STARTED, EMITTED])
def test_a_started_test_that_fails_is_run_once(recorder, fake_popen, response):
    commands = fake_popen(lambda cmd: response)

    with pytest.raises(measures.MeasureError) as failure:
        udp(recorder[0])

    assert len(commands) == 1
    assert not isinstance(failure.value, measures.OpeningFailed)


def test_a_stop_during_the_pause_ends_at_once(recorder, fake_popen):
    built, pauses = recorder
    stopping = measures.Recorder(built.job, built.stem, built.write,
                                 lambda seconds: (pauses.append(seconds), built.job.stop()))
    commands = fake_popen(lambda cmd: FAILED_OPENING)

    assert udp(stopping) is None
    assert (len(commands), len(pauses)) == (1, 1)


# A whole line --------------------------------------------------------------------------

def test_a_step_lost_once_is_measured_and_traced(box, fake_popen):
    fake_popen(failing(1, is_upload_step))

    campaign = box.run(box.create(), lines=['T2'])

    steps = attempt(campaign, 'T2')['steps']
    assert [s['opening_attempts'] for s in steps] == [1, 2, 1, 1, 1, 1, 1, 1]
    assert line(campaign, 'T2')['status'] == 'done'
    assert box.slept == [1] * opening.PAUSE_SECONDS


def test_a_lost_probe_is_tried_again(box, fake_popen):
    fake_popen(failing(2, lambda cmd: '-u' in cmd))

    campaign = box.run(box.create(), lines=['T3'])

    assert line(campaign, 'T3')['status'] == 'done'
    assert attempt(campaign, 'T3')['server']['opening_attempts'] == 3


def test_a_step_that_never_opens_is_unmeasured_and_the_next_ones_run(box, fake_popen):
    fake_popen(failing(opening.ATTEMPTS, is_upload_step))

    campaign = box.run(box.create(), lines=['T2', 'T3'])

    steps = attempt(campaign, 'T2')['steps']
    lost = steps[1]
    assert [s['percent'] for s in steps] == [10, 50, 90, 100] * 2
    assert lost['inconclusive_reasons'] == ['not_measured'] and lost['inconclusive'] is True
    assert (lost['sent_mbps'], lost['received_mbps'], lost['lost_percent'],
            lost['jitter_ms']) == (None,) * 4
    assert (lost['opening_attempts'], lost['error']) == (3, LOST_REPLY)
    assert line(campaign, 'T2')['status'] == line(campaign, 'T3')['status'] == 'done'
    assert 'step_not_measured' in codes(campaign) and 'line_failed' not in codes(campaign)
    assert campaign['tcp']['skipped'] == 'udp_not_measured'


def test_the_dossier_says_the_step_is_missing_and_the_line_can_run_again(box, fake_popen):
    fake_popen(failing(opening.ATTEMPTS, is_upload_step))
    campaign = box.run(box.create(), lines=['T2'])

    text = sheet.render(campaign, '2026-12-24T10:00:00+00:00')
    assert {'line': 'T2', 'reason': 'steps', 'detail': None} in sheet.gap_items(campaign)
    assert 'T2: UDP step not measured' in sheet.gaps(campaign)
    assert 'not_measured' in text and 'openings 3' in text and LOST_REPLY in text
    fake_popen(answer)

    campaign = box.run(campaign, lines=['T2'])

    assert len(line(campaign, 'T2')['attempts']) == 2
    assert all(g['reason'] != 'steps' for g in sheet.gap_items(campaign))


def test_an_unreachable_target_ends_the_line(box, fake_popen):
    pings = []

    def respond(cmd):
        if cmd[0] == 'ping' and cmd[cmd.index('-c') + 1] == str(opening.REACH_PINGS):
            pings.append(cmd)
            return {'stdout': NO_REPLY, 'returncode': 1}
        return FAILED_OPENING if is_upload_step(cmd) else answer(cmd)

    fake_popen(respond)

    campaign = box.run(box.create(), lines=['T2'])

    assert len(pings) == 1
    assert line(campaign, 'T2')['status'] == 'failed'
    assert attempt(campaign, 'T2')['error'] == {'message_key': 'srv.qualif_target_lost'}
    assert [s['percent'] for s in attempt(campaign, 'T2')['steps']] == [10, 50]


def test_a_target_that_never_answered_ping_cannot_be_judged_by_it(box, fake_popen):
    def respond(cmd):
        if cmd[0] == 'ping':
            return {'stdout': NO_REPLY, 'returncode': 1}
        return FAILED_OPENING if is_upload_step(cmd) else answer(cmd)

    fake_popen(respond)

    campaign = box.run(box.create(), lines=['T2'])

    assert line(campaign, 'T2')['status'] == 'done'
    assert len(attempt(campaign, 'T2')['steps']) == 8


def test_a_line_without_any_measured_step_fails(box, fake_popen):
    def respond(cmd):
        lost = '-u' in cmd and cmd[cmd.index('-t') + 1] != '1'
        return FAILED_OPENING if lost else answer(cmd)

    fake_popen(respond)

    campaign = box.run(box.create(), lines=['T2'])

    assert line(campaign, 'T2')['status'] == 'failed'
    assert attempt(campaign, 'T2')['error'] == {'message_key': 'srv.qualif_no_step_measured'}
    assert len(attempt(campaign, 'T2')['steps']) == 8


def test_a_stop_while_an_opening_fails_interrupts_the_line(box, monkeypatch, app):
    class Stopping(FakeProcess):
        def communicate(self, timeout=None):
            box.runner.stop()
            return super().communicate()

    started = []

    def popen(cmd, **kwargs):
        if is_upload_step(cmd):
            started.append(cmd)
            return Stopping(**FAILED_OPENING)
        return FakeProcess(text=kwargs.get('text', False), **answer(cmd))

    monkeypatch.setattr(subprocess, 'Popen', popen)

    campaign = box.run(box.create(), lines=['T2'])

    assert len(started) == 1 and box.slept == []
    assert line(campaign, 'T2')['status'] == 'interrupted'


def test_a_tcp_test_lost_while_opening_is_tried_again(box, fake_popen):
    fake_popen(failing(1, lambda cmd: cmd[0] == 'iperf3' and '-u' not in cmd
                       and '--version' not in cmd))

    campaign = box.run(box.create(), lines=['T2'])

    tests = campaign['tcp']['tests']
    assert [t['opening_attempts'] for t in tests] == [2, 1, 1, 1]


def test_the_retries_never_ask_for_more_than_the_step(box, fake_popen):
    commands = fake_popen(failing(2, is_upload_step))

    box.run(box.create(), lines=['T2'])

    retried = [cmd for cmd in commands if is_upload_step(cmd)]
    assert retried[0] == retried[1] == retried[2]


@needs_node
@pytest.mark.parametrize('key', [
    'qualif.reason_not_measured', 'qualif.gap_steps', 'qualif.event_step_not_measured',
    'srv.qualif_no_step_measured', 'srv.qualif_target_lost',
])
def test_the_new_codes_have_a_text(key):
    french, english = translations([key])

    assert key in french and key in english


def test_even_the_probe_is_given_time_to_say_why_it_could_not_open():
    given = line_run.PROBE.duration + measures.TIMEOUT_MARGIN_SECONDS

    assert given >= opening.LOST_OPENING_SECONDS + 10


def test_the_fixture_stays_the_one_of_iperf3():
    assert 'test_start' in json.loads(read_fixture('udp_upload.json'))['start']
