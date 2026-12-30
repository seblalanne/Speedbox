# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""The QuickTest, followed by every open page."""
import logging
from functools import partial

from flask import request
from flask_socketio import emit

from core import settings
from core.jobs import stop_process
from core.validation import (
    MAX_BITRATE_MBPS,
    parse_bitrate_mbps,
    parse_host,
    parse_server_ports,
)
from measure import link_info
from quicktest import sequence
from storage import public_servers, results_store, server_store
from web import servers as saved
from web.runtime import (
    acquire_throughput_test,
    jobs,
    network_changes,
    on_object_event,
    quicktest_live,
    socketio,
    throughput_lock,
    wait_for_stopping_test,
    waiting_starts,
)

_log = logging.getLogger(__name__)


def quicktest_refusal(servers, target_bitrate):
    """Error message of the first refused value, or None."""
    if target_bitrate is None:
        return {'message_key': 'srv.invalid_option'}
    if target_bitrate > MAX_BITRATE_MBPS:
        return {'message_key': 'srv.bitrate_too_high', 'total': target_bitrate,
                'max': MAX_BITRATE_MBPS}
    for server in servers:
        if parse_host(server.get('host')) is None or parse_server_ports(server) is None:
            return {'message_key': 'srv.invalid_target'}
    return None


@on_object_event('start_quicktest', lambda why: emit('quicktest_error', why))
def handle_quicktest(data):
    test_name = str(data.get('test_name', 'QuickTest'))
    target_bitrate = parse_bitrate_mbps(data.get('target_bitrate', 100))
    if not wait_for_stopping_test('quicktest'):
        return
    if quicktest_live.running:
        emit('quicktest_error', {'message_key': 'srv.quicktest_running'})
        return

    # Limiter a 3 favoris max
    try:
        saved_servers = saved.load_servers()
    except server_store.ServerListError as error:
        _log.error('saved servers: %s', error)
        emit('quicktest_error', {'message_key': 'srv.server_list_unreadable'})
        return
    fav_servers = [s for s in saved_servers if s.get('favorite', False)][:3]
    if not fav_servers:
        emit('quicktest_error', {'message_key': 'srv.no_favorites'})
        return

    # Les entrees enregistrees avant la validation sont aussi controlees
    error = quicktest_refusal(fav_servers, target_bitrate)
    if error:
        emit('quicktest_error', error)
        return
    if not acquire_throughput_test('quicktest_error'):
        return
    # Looked at last: nothing may yield between this and `begin`, or a change could slip in.
    if network_changes.has_active():
        throughput_lock.release()
        emit('quicktest_error', {'message_key': 'srv.network_change_running'})
        return
    job = jobs.add(request.sid, 'quicktest')
    quicktest_live.begin()
    completed = False
    try:
        completed = run_quicktest(job, test_name, fav_servers, target_bitrate)
    finally:
        stop_process(job.process)
        jobs.remove(job)
        # A user stop has already been announced; anything else that ends here must be.
        if not completed and not job.cancelled:
            quicktest_live.emit('quicktest_stopped', {})
        quicktest_live.end()
        # Last: a test waiting for this one must find it entirely over.
        throughput_lock.release()


def run_quicktest(job, test_name, servers, target_bitrate):
    """Run the sequence, telling every browser; True when it reached its end."""
    ranged = [public_servers.with_range(settings.PUBLIC_SERVERS_FILE, s) for s in servers]
    steps = sequence.build_steps(ranged, target_bitrate)
    quicktest_live.emit('quicktest_started', {
        'total_steps': len(steps), 'test_name': test_name,
        'pause_seconds': sequence.PAUSE_SECONDS, 'plan': sequence.describe_steps(steps)})
    run = sequence.Run(
        test_name=test_name,
        quicktest_id=results_store.utc_now().strftime('%Y%m%d_%H%M%S'),
        job=job, jobs=jobs, results_dir=settings.RESULTS_DIR, total_steps=len(steps),
        emit=quicktest_live.emit, sleep=socketio.sleep, link_alert=link_info.detect_alert())
    if not sequence.run_sequence(run, steps):
        return False
    quicktest_live.emit('quicktest_complete',
                        {'test_name': test_name, 'total_steps': len(steps)})
    return True


@socketio.on('quicktest_sync')
def handle_quicktest_sync(*_ignored):
    """A page that just connected asks what is running."""
    # A stopped test is over for the page, even while it is still ending here.
    stopped = jobs.stopping(('quicktest',))
    emit('quicktest_state',
         {'running': False, 'events': []} if stopped else quicktest_live.state())


def quicktest_running():
    """A stopped test no longer counts, even while it is still ending."""
    return quicktest_live.running and not jobs.stopping(('quicktest',))


def stop_running_quicktest():
    """Stop the sequence, whoever started it; the jobs that were stopped."""
    waiting_starts.stop_every('quicktest')
    # Announced first: told late, it would close the window of a test launched meanwhile.
    announce = partial(quicktest_live.emit, 'quicktest_stopped', {})
    return jobs.stop_every('quicktest', cancel=True, announce=announce)


@socketio.on('stop_quicktest')
def handle_stop_quicktest(*_ignored):
    if not stop_running_quicktest():
        emit('quicktest_stopped', {})
