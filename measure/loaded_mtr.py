# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""An MTR running beside a load, which it never outlives."""
import contextlib
import threading


class Watch:
    """What the body says about its load."""
    abandoned = False

    def abandon(self):
        """The load is not worth keeping: the MTR is stopped without being waited for."""
        self.abandoned = True


@contextlib.contextmanager
def alongside(jobs, sid, kind, start, finish, deliver, wait=None):
    """Run the body while `finish(start(job))` traces the path, under a job of its own.

    `deliver(result, covers=, killed=)`: `covers` says the trace outlasted the body,
    `killed` that it was ended here. A body that raises or abandons ends the trace at
    once; otherwise it is waited for, `wait` seconds at most when given.
    """
    job = jobs.add(sid, kind)
    results, watch, completed = [], Watch(), False
    try:
        trace = start(job)
        collector = threading.Thread(target=lambda: results.append(finish(trace)))
        collector.start()
        try:
            yield watch
            completed = not watch.abandoned
        finally:
            running = collector.is_alive()
            covers, killed = completed and running, running and not completed
            if not completed:
                job.stop()
            collector.join(wait)
            if collector.is_alive():
                killed = True
                job.stop()
                collector.join()
            if results:
                deliver(results[0], covers=covers, killed=killed)
    finally:
        jobs.remove(job)
