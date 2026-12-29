"""One run: impair the link, let the application build and read iperf3, ask tc."""
import json
import sys
import threading
import time

import lab
from scenarios import RATE_BPS, SECONDS

sys.path.insert(0, str(lab.ROOT))

from measure import iperf_stream
from measure.iperf_tools import (
    build_manual_command,
    build_quicktest_command,
    decode_output,
    judge_udp_step,
    summarize_manual_end,
    summarize_quicktest_end,
)

PORT = 5201
CLIENT_SECONDS = 90
SERVER_START_SECONDS = 1
# iperf3 itself sometimes fails before sending anything, mostly with -P: run again.
IPERF_ATTEMPTS = 3
IPERF_OPENING_ERRORS = ('unable to read from stream socket', 'unable to receive control message')
# How long the first opening datagram stays blocked before the link comes back.
BLOCK_SECONDS = 6
_KILL_IPERF = ('for p in /proc/[0-9]*; do [ "$(cat $p/comm 2>/dev/null)" = iperf3 ] '
               '&& kill ${p#/proc/}; done; true')


def build_command(address, direction, scenario, can_stream):
    """(argv, streamed), as the application would build it for this test."""
    if scenario.streams > 1 or scenario.bidir:
        rate = f'{RATE_BPS // scenario.streams / 1e6:g}M'
        return build_manual_command(address, PORT, SECONDS, direction, rate,
                                    scenario.streams, 'udp'), False
    step = {'protocol': 'udp', 'bitrate': f'{RATE_BPS // 1_000_000}M', 'duration': SECONDS,
            'streams': 1, 'direction': direction}
    return build_quicktest_command(address, PORT, step, can_stream), can_stream


def read_report(done, streamed, direction, scenario):
    """What the application reports for one client run: one entry per tested direction."""
    decode = iperf_stream.decode_stream if streamed else decode_output
    report, error = decode(done.stdout, done.stderr, done.returncode, 'bad json', 'failed')
    if error:
        return {'error': error}
    is_manual = scenario.streams > 1 or scenario.bidir
    summarize = summarize_manual_end if is_manual else summarize_quicktest_end
    found = summarize(report['end'], 'udp', direction, report)
    judged = judge_udp_step(found, report, RATE_BPS, direction)
    keys = ('', 'download_') if scenario.bidir else ('',)
    return {'lost': [found[f'{k}lost_packets'] for k in keys],
            'total': [found[f'{k}total_packets'] for k in keys],
            'exceeded': judged.get('rate_exceeded', False), 'peak': judged.get('peak_mbps')}


def _schedule_cut(senders, cut):
    if not cut:
        return []
    start, stop = cut
    timers = [threading.Timer(when, lab.set_udp_loss, [name, percent])
              for name in senders for when, percent in ((start, 100), (stop, 0))]
    for timer in timers:
        timer.start()
    return timers


def _run_once(client, server, address, direction, scenario, can_stream):
    if scenario.bidir:
        senders = [client, server]
    else:
        senders = [server if direction == 'download' else client]
    for name in (client, server):
        lab.shape(name, scenario.loss if name in senders else '', scenario.delay)
    argv, streamed = build_command(address, direction, scenario, can_stream)
    as_json = ['-J'] if scenario.server_json else []
    lab.docker('exec', '-d', server, 'iperf3', '-s', '-1', *as_json)
    time.sleep(SERVER_START_SECONDS)
    timers = _schedule_cut(senders, scenario.cut)
    try:
        done = lab.docker('exec', client, *argv, timeout=CLIENT_SECONDS)
    finally:
        for timer in timers:
            timer.join()
        lab.shell(server, _KILL_IPERF)
    row = read_report(done, streamed, direction, scenario)
    return {**row, 'drops': [lab.udp_drops(name) for name in senders]}, done.stdout


def run_scenario(client, server, address, direction, scenario, can_stream):
    """(row, raw client output)."""
    for attempt in range(1, IPERF_ATTEMPTS + 1):
        row, output = _run_once(client, server, address, direction, scenario, can_stream)
        if not any(known in row.get('error', '') for known in IPERF_OPENING_ERRORS):
            break
    return {**row, 'attempts': attempt}, output


def run_opening(client, server, address, direction, kind):
    """(row of the probe, its raw output)."""
    lab.shape(client, 'loss 100%')
    lab.shape(server)
    lab.docker('exec', '-d', server, 'iperf3', '-s')
    time.sleep(SERVER_START_SECONDS)
    restore = threading.Timer(BLOCK_SECONDS, lab.set_udp_loss, [client, 0])
    if kind == 'recovered':
        restore.start()
    try:
        done = lab.docker('exec', client, 'python3', '-B',
                          '/repo/tools/netem-matrix/opening_probe.py', address, direction,
                          timeout=4 * CLIENT_SECONDS)
    finally:
        restore.cancel()
        lab.shell(server, _KILL_IPERF)
    try:
        return json.loads(done.stdout.splitlines()[-1]), done.stdout
    except (ValueError, IndexError):
        return {'outcome': 'failed', 'error': done.stderr.strip()[-200:]}, done.stdout
