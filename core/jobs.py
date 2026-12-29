# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Running tests of the connected browsers: their process, and how to stop it."""
import contextlib
import os
import queue
import signal
import subprocess
import tempfile
import threading
import time

STOP_GRACE_SECONDS = 3
TICK_SECONDS = 1


def stop_process(process):
    """Terminate a process still running; kill it when it does not obey."""
    if process is None or process.poll() is not None:
        return
    try:
        process.terminate()
        process.wait(timeout=STOP_GRACE_SECONDS)
    except (subprocess.TimeoutExpired, OSError):
        process.kill()
        process.wait()


def run_in_group(command, timeout, check=False):
    """`subprocess.run` for a command whose children must not outlive the timeout.

    Only stderr is kept, in a file: a child left running cannot hold the caller on a pipe.
    """
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=errors,
                                   start_new_session=True)

        def told():
            errors.seek(0)
            return errors.read().decode(errors='replace')

        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            raise subprocess.TimeoutExpired(command, timeout, stderr=told()) from None
        if check and code:
            raise subprocess.CalledProcessError(code, command, '', told())
        return subprocess.CompletedProcess(command, code, '', told())


def communicate_with_progress(process, timeout, on_tick):
    """`communicate` that drains the pipes while reporting each elapsed second.

    Kills the process and raises TimeoutExpired after `timeout` seconds.
    """
    for elapsed in range(1, int(timeout / TICK_SECONDS) + 1):
        try:
            return process.communicate(timeout=TICK_SECONDS)
        except subprocess.TimeoutExpired:
            on_tick(elapsed)
    process.kill()
    process.communicate()
    raise subprocess.TimeoutExpired(getattr(process, 'args', 'process'), timeout)


def launch(job, cmd, timeout, on_tick, **options):
    """Run a command on behalf of `job`; return (stdout, stderr, return code)."""
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options)
    job.attach(process)
    stdout, stderr = communicate_with_progress(process, timeout, on_tick)
    return stdout, stderr, process.returncode


def _pump(pipe, deliver):
    """Deliver each line of a pipe, then None once it is closed."""
    try:
        while line := pipe.readline():
            deliver(line.decode(errors='replace'))
    except (OSError, ValueError):
        pass  # the pipe was closed under the reader: there is nothing more to read
    finally:
        deliver(None)


def _reader(pipe, deliver):
    thread = threading.Thread(target=_pump, args=(pipe, deliver), daemon=True)
    thread.start()
    return thread


def _relay(lines, deadline, on_line, received):
    """Pass on the lines that arrive before `deadline`; True once the output is closed."""
    while True:
        try:
            line = lines.get(timeout=max(deadline - time.monotonic(), 0))
        except queue.Empty:
            return False
        if line is None:
            return True
        received.append(line)
        on_line(line)


def _follow(process, timeout, on_tick, on_line, lines, received):
    """Relay the output second by second until the process ends or `timeout` is over."""
    start, closed = time.monotonic(), False
    for elapsed in range(1, int(timeout / TICK_SECONDS) + 1):
        deadline = start + elapsed * TICK_SECONDS
        closed = closed or _relay(lines, deadline, on_line, received)
        if closed:
            try:
                process.wait(timeout=max(deadline - time.monotonic(), 0))
                return
            except subprocess.TimeoutExpired:
                pass
        on_tick(elapsed)
    process.kill()
    process.wait()
    raise subprocess.TimeoutExpired(getattr(process, 'args', 'process'), timeout)


def stream_with_progress(process, timeout, on_tick, on_line):
    """Like `communicate_with_progress`, handing over each line of stdout as it comes.

    `on_line` and `on_tick` are both called by the caller's thread, in order of arrival.
    """
    lines, received, errors = queue.Queue(), [], []
    readers = [_reader(process.stdout, lines.put),
               _reader(process.stderr, lambda line: errors.append(line or ''))]
    _follow(process, timeout, on_tick, on_line, lines, received)
    for reader in readers:
        reader.join(STOP_GRACE_SECONDS)
    return ''.join(received), ''.join(errors)


def launch_streaming(job, cmd, timeout, on_tick, on_line):
    """`launch` for a command whose output is read while it runs."""
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    job.attach(process)
    stdout, stderr = stream_with_progress(process, timeout, on_tick, on_line)
    return stdout, stderr, process.returncode


class Job:
    """One test started by a browser session."""

    def __init__(self, sid, kind):
        self.sid = sid
        self.kind = kind
        self.process = None
        self.stopped = False
        # The user asked to stop: unlike a lost connection, the result is discarded.
        self.cancelled = False

    def attach(self, process):
        self.process = process
        if self.stopped:
            stop_process(process)

    def mark_stopped(self, cancel=False):
        self.cancelled = self.cancelled or cancel
        self.stopped = True

    def stop(self, cancel=False):
        self.mark_stopped(cancel)
        stop_process(self.process)


class JobRegistry:
    def __init__(self):
        self._jobs = []

    def add(self, sid, kind):
        job = Job(sid, kind)
        self._jobs = [*self._jobs, job]
        return job

    def has_active(self):
        return bool(self._jobs)

    def remove(self, job):
        self._jobs = [other for other in self._jobs if other is not job]

    def stopping(self, kinds):
        """True when jobs of these kinds are left, all of them stopped and winding down."""
        jobs = [job for job in self._jobs if job.kind in kinds]
        return bool(jobs) and all(job.stopped for job in jobs)

    def stop_every(self, kind, cancel=False, announce=None):
        """Stop the jobs of a kind, whoever started them.

        `announce` is called once they are all marked, before any process is waited for.
        """
        jobs = [job for job in self._jobs if job.kind == kind]
        if jobs and announce:
            for job in jobs:
                job.mark_stopped(cancel)
            announce()
        for job in jobs:
            job.stop(cancel)
        return jobs

    def stop(self, sid, kinds=None, cancel=False):
        """Stop the jobs of a session, all of them or only the given kinds."""
        jobs = [job for job in self._jobs
                if job.sid == sid and (kinds is None or job.kind in kinds)]
        for job in jobs:
            job.stop(cancel)
        return jobs
