# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""One UDP step, one MTR or one TCP test: command, raw output, normalised result."""
import subprocess
import time
from dataclasses import dataclass
from functools import partial

from core.jobs import Job, launch, launch_streaming, stream_with_progress
from measure import iperf_stream, mtr_follow
from measure.iperf_ports import is_port_unavailable, try_ports
from measure.iperf_tools import (
    build_quicktest_command,
    decode_output,
    judge_udp_step,
    out_of_order,
    rate_label,
    summarize_quicktest_end,
)
from measure.mtr_tools import mtr_timeout
from measure.server_report import parse_client_intervals, parse_server_intervals
from qualification import opening, plan
from storage import results_store

TIMEOUT_MARGIN_SECONDS = opening.LOST_OPENING_SECONDS + 15
MTR_TELL_SECONDS = 1
_UDP_RECEIVER_FIELDS = ('received_mbps', 'jitter_ms', 'lost_packets', 'total_packets',
                        'lost_percent')


class MeasureError(Exception):
    """A command answered with an error that another port would not solve."""


class OpeningFailed(MeasureError):
    """The test could not be opened, however often it was tried: nothing was emitted."""

    def __init__(self, error, attempts, used):
        super().__init__(error)
        self.attempts, self.used = attempts, used


def stamp():
    return results_store.utc_now().strftime('%Y%m%dT%H%M%SZ')


def now():
    return results_store.utc_now().isoformat()


@dataclass(frozen=True)
class Recorder:
    """Who runs the commands of a line, and where their outputs go."""
    job: Job
    stem: str
    write: object
    sleep: object = time.sleep
    # Told the rate of each second, when iperf3 can stream it.
    on_interval: object = None

    def pause(self, seconds):
        """Wait, second by second; a stop ends the wait."""
        for _ in range(seconds):
            if self.job.stopped:
                return
            self.sleep(1)

    def save(self, label, content, extension):
        return self.write(f'{self.stem}_{label}_{stamp()}.{extension}', content)


def run_command(recorder, label, extension, cmd, timeout, on_tick):
    """(stdout, stderr, return code, raw file) of a command; the outputs are kept."""
    if cmd[0] == 'iperf3' and recorder.on_interval and iperf_stream.supported():
        stdout, stderr, code = _streamed(recorder, cmd, timeout, on_tick)
    else:
        stdout, stderr, code = launch(recorder.job, cmd, timeout, on_tick, text=True)
    raw_file = recorder.save(label, stdout, extension)
    if stderr.strip():
        recorder.save(f'{label}-stderr', stderr, 'txt')
    return stdout, stderr, code, raw_file


def _streamed(recorder, cmd, timeout, on_tick):
    """Run iperf3 telling each second; its output is returned as `-J` would print it."""
    def on_line(line):
        value = iperf_stream.live_from_line(line)
        if value is not None and not recorder.job.stopped:
            recorder.on_interval(value)

    streaming = [*(arg for arg in cmd if arg != '-J'), iperf_stream.STREAM_OPTION, '--forceflush']
    stdout, stderr, code = launch_streaming(recorder.job, streaming, timeout, on_tick, on_line)
    return iperf_stream.as_document(stdout), stderr, code


def udp_command(ip, port, kbps, duration, direction='upload'):
    step = {'protocol': 'udp', 'bitrate': f'{kbps}K', 'duration': duration, 'streams': 1,
            'direction': direction}
    return [*build_quicktest_command(ip, port, step), '-i', '1']


def tcp_command(ip, port, base_mbps, sessions, direction='upload'):
    """The total asked by all sessions together stays at the base rate."""
    step = {'protocol': 'tcp', 'bitrate': f'{base_mbps * 1000 // sessions}K',
            'duration': plan.TCP_SECONDS, 'streams': sessions, 'direction': direction}
    return build_quicktest_command(ip, port, step)


def _run_once(recorder, label, command_of, duration, on_tick, has_range, port):
    """(report and raw file, error, opening lost, raw file) of one run."""
    if recorder.job.stopped:
        return None, None, None, None
    stdout, stderr, code, raw_file = run_command(
        recorder, label, 'json', command_of(port), duration + TIMEOUT_MARGIN_SECONDS, on_tick)
    if recorder.job.stopped:
        return None, None, None, None
    report, error = decode_output(stdout, stderr, code, 'iperf3: invalid JSON output',
                                  'iperf3 error')
    if error is None:
        return (report, raw_file), None, None, raw_file
    lost = raw_file if opening.is_opening_failure(stdout, error, has_range) else None
    return None, error, lost, raw_file


def _attempt(run_once, pause, failed, busy, has_range, port):
    """Run on `port`, again while its opening is lost: (report and raw file, error).

    `failed` holds the raw files of the lost openings of this test, whatever the port.
    """
    while True:
        result, error, lost, raw_file = run_once(port)
        # With a single port, "busy" right after a lost opening is that run still open.
        if lost is None and failed and not has_range and error \
                and is_port_unavailable(error, has_range):
            lost = raw_file
        if lost is None:
            return result, error
        failed.append(lost)
        if len(failed) >= opening.ATTEMPTS:
            used = {'port': port, 'busy_ports': list(busy), 'raw_file': lost}
            raise OpeningFailed(error, len(failed), used)
        pause(opening.PAUSE_SECONDS)


def _iperf(recorder, label, command_of, ports, duration, on_tick):
    """Run on the first free port; None once stopped. Raises PortsUnavailable."""
    failed, busy = [], []
    has_range = ports.first != ports.last
    run_once = partial(_run_once, recorder, label, command_of, duration, on_tick, has_range)
    attempt = partial(_attempt, run_once, recorder.pause, failed, busy, has_range)
    outcome = try_ports(ports, attempt, lambda: recorder.job.stopped,
                        lambda refused, following: busy.append(refused))
    if outcome is None or recorder.job.stopped:
        return None
    port, result, error = outcome
    if error is not None:
        raise MeasureError(error)
    report, raw_file = result
    return report, {'port': port, 'busy_ports': busy, 'raw_file': raw_file,
                    'opening_attempts': len(failed) + 1}


def _suffix(direction):
    """Raw files of the upload keep their historical names."""
    return '-down' if direction == 'download' else ''


def _udp_figures(report, direction):
    """Figures of the step; what only the receiver knows is None when it did not answer."""
    end = report.get('end', {})
    summary = summarize_quicktest_end(end, 'udp', direction, report)
    figures = {name: summary[name] for name in _UDP_RECEIVER_FIELDS}
    if 'sum_received' not in end or 'lost_packets' not in end.get('sum', {}):
        figures = dict.fromkeys(_UDP_RECEIVER_FIELDS)
    return {'sent_mbps': summary['sent_mbps'], **figures,
            'out_of_order': out_of_order(report, direction).get('out_of_order')}


def _judgement(figures, report, requested_bps, direction):
    reasons = []
    judged = judge_udp_step(figures, report, requested_bps, direction)
    is_exceeded = judged.get('rate_exceeded', False)
    is_under = judged.get('under_emitted', judged['inconclusive'])
    if is_under and figures['sent_mbps'] is not None:
        # Whoever emits is the limit: the box upwards, the server downwards.
        reasons.append('server_limited' if direction == 'download' else 'machine_limited')
    if figures['received_mbps'] is None or figures['sent_mbps'] is None:
        reasons.append('no_receiver_report')
    peak = {}
    if is_exceeded:
        is_received = judged['peak_source'] == 'received'
        reasons.append('received_above_rate' if is_received else 'rate_exceeded')
        peak = {'peak_mbps': judged['peak_mbps']}
    return {'inconclusive': bool(reasons), 'inconclusive_reasons': reasons, **peak}


def _step_header(step, direction, started):
    return {'direction': direction, 'percent': step.percent,
            'requested_mbps': step.kbps / 1000, 'duration': step.duration,
            'payload_bytes': plan.PAYLOAD_BYTES, 'started_at': started, 'ended_at': now()}


def unmeasured_step(step, direction, started, failure):
    """A step that never opened: its figures are unknown, never 0."""
    figures = dict.fromkeys(('sent_mbps', *_UDP_RECEIVER_FIELDS, 'out_of_order', 'per_second'))
    return {**_step_header(step, direction, started), **failure.used, **figures,
            'opening_attempts': failure.attempts, 'inconclusive': True,
            'inconclusive_reasons': ['not_measured'], 'error': str(failure)}


def udp_step(recorder, ip, ports, step, on_tick, direction='upload'):
    """Result of one ramp step, or None once stopped."""
    started = now()
    command_of = partial(udp_command, ip, kbps=step.kbps, duration=step.duration,
                         direction=direction)
    label = rate_label(step.kbps) + _suffix(direction)
    outcome = _iperf(recorder, label, command_of, ports, step.duration, on_tick)
    if outcome is None:
        return None
    report, used = outcome
    figures = _udp_figures(report, direction)
    # The losses are counted by the receiver: the box itself on the way down.
    intervals = (parse_client_intervals if direction == 'download'
                 else parse_server_intervals)(report)
    return {
        **_step_header(step, direction, started), **used, **figures,
        **_judgement(figures, report, step.kbps * 1000, direction), 'per_second': intervals,
    }


def tcp_test(recorder, ip, ports, base_mbps, sessions, on_tick, direction='upload'):
    """Result of one TCP test, or None once stopped."""
    started = now()
    command_of = partial(tcp_command, ip, base_mbps=base_mbps, sessions=sessions,
                         direction=direction)
    label = f'tcp-x{sessions}{_suffix(direction)}'
    outcome = _iperf(recorder, label, command_of, ports, plan.TCP_SECONDS, on_tick)
    if outcome is None:
        return None
    report, used = outcome
    summary = summarize_quicktest_end(report.get('end', {}), 'tcp', direction)
    return {'direction': direction, 'sessions': sessions, 'duration': plan.TCP_SECONDS,
            'started_at': started, 'ended_at': now(), **used,
            **{name: summary[name] for name in ('sent_mbps', 'received_mbps', 'retransmits')}}


@dataclass(frozen=True)
class Trace:
    """An MTR already started."""
    process: object
    started_at: str
    follower: object
    host: str


def start_mtr(job, ip, cycles, emit=None):
    """Start MTR at once; `finish_mtr` waits for it, possibly from another greenlet.

    `emit(message)` is told about once a second where the trace is.
    """
    cmd = mtr_follow.raw_command(ip, cycles, max_hops=plan.MTR_MAX_HOPS,
                                    interval=plan.MTR_INTERVAL_SECONDS)
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    job.attach(process)
    tell = (lambda name, message: emit(message)) if emit else (lambda name, message: None)
    follower = mtr_follow.Follower(job, tell, 1, cycles, max_hops=plan.MTR_MAX_HOPS,
                                      min_interval=MTR_TELL_SECONDS)
    return Trace(process, now(), follower, ip)


def finish_mtr(recorder, trace, label, cycles, on_tick=lambda elapsed: None):
    """Report of a started MTR; holds `error` instead of hops when it failed."""
    timeout = mtr_timeout(cycles, plan.MTR_INTERVAL_SECONDS)
    try:
        stdout, stderr = stream_with_progress(trace.process, timeout, on_tick,
                                              trace.follower.read)
    except subprocess.TimeoutExpired:
        trace.follower.conclude({'error': 'timeout'})
        return {'error': 'timeout', 'started_at': trace.started_at, 'ended_at': now()}
    raw_file = recorder.save(label, stdout, 'txt')
    report = trace.follower.report(trace.host, stderr, trace.process.returncode)
    trace.follower.conclude(report)
    return {**report, 'started_at': trace.started_at, 'ended_at': now(), 'raw_file': raw_file}
