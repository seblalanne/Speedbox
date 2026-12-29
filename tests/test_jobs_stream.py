"""Reading a process line by line while still counting its seconds."""
import io
import subprocess

import pytest
from conftest import FakeProcess

from core.jobs import Job, launch_streaming, stream_with_progress


class SlowExit(FakeProcess):
    """Process whose output is closed `ticks` seconds before it ends."""

    def __init__(self, ticks, **output):
        super().__init__(text=False, **output)
        self.ticks = ticks
        self.killed = False

    def wait(self, timeout=None):
        if self.ticks and not self.killed:
            self.ticks -= 1
            raise subprocess.TimeoutExpired('slow', timeout)
        return self.returncode

    def kill(self):
        self.killed = True


def follow(process, timeout=10):
    seen = []
    output = stream_with_progress(
        process, timeout, lambda elapsed: seen.append(('tick', elapsed)),
        lambda line: seen.append(('line', line)))
    return seen, output


def test_lines_are_delivered_in_order_and_the_output_is_whole():
    seen, (stdout, stderr) = follow(SlowExit(0, stdout='a\nb\n', stderr='warn\n'))

    assert seen == [('line', 'a\n'), ('line', 'b\n')]
    assert (stdout, stderr) == ('a\nb\n', 'warn\n')


def test_each_second_is_counted_until_the_process_ends():
    seen, _ = follow(SlowExit(3, stdout='a\n'))

    assert [event for event in seen if event[0] == 'tick'] == [
        ('tick', 1), ('tick', 2), ('tick', 3)]


def test_a_process_that_never_ends_is_killed():
    process = SlowExit(100, stdout='a\n')

    with pytest.raises(subprocess.TimeoutExpired):
        follow(process, timeout=3)

    assert process.killed


def test_real_time_passes_while_the_output_is_open(monkeypatch):
    class Silent(io.RawIOBase):
        """Output that stays open, with nothing to read, for a little more than a tick."""

        def readline(self, size=-1):
            import time
            time.sleep(0.05)
            return b''

    monkeypatch.setattr('core.jobs.TICK_SECONDS', 0.01)
    process = SlowExit(0)
    process.stdout = Silent()

    seen, _ = follow(process, timeout=1)

    assert seen and seen[0] == ('tick', 1)


def test_the_job_holds_the_process_and_gives_its_code(monkeypatch):
    process = SlowExit(0, stdout='a\n', returncode=1)
    monkeypatch.setattr(subprocess, 'Popen', lambda cmd, **kwargs: process)
    job = Job('sid', 'quicktest')

    result = launch_streaming(job, ['x'], 5, lambda elapsed: None, lambda line: None)

    assert job.process is process and result == ('a\n', '', 1)
