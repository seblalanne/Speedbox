# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""What the tests in progress share: Socket.IO, their registry, the throughput lock."""
import threading
from contextlib import contextmanager
from functools import wraps

from flask import request
from flask_socketio import SocketIO, emit

from core import settings
from core.jobs import JobRegistry
from qualification import preflight
from qualification.runner import Env as QualificationEnv
from qualification.runner import Runner as QualificationRunner
from qualification.store import Store as CampaignStore
from quicktest.broadcast import QuickTestBroadcast
from storage import results_store

# Bound to the application by app.py. Default origin rule (same origin): follows whatever
# IP or name is used to reach the box.
socketio = SocketIO()
jobs = JobRegistry()
# Tests asked for while a stopped one ends: a Stop or a lost page gives them up.
waiting_starts = JobRegistry()
# Network changes under way: no QuickTest starts meanwhile, it would measure nothing good.
network_changes = JobRegistry()
# A single throughput test at a time: two would share the link and falsify both.
throughput_lock = threading.Lock()
THROUGHPUT_TESTS = ('iperf3', 'quicktest')
# How long a new test waits for a stopped one to end: its process, then its last pause.
STOP_WAIT_SECONDS = 10
# Ping, MTR, traceroute and DNS asked by all the pages together.
MAX_CONCURRENT_DIAGNOSTICS = 8
diagnostic_slots = threading.BoundedSemaphore(MAX_CONCURRENT_DIAGNOSTICS)
DIAGNOSTIC_TOOLS = ('ping', 'mtr')
# What stops with the page that started it. A QuickTest lasts 24 minutes: it goes on, and
# any page may follow or stop it.
PAGE_BOUND_TESTS = ('iperf3',) + DIAGNOSTIC_TOOLS
quicktest_live = QuickTestBroadcast(lambda name, payload: socketio.emit(name, payload))
# One campaign at a time; it shares the test registry and the throughput lock.
qualification_runner = QualificationRunner(QualificationEnv(
    jobs=jobs, lock=throughput_lock, store=CampaignStore(lambda: settings.RESULTS_DIR),
    emit=lambda event, payload: socketio.emit(event, payload),
    sleep=lambda seconds: socketio.sleep(seconds),
    spawn=lambda target, *args: socketio.start_background_task(target, *args),
    resolve=preflight.resolve_ipv4, config_dir=lambda: settings.CONFIG_DIR))


@contextmanager
def diagnostic_slot():
    """True when one more diagnostic may run; its place is freed on the way out."""
    free = diagnostic_slots.acquire(blocking=False)
    try:
        yield free
    finally:
        if free:
            diagnostic_slots.release()


def save_result(test_type, data, test_name=''):
    """Store a result; return (file name, record with its date and type)."""
    return results_store.save(settings.RESULTS_DIR, test_type, data, test_name)


def wait_for_stopping_test(kind):
    """A test just stopped still holds the lock while it ends: let it, then go on.

    False when the test asked for was given up while waiting.
    """
    pending = waiting_starts.add(request.sid, kind)
    try:
        if jobs.stopping(THROUGHPUT_TESTS) and throughput_lock.acquire(timeout=STOP_WAIT_SECONDS):
            throughput_lock.release()
    finally:
        waiting_starts.remove(pending)
    return not pending.stopped


def acquire_throughput_test(error_event):
    """Take the throughput lock, or tell the browser that a test is already running."""
    if not wait_for_stopping_test(error_event.removesuffix('_error')):
        return False
    if throughput_lock.acquire(blocking=False):
        return True
    emit(error_event, {'message_key': 'srv.test_busy'})
    return False


def on_object_event(event, refuse):
    """`socketio.on` for a handler that needs an object; `refuse` answers anything else."""
    def register(handler):
        @socketio.on(event)
        @wraps(handler)
        def checked(data=None, *_ignored):
            if not isinstance(data, dict):
                refuse({'message_key': 'srv.invalid_request'})
                return None
            return handler(data)

        return checked

    return register


@socketio.on('disconnect')
def handle_disconnect(*_reason):
    waiting_starts.stop(request.sid)
    jobs.stop(request.sid, PAGE_BOUND_TESTS)
