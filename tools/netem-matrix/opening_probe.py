"""The qualification step of the application, run inside the client container.

Usage: opening_probe.py IP DIRECTION. Prints one JSON object.
"""
import json
import sys

sys.path.insert(0, '/repo')
sys.dont_write_bytecode = True

from core.jobs import Job
from core.validation import PortRange
from qualification import measures
from qualification.plan import Step

FIGURES = ('sent_mbps', 'received_mbps', 'jitter_ms', 'lost_packets', 'total_packets',
           'lost_percent')


def main(ip, direction):
    step = Step(10, 1000, 3)
    recorder = measures.Recorder(Job('netem', 'iperf3'), 'netem', lambda name, content: name)
    try:
        result = measures.udp_step(recorder, ip, PortRange(5201, 5201), step,
                                   lambda elapsed: None, direction)
        row = {'outcome': 'measured', 'attempts': result['opening_attempts']}
    except measures.OpeningFailed as failure:
        result = measures.unmeasured_step(step, direction, measures.now(), failure)
        row = {'outcome': 'not_measured', 'attempts': failure.attempts, 'error': str(failure)}
    except Exception as failure:  # noqa: BLE001 - reported, the campaign fails on it
        print(json.dumps({'outcome': 'failed', 'error': repr(failure)[:200]}))
        return
    print(json.dumps({**row, 'figures': {name: result[name] for name in FIGURES}}))


if __name__ == '__main__':
    main(*sys.argv[1:3])
