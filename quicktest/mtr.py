# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""The MTRs of a QuickTest, at rest and under load, told to the browser as they run."""
import subprocess
from functools import partial

from core.jobs import launch_streaming, stream_with_progress
from measure import loaded_mtr
from measure.mtr_follow import Follower, raw_command
from measure.mtr_tools import mtr_timeout

MTR_CYCLES = 60
# Probes during the 60 s of iperf3 and ends with it: one second for the last replies.
LOADED_MTR_CYCLES = 59
LOADED_MTR_GRACE_SECONDS = 1
# How long a measure that is over waits for its MTR before ending it.
LOADED_MTR_WAIT_SECONDS = 10


class MtrFailed(Exception):
    """The MTR at rest gave no report; the message is what mtr said."""


def _start(command, job):
    """(process, None), or (None, why mtr could not be started)."""
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as error:
        return None, str(error)
    job.attach(process)
    return process, None


def rest_report(run, step_num, host, on_tick):
    """Report of the MTR at rest, or None once stopped. Raises MtrFailed."""
    follower = Follower(run.job, run.emit, step_num, MTR_CYCLES)
    try:
        _, stderr, code = launch_streaming(
            run.job, raw_command(host, MTR_CYCLES), mtr_timeout(MTR_CYCLES), on_tick,
            follower.read)
    except subprocess.TimeoutExpired:
        stderr, code = 'timeout', 1
    if run.job.stopped:
        return None
    report = follower.report(host, stderr, code)
    # Stopped while the last names were awaited: nothing is to be kept.
    if run.job.stopped:
        return None
    report = follower.conclude(report)
    if 'error' in report:
        raise MtrFailed(report['error'])
    return report


def _finish_loaded(follower, host, started):
    """The report of the MTR; `error` instead of hops when it failed, never an exception."""
    process, error = started
    if process is None:
        return {'error': error}
    try:
        _, stderr = stream_with_progress(process, mtr_timeout(LOADED_MTR_CYCLES),
                                         lambda elapsed: None, follower.read)
    except subprocess.TimeoutExpired:
        return {'error': 'timeout'}
    except (OSError, ValueError) as failure:
        return {'error': str(failure)}
    return follower.report(host, stderr, process.returncode)


def traced(run, step_num, step, measure):
    """((report, loaded MTR), error) of `measure`; the MTR ends with a run that fails."""
    host = step['server']['host']
    command = raw_command(host, LOADED_MTR_CYCLES, LOADED_MTR_GRACE_SECONDS)
    follower = Follower(run.job, run.emit, step_num, LOADED_MTR_CYCLES, step.get('rest_avg'))
    kept = []

    def deliver(result, covers, killed):
        # An MTR ended here says nothing of the path: its figures are those of a cut trace.
        kept.append({'error': 'timeout'} if killed else result)

    with loaded_mtr.alongside(
            run.jobs, run.job.sid, 'quicktest', partial(_start, command),
            partial(_finish_loaded, follower, host), deliver,
            wait=LOADED_MTR_WAIT_SECONDS) as watch:
        report, error = measure()
        if report is None or run.job.stopped:
            watch.abandon()
    if report is None:
        return None, error
    return (report, follower.conclude(kept[0] if kept else {'error': 'timeout'})), error
