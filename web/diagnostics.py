# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Ping, traceroute, MTR and DNS, from the page and from the REST API."""
import json
import subprocess
from functools import wraps

from flask import Blueprint, jsonify, request
from flask_socketio import emit

from core.jobs import launch, stop_process
from core.validation import clamp_int, parse_host
from measure import hop_lookup
from measure.mtr_tools import mtr_command, mtr_timeout, parse_mtr_report
from measure.ping_tools import parse_ping_summary
from web import runtime
from web.http import json_body, refusal
from web.runtime import (
    DIAGNOSTIC_TOOLS,
    diagnostic_slot,
    jobs,
    on_object_event,
    save_result,
    socketio,
)

blueprint = Blueprint('diagnostics', __name__)
DEFAULT_PING_COUNT = 4
MAX_PING_COUNT = 50


def limited_diagnostic(view):
    @wraps(view)
    def limited(*args, **kwargs):
        with diagnostic_slot() as free:
            if not free:
                return jsonify(success=False, message_key='srv.diag_busy'), 429
            return view(*args, **kwargs)

    return limited


def nslookup_command(target, server):
    """nslookup command line, or None when the target or the DNS server is refused."""
    host = parse_host(target)
    resolver = parse_host(server) if server else None
    if host is None or (server and resolver is None):
        return None
    return ['nslookup', host] + ([resolver] if resolver else [])


@blueprint.route('/api/ping', methods=['POST'])
@limited_diagnostic
def api_ping():
    data = json_body()
    if not data.get('target'):
        return refusal('srv.target_required')
    target = parse_host(data['target'])
    if target is None:
        return refusal('srv.invalid_target')
    count = clamp_int(data.get('count'), DEFAULT_PING_COUNT, 1, MAX_PING_COUNT)
    try:
        result = subprocess.run(
            ['ping', '-c', str(count), '-W', '2', target],
            capture_output=True, text=True, timeout=30
        )
        return jsonify({
            'success': result.returncode == 0,
            'output': result.stdout,
            'error': result.stderr
        })
    except subprocess.TimeoutExpired:
        return jsonify({'success': False, 'message_key': 'srv.timeout'}), 504


@blueprint.route('/api/traceroute', methods=['POST'])
@limited_diagnostic
def api_traceroute():
    data = json_body()
    if not data.get('target'):
        return refusal('srv.target_required')
    target = parse_host(data['target'])
    if target is None:
        return refusal('srv.invalid_target')
    try:
        result = subprocess.run(
            ['traceroute', '-m', '15', '-w', '2', target],
            capture_output=True, text=True, timeout=60
        )
        return jsonify({'success': True, 'output': result.stdout})
    except subprocess.TimeoutExpired:
        return jsonify({'success': False, 'message_key': 'srv.timeout'}), 504


@blueprint.route('/api/dns', methods=['POST'])
@limited_diagnostic
def api_dns():
    data = json_body()
    if not data.get('target'):
        return refusal('srv.target_required')
    cmd = nslookup_command(data['target'], data.get('dns_server'))
    if cmd is None:
        return refusal('srv.invalid_target')
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return jsonify({'success': result.returncode == 0, 'output': result.stdout + result.stderr})
    except Exception:
        return jsonify({'success': False, 'message_key': 'srv.dns_error'}), 500


def diag_error(tool, **message):
    emit('diag_error', {'tool': tool, **message})


def campaign_running(tool):
    """Tell the browser when a campaign forbids this diagnostic."""
    if runtime.qualification_runner.running_id() is None:
        return False
    diag_error(tool, message_key='srv.campaign_running')
    return True


def on_diagnostic(tool):
    """`socketio.on` for `run_<tool>`: data checked, and one of the diagnostic places taken."""
    def register(handler):
        @wraps(handler)
        def limited(data):
            with diagnostic_slot() as free:
                if not free:
                    diag_error(tool, message_key='srv.diag_busy')
                    return
                handler(data)

        return on_object_event(f'run_{tool}', lambda why: diag_error(tool, **why))(limited)

    return register


def stream_ping(job, host, count):
    process = subprocess.Popen(
        ['ping', '-c', str(count), '-W', '2', host],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1
    )
    job.attach(process)
    full_output = ''
    while True:
        line = process.stdout.readline()
        if not line:
            break
        full_output += line
        emit('ping_output', {'line': line.rstrip()})
        socketio.sleep(0.01)
    process.wait()
    if job.stopped:
        return
    # Sauvegarder le resultat
    stats = parse_ping_summary(full_output)
    if stats:
        save_result('ping', {**stats, 'target': host, 'count': count})
    emit('ping_complete', {})


@on_diagnostic('ping')
def handle_ping(data):
    if campaign_running('ping'):
        return
    host = parse_host(data.get('host', ''))
    if not host:
        diag_error('ping', message_key='srv.invalid_target')
        return
    count = clamp_int(data.get('count'), DEFAULT_PING_COUNT, 1, MAX_PING_COUNT)
    job = jobs.add(request.sid, 'ping')
    try:
        stream_ping(job, host, count)
    except Exception as e:
        if not job.stopped:
            diag_error('ping', message=str(e))
    finally:
        stop_process(job.process)
        jobs.remove(job)


def trace_route(job, host, cycles, maxhops):
    def progress(elapsed):
        emit('mtr_progress', {'cycle': min(elapsed, cycles), 'total': cycles})

    stdout, stderr, code = launch(job, mtr_command(host, cycles, maxhops), mtr_timeout(cycles),
                                  progress, text=True)
    if job.stopped:
        return
    if code != 0:
        diag_error('mtr', message=stderr or 'MTR error')
        return
    result_data = parse_mtr_report(stdout, cycles)
    result_data = {**result_data, 'hubs': hop_lookup.with_owners(result_data['hubs'])}
    # Stopped while the owners were awaited: nothing is to be kept.
    if job.stopped:
        return
    emit('mtr_result', result_data)
    save_result('mtr', result_data)


@on_diagnostic('mtr')
def handle_mtr(data):
    if campaign_running('mtr'):
        return
    host = parse_host(data.get('host', ''))
    if not host:
        diag_error('mtr', message_key='srv.invalid_target')
        return
    cycles = clamp_int(data.get('cycles'), 10, 1, 100)
    maxhops = clamp_int(data.get('maxhops'), 20, 5, 50)

    emit('mtr_started', {'message': f'MTR > {host} ({cycles} cycles, max {maxhops} hops)...'})

    job = jobs.add(request.sid, 'mtr')
    try:
        trace_route(job, host, cycles, maxhops)
    except subprocess.TimeoutExpired:
        if not job.stopped:
            diag_error('mtr', message_key='srv.mtr_timeout')
    except json.JSONDecodeError:
        if not job.stopped:
            diag_error('mtr', message_key='srv.mtr_parse_error')
    except Exception as e:
        if not job.stopped:
            diag_error('mtr', message=str(e))
    finally:
        stop_process(job.process)
        jobs.remove(job)


@on_diagnostic('dns')
def handle_dns(data):
    cmd = nslookup_command(data.get('host', ''), data.get('server'))
    if cmd is None:
        diag_error('dns', message_key='srv.invalid_target')
        return
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        emit('dns_result', {'output': result.stdout + result.stderr})
    except subprocess.TimeoutExpired:
        diag_error('dns', message_key='srv.dns_timeout')
    except Exception as e:
        diag_error('dns', message=str(e))


@socketio.on('stop_diagnostic')
def handle_stop_diagnostic(data=None, *_ignored):
    tool = data.get('tool') if isinstance(data, dict) else None
    for name in (tool,) if tool in DIAGNOSTIC_TOOLS else DIAGNOSTIC_TOOLS:
        jobs.stop(request.sid, (name,))
        emit('diag_stopped', {'tool': name, 'message_key': 'srv.stopped_by_user'})
