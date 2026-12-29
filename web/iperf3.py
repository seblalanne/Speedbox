# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""The manual iperf3 test."""
import os
import subprocess
from functools import partial

from flask import request
from flask_socketio import emit

from core import settings
from core.jobs import stop_process
from core.validation import (
    DEFAULT_IPERF_PORT,
    DIRECTIONS,
    MAX_BITRATE_MBPS,
    MAX_DURATION_SECONDS,
    MAX_THREADS,
    PROTOCOLS,
    ValidationError,
    parse_bandwidth,
    parse_host,
    parse_int,
    parse_port_range,
)
from measure import link_info
from measure.iperf_ports import PortsUnavailable, try_ports
from measure.iperf_tools import (
    MAX_TOTAL_BPS,
    build_manual_command,
    decode_output,
    extract_raw,
    judge_udp_rate,
    out_of_order,
    summarize_manual_end,
    summarize_manual_interval,
    summarize_reverse_interval,
    total_requested_bps,
)
from storage import public_servers
from web.runtime import (
    acquire_throughput_test,
    jobs,
    on_object_event,
    save_result,
    socketio,
    throughput_lock,
    waiting_starts,
)


def parse_iperf3_request(data):
    """Validated values of a manual test request; raises ValidationError."""
    if not data.get('server'):
        raise ValidationError('srv.server_required')
    server = parse_host(data['server'])
    if server is None:
        raise ValidationError('srv.invalid_target')
    options = {
        'ports': parse_port_range(data.get('port', DEFAULT_IPERF_PORT)),
        'duration': parse_int(data.get('duration', 10), 1, MAX_DURATION_SECONDS),
        'threads': parse_int(data.get('threads', 1), 1, MAX_THREADS),
        'bandwidth': parse_bandwidth(data.get('bandwidth', '0')),
        'direction': data.get('direction', 'upload'),
        'protocol': data.get('protocol', 'tcp'),
    }
    if (None in options.values() or options['direction'] not in DIRECTIONS
            or options['protocol'] not in PROTOCOLS):
        raise ValidationError('srv.invalid_option')
    refuse_excessive_rate(total_requested_bps(options['bandwidth'], options['threads']))
    return {'server': server, **options}


def refuse_excessive_rate(total_bps):
    if total_bps > MAX_TOTAL_BPS:
        raise ValidationError('srv.bitrate_too_high', total=round(total_bps / 1_000_000, 2),
                              max=MAX_BITRATE_MBPS)


def replay_intervals(job, intervals, protocol):
    for interval in intervals:
        reverse = summarize_reverse_interval(interval, protocol)
        for values in (summarize_manual_interval(interval, protocol), reverse):
            if job.stopped:
                return
            if values is not None:
                emit('iperf3_interval', values)
        # The link is still held: only let the other pages be served.
        socketio.sleep(0)


def manual_result(options, report, test_name, link_alert):
    direction, protocol = options['direction'], options['protocol']
    summary = summarize_manual_end(report.get('end', {}), protocol, direction, report)
    requested = total_requested_bps(options['bandwidth'], options['threads'])
    return {
        **{key: options[key] for key in ('server', 'port', 'duration', 'direction', 'protocol')},
        **summary,
        **(judge_udp_rate(summary, requested) if protocol == 'udp' else {}),
        **({'link_alert': link_alert} if link_alert else {}),
        **(out_of_order(report, direction) if protocol == 'udp' else {}),
        'test_name': test_name,
    }


def run_iperf3_on(job, options, port):
    """One manual run on `port`: (report, error), both None once cancelled."""
    cmd = build_manual_command(options['server'], port, options['duration'],
                               options['direction'], options['bandwidth'],
                               options['threads'], options['protocol'])
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    job.attach(process)
    stdout, stderr = process.communicate(timeout=options['duration'] + 30)
    if job.cancelled:
        return None, None
    return decode_output(stdout, stderr, process.returncode,
                         'iperf3: invalid JSON output', 'iperf3 error')


def announce_port_retry(failed_port, port):
    emit('iperf3_port_retry', {'message_key': 'srv.port_retry',
                               'failed_port': failed_port, 'port': port})


def run_manual_test(job, options, test_name):
    """Run iperf3, save, then replay the intervals; only Stop discards the result."""
    ports = public_servers.widen(settings.PUBLIC_SERVERS_FILE, options['server'], options['ports'])
    outcome = try_ports(ports, partial(run_iperf3_on, job, options),
                        lambda: job.stopped, announce_port_retry)
    if outcome is None or job.cancelled:
        return
    port, report, error = outcome
    if error is not None:
        if not job.stopped:
            emit('iperf3_error', {'message': error})
        return
    result = manual_result({**options, 'port': port}, report, test_name,
                           link_info.detect_alert())
    filename, record = save_result('iperf3', {**result, 'iperf3': extract_raw(report)},
                                   test_name)
    replay_intervals(job, report.get('intervals', []), options['protocol'])
    if job.cancelled:
        os.remove(os.path.join(settings.RESULTS_DIR, filename))
    if job.stopped:
        return
    emit('iperf3_complete', {'data': {k: v for k, v in record.items() if k != 'iperf3'}})


@on_object_event('start_iperf3', lambda why: emit('iperf3_error', why))
def handle_iperf3(data):
    try:
        options = parse_iperf3_request(data)
    except ValidationError as e:
        emit('iperf3_error', {'message_key': e.message_key, **e.params})
        return
    if not acquire_throughput_test('iperf3_error'):
        return
    job = jobs.add(request.sid, 'iperf3')
    try:
        direction, protocol = options['direction'], options['protocol']
        emit('iperf3_started', {'message_key': 'srv.test_started', 'direction': direction,
                                'protocol': protocol, 'server': options['server'],
                                'message': f'Test {direction} {protocol} > {options["server"]}...'})
        run_manual_test(job, options, str(data.get('test_name', '')).strip())
    except subprocess.TimeoutExpired:
        if not job.stopped:
            emit('iperf3_error', {'message_key': 'srv.test_timeout'})
    except PortsUnavailable as e:
        if not job.stopped:
            emit('iperf3_error', {'message_key': e.message_key, 'ports': e.ports})
    except Exception as e:
        if not job.stopped:
            emit('iperf3_error', {'message': str(e)})
    finally:
        stop_process(job.process)
        jobs.remove(job)
        throughput_lock.release()


@socketio.on('stop_iperf3')
def handle_stop(*_ignored):
    waiting_starts.stop(request.sid, ('iperf3',))
    jobs.stop(request.sid, ('iperf3',), cancel=True)
    emit('iperf3_stopped', {'message_key': 'srv.stopped_by_user'})
