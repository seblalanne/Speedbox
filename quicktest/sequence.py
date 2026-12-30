# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""QuickTest sequence: MTR then UDP and TCP rates towards each favorite server."""
from dataclasses import dataclass
from functools import partial

from core.jobs import Job, JobRegistry, launch, launch_streaming
from core.validation import parse_server_ports
from measure import iperf_stream
from measure.iperf_ports import PortsUnavailable, try_ports
from measure.iperf_tools import (
    build_quicktest_command,
    decode_output,
    extract_raw,
    judge_udp_step,
    out_of_order,
    rate_label,
    summarize_quicktest_end,
    total_requested_bps,
)
from measure.mtr_follow import translatable
from quicktest import mtr, path_comparison
from storage import results_store

STEP_DURATION_SECONDS = 60
ARROWS = {'upload': '\u2191', 'download': '\u2193'}
# File names keep to plain characters.
FILE_DIRECTIONS = {'upload': 'up', 'download': 'down'}
IPERF_ATTEMPTS = 3
PARALLEL_STREAMS = 4
PAUSE_SECONDS = 10
TIMEOUT_MARGIN_SECONDS = 30


@dataclass(frozen=True)
class Run:
    test_name: str
    quicktest_id: str
    job: Job
    jobs: JobRegistry
    results_dir: str
    total_steps: int
    emit: object
    sleep: object
    link_alert: object = None


def _iperf_step(server, name, protocol, bitrate, streams, short, direction):
    short = f'{short} {ARROWS[direction]}'
    return {'type': 'iperf3', 'server': server, 'server_name': name, 'protocol': protocol,
            'bitrate': bitrate, 'duration': STEP_DURATION_SECONDS, 'streams': streams,
            'kind': 'tcp_parallel' if streams > 1 else protocol, 'short': short,
            'direction': direction, 'label': f'{short} - {name}',
            # Only UDP loads the line at a steady rate: the path is traced meanwhile.
            **({'mtr_in_parallel': True} if protocol == 'udp' else {})}


def _rate_steps(server, target, direction):
    """The rate steps of one direction; none asks for more than the target."""
    name = server.get('name', server['host'])
    # Rounded down, and never 0 which iperf3 reads as unlimited.
    total = max(1, int(target))
    per_stream = rate_label(total * 1000 // PARALLEL_STREAMS)
    step = partial(_iperf_step, server, name, direction=direction)
    return [
        step(protocol='udp', bitrate=f'{total}M', streams=1, short=f'UDP {total}M'),
        step(protocol='tcp', bitrate=f'{total}M', streams=1, short='TCP x1'),
        step(protocol='tcp', bitrate=per_stream, streams=PARALLEL_STREAMS,
             short=f'TCP x4 @{per_stream}'),
    ]


def _server_steps(server, target):
    """The path at rest, then each rate upwards and right after downwards."""
    name = server.get('name', server['host'])
    pairs = zip(_rate_steps(server, target, 'upload'),
                _rate_steps(server, target, 'download'))
    return [
        {'type': 'mtr', 'server': server, 'server_name': name, 'label': f'MTR - {name}',
         'kind': 'mtr', 'short': 'MTR', 'duration': mtr.MTR_CYCLES, 'streams': 1},
        *(step for pair in pairs for step in pair),
    ]


def _distinct_names(servers):
    """Copies of the servers: two that share a name also show their host, then their port."""
    names = [server.get('name', server['host']) for server in servers]
    hosts = [(name, server['host']) for name, server in zip(names, servers)]

    def told_apart(name, server):
        if names.count(name) == 1:
            return name
        if hosts.count((name, server['host'])) == 1:
            return f'{name} ({server["host"]})'
        return f'{name} ({server["host"]}:{server.get("port", "")})'

    return [{**server, 'name': told_apart(name, server)}
            for name, server in zip(names, servers)]


def build_steps(servers, target_bitrate):
    return [{**step, 'server_index': index}
            for index, server in enumerate(_distinct_names(servers))
            for step in _server_steps(server, target_bitrate)]


def describe_steps(steps):
    """What the browser needs to list the steps and estimate the time left."""
    return [{'server_index': step['server_index'], 'server_name': step['server_name'],
             'kind': step['kind'], 'name': step['short'], 'duration': step['duration'],
             'streams': step['streams'],
             **({'direction': step['direction']} if 'direction' in step else {})}
            for step in steps]


def _countdown(run, step_num, phase, duration, label, **seconds):
    """One second of a step: `phase` is measure, calculating, pause or retry."""
    run.emit('quicktest_countdown', {'step': step_num, 'total': run.total_steps,
                                     'phase': phase, 'duration': duration,
                                     'label': label, **seconds})


def _measure_tick(run, step_num, label, duration, elapsed, **seconds):
    """Time passed in a measure; once it is over, the result is being computed."""
    if elapsed < duration:
        _countdown(run, step_num, 'measure', duration, label, elapsed=elapsed, **seconds)
    elif elapsed == duration:
        _countdown(run, step_num, 'calculating', duration, label, elapsed=elapsed)


def _pause(run, step_num, phase, label):
    for remaining in range(PAUSE_SECONDS, 0, -1):
        if run.job.stopped:
            return
        _countdown(run, step_num, phase, PAUSE_SECONDS, label, remaining=remaining)
        run.sleep(1)


def _metadata(run, step_num, step):
    # Told only for a step played again: a first success reads as before.
    replayed = {'attempt': step['attempt']} if 'attempt' in step else {}
    return {'server_name': step['server_name'], 'test_name': run.test_name, 'quicktest': True,
            'quicktest_id': run.quicktest_id, 'step': step_num,
            'total_steps': run.total_steps, 'label': step['label'], **replayed}


def _mtr_step(run, step_num, step, traces):
    host = step['server']['host']

    def progress(elapsed):
        # The hops are followed live; the step itself only counts the time.
        _measure_tick(run, step_num, step['label'], mtr.MTR_CYCLES, elapsed)

    progress(0)
    report = mtr.rest_report(run, step_num, host, progress)
    if report is None:
        return None
    hubs = report['hubs']
    last_hub = hubs[-1] if hubs else {}
    result = {
        **_metadata(run, step_num, step), 'type': 'mtr', 'server': host,
        'src': report['src'], 'dst': report['dst'], 'cycles': report['cycles'],
        'hops': len(hubs), 'last_hop_loss': last_hub.get('loss', 0),
        'last_hop_avg': last_hub.get('avg', 0), 'hubs': hubs,
    }
    return results_store.save(run.results_dir, 'mtr', result, run.test_name)[1]


def _send_live(run, step_num, line):
    """Send the rate of an interval to the browser; other events are for the report."""
    value = iperf_stream.live_from_line(line)
    if value is not None and not run.job.stopped:
        run.emit('quicktest_interval', {'step': step_num, **value})


def _measure_iperf(run, step_num, step, port, progress):
    """Run iperf3 on `port`: (report, error), both None once stopped.

    An iperf3 that can stream shows each second; an older one only reports at its end.
    """
    stream = iperf_stream.supported()
    cmd = build_quicktest_command(step['server']['host'], port, step, stream)
    timeout = step['duration'] + TIMEOUT_MARGIN_SECONDS
    if stream:
        stdout, stderr, code = launch_streaming(run.job, cmd, timeout, progress,
                                                partial(_send_live, run, step_num))
        decode = iperf_stream.decode_stream
    else:
        output, errors, code = launch(run.job, cmd, timeout, progress)
        stdout, stderr, decode = output.decode(), errors.decode(), decode_output
    if run.job.stopped:
        return None, None
    return decode(stdout, stderr, code,
                  'iperf3: sortie JSON invalide', 'iperf3 returned error')


def _iperf_attempt(run, step_num, step, port):
    """One run on `port`: ((report, loaded MTR), error), both None once stopped."""
    duration = step['duration']

    def progress(elapsed):
        _measure_tick(run, step_num, step['label'], duration, elapsed,
                      remaining=max(duration - elapsed, 0))

    def measure():
        return _measure_iperf(run, step_num, step, port, progress)

    progress(0)
    if step.get('mtr_in_parallel'):
        return mtr.traced(run, step_num, step, measure)
    report, error = measure()
    return None if report is None else (report, None), error


def _iperf_report(run, step_num, step):
    """(port used, JSON report, loaded MTR) of one step, or None when stopped."""
    def announce(failed_port, port):
        run.emit('quicktest_port_retry',
                 {'step': step_num, 'failed_port': failed_port, 'port': port})

    outcome = try_ports(parse_server_ports(step['server']),
                        partial(_iperf_attempt, run, step_num, step),
                        lambda: run.job.stopped, announce)
    if outcome is None or run.job.stopped:
        return None
    port, measured, error = outcome
    if error is not None:
        raise Exception(error)
    return (port, *measured)


def _qualification(run, step, summary, report):
    """What limits the confidence in a step: the machine alert and the emitted UDP rate."""
    alert = {'link_alert': run.link_alert} if run.link_alert else {}
    if step['protocol'] != 'udp':
        return alert
    requested = total_requested_bps(step['bitrate'], step['streams'])
    direction = step['direction']
    return {**alert, **judge_udp_step(summary, report, requested, direction)}


def _with_rest_average(step, traces):
    """The step with the latency to the destination at rest, to be shown beside its MTR."""
    hubs = traces.get('idle', {}).get('hubs')
    # A destination that answers nothing has no average, not an average of zero.
    if not hubs or hubs[-1]['loss'] >= 100:
        return step
    return {**step, 'rest_avg': hubs[-1]['avg']}


def _path_values(loaded, traces, direction):
    """The MTR run during a step, and the path compared with what is already known."""
    if loaded is None:
        return {}
    compared = path_comparison.compare({**traces, direction: loaded})
    return {'loaded_mtr': loaded, 'path_comparison': compared}


def _throughput_step(run, step_num, step, traces):
    outcome = _iperf_report(run, step_num, _with_rest_average(step, traces))
    if outcome is None:
        return None
    port, report, loaded = outcome
    protocol, direction = step['protocol'], step['direction']
    summary = summarize_quicktest_end(report.get('end', {}), protocol, direction, report)
    result = {
        **_metadata(run, step_num, step), 'type': 'iperf3', 'protocol': protocol,
        'duration': step['duration'], 'streams': step['streams'],
        'server': step['server']['host'], 'port': port,
        'direction': direction,
        **summary,
        **_qualification(run, step, summary, report),
        **(out_of_order(report, direction) if protocol == 'udp' else {}),
        **_path_values(loaded, traces, direction),
    }
    record = results_store.save(
        run.results_dir, 'iperf3', {**result, 'iperf3': extract_raw(report)}, run.test_name,
        kind=f'iperf3_{protocol}',
        suffix=f'_step{step_num}_{FILE_DIRECTIONS[direction]}')[1]
    return {key: value for key, value in record.items() if key != 'iperf3'}


def _error_values(error):
    """What the browser shows: the message, and its translation key when there is one."""
    if isinstance(error, mtr.MtrFailed):
        said = str(error)
        return {**translatable({'error': said}), 'detail': said}
    if not isinstance(error, PortsUnavailable):
        return {'error': str(error)}
    return {'error': str(error), 'error_key': error.message_key, 'ports': error.ports}


def _run_step(run, step_num, step, traces):
    """One step with its retries: its result, or `{'failed': why}` after the last one.

    Nothing more is reported once stopped.
    """
    is_mtr = step['type'] == 'mtr'
    attempts = 1 if is_mtr else IPERF_ATTEMPTS
    execute = _mtr_step if is_mtr else _throughput_step
    for attempt in range(1, attempts + 1):
        if run.job.stopped:
            return
        status = {'step': step_num, 'total': run.total_steps, 'label': step['label'],
                  'attempt': attempt, 'attempts': attempts,
                  'server_name': step['server_name'],
                  'protocol': step.get('protocol')}
        run.emit('quicktest_step', {**status, 'status': 'running'})
        played = step if attempt == 1 else {**step, 'attempt': attempt}
        try:
            result = execute(run, step_num, played, traces)
        except Exception as e:
            if run.job.stopped:
                return
            why = _error_values(e)
            run.emit('quicktest_step', {**status, 'status': 'error', **why,
                                        'will_retry': attempt < attempts})
            if attempt < attempts:
                _pause(run, step_num, 'retry', f'Retry pause - {step["label"]}')
                continue
            return {'failed': why}
        if result is not None and not run.job.stopped:
            run.emit('quicktest_step', {**status, 'status': 'done', 'result': result})
        return result


def _with_trace(traces, step, result):
    """What is known of the path to a server, this step included."""
    if result is None:
        return traces
    if 'failed' in result:
        # An empty column at rest is explained; a failed rate says nothing of the path.
        return {**traces, 'idle': result['failed']} if step['type'] == 'mtr' else traces
    if step['type'] == 'mtr':
        return {**traces, 'idle': {'hubs': result['hubs']}}
    if 'loaded_mtr' in result:
        return {**traces, step['direction']: result['loaded_mtr']}
    return traces


def run_sequence(run, steps):
    """Run every step; return False when the user or a disconnection stopped it."""
    paths = {}
    for step_num, step in enumerate(steps, 1):
        index = step['server_index']
        traces = paths.get(index, {})
        result = _run_step(run, step_num, step, traces)
        paths = {**paths, index: _with_trace(traces, step, result)}
        if step_num < len(steps):
            _pause(run, step_num, 'pause', 'Pause entre tests')
        if run.job.stopped:
            return False
    return True
