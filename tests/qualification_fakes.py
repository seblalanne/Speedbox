"""Doubles of the commands and of the environment of a qualification campaign."""
import json
import threading

from conftest import read_fixture

from core.jobs import JobRegistry
from qualification import preflight
from qualification.runner import Env, Runner
from qualification.store import Store

IP = '192.0.2.50'
BUSY = {'stdout': '{"error": "error - the server is busy running a test"}', 'returncode': 1}
ANSWERS = {'circuit_ref': 'REF-1', 'subscribed_mbps': 20, 'production_traffic': 'no',
           'service_type': 'ip', 'symptom': 'permanent', 'distinct_paths': True,
           'second_site': 'yes', 'local_test': 'yes',
           # The third server of these tests has a backup one.
           'targets': {'C1': 'online', 'C2': 'moji', 'C3': 'serverius'}}
PING = ('100 packets transmitted, 100 received, 0% packet loss, time 1ms\n'
        'rtt min/avg/max/mdev = 1.0/2.0/3.0/0.5 ms\n')


def udp_report(cmd, loss=0):
    """A report whose emitted rate matches what the command asked for."""
    bps = float(cmd[cmd.index('-b') + 1][:-1]) * 1000
    totals = {'bits_per_second': bps, 'bytes': (1000 - loss) * 1200, 'jitter_ms': 0.04,
              'lost_packets': loss, 'packets': 1000, 'lost_percent': loss / 10}
    text = f'[  5]   0.00-1.00   sec  1 MBytes  {bps / 1e6} Mbits/sec  0.040 ms  0/77 (0%)\n'
    return {'stdout': json.dumps({
        'start': {'test_start': {'blksize': 1200}}, 'intervals': [], 'server_output_text': text,
        'end': {'sum': totals, 'sum_sent': totals, 'sum_received': totals}})}


def answer(cmd):
    if cmd[0] == 'ping':
        return {'stdout': PING}
    if cmd[0] == 'mtr':
        text = 'mtr 0.95\n' if '--version' in cmd else read_fixture('mtr_json_loopback.json')
        return {'stdout': text}
    if cmd[0] == 'timedatectl':
        return {'stdout': 'yes\n'}
    if '--version' in cmd:
        return {'stdout': 'iperf 3.17 (cJSON)\n'}
    return udp_report(cmd) if '-u' in cmd else {'stdout': read_fixture('tcp_upload.json')}


def snapshot(**changes):
    counters = {'rx_errors': 0, 'tx_errors': 0, 'rx_crc_errors': 0, 'rx_dropped': 0,
                'tx_dropped': 0}
    return {'name': 'eth0', 'wireless': False, 'speed_mbps': 1000, 'duplex': 'full',
            'counters': counters, **changes}


class Box:
    """A runner on temporary folders whose background task runs at once."""

    def __init__(self, path, monkeypatch, spawn=None, resolve=lambda host: IP):
        self.events, self.slept = [], []
        self.jobs, self.lock = JobRegistry(), threading.Lock()
        self.results, self.config = path / 'results', path
        self.results.mkdir(exist_ok=True)
        self.store = Store(lambda: str(self.results))
        monkeypatch.setattr(preflight, 'interface_snapshot', lambda: snapshot())
        self.env = Env(
            jobs=self.jobs, lock=self.lock, store=self.store,
            emit=lambda event, payload: self.events.append((event, payload)),
            sleep=self.slept.append, spawn=spawn or (lambda target, *args: target(*args)),
            resolve=resolve, config_dir=lambda: str(self.config))
        self.runner = Runner(self.env)

    def create(self, **changes):
        return self.runner.create({**ANSWERS, **changes})

    def run(self, campaign, position='termination', connection='direct', lines=None):
        self.runner.start(campaign['id'], position, connection, lines)
        return self.store.load(campaign['id'])


def line(campaign, line_id):
    return next(item for item in campaign['lines'] if item['id'] == line_id)


def attempt(campaign, line_id):
    return line(campaign, line_id)['attempts'][-1]


def codes(campaign):
    return [event['code'] for event in campaign['events']]
