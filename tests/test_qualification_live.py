"""What a running campaign shows: the rate of each second, the MTR and the current step."""
import json

import pytest
from conftest import read_fixture
from pages import needs_node, run_page
from qualification_fakes import Box, answer, udp_report
from test_qualification_page import CID, attempt, campaign, detail, line, responses

from measure import iperf_stream
from qualification import opening, progress

PAGE = 'qualification.html'


def events_of(stdout_report, seconds=(1.0, 2.0)):
    """The `--json-stream` lines of a `-J` report, with one interval per second."""
    report = json.loads(stdout_report)
    intervals = [{'sum': {'end': end, 'seconds': 1.0, 'bits_per_second': 5_000_000,
                          'sender': True}} for end in seconds]
    events = [('start', report['start']), *(('interval', item) for item in intervals),
              ('server_output_text', report['server_output_text']), ('end', report['end'])]
    return ''.join(json.dumps({'event': name, 'data': data}) + '\n' for name, data in events)


def test_a_stream_is_rebuilt_as_the_document_of_json_mode():
    cmd = ['iperf3', '-u', '-b', '1000K']
    document = json.loads(iperf_stream.as_document(events_of(udp_report(cmd)['stdout'])))

    assert document['end'] == json.loads(udp_report(cmd)['stdout'])['end']
    assert len(document['intervals']) == 2


def test_an_output_that_is_not_a_stream_is_left_as_it_is():
    assert iperf_stream.as_document('{"error": "x"}') == '{"error": "x"}'
    assert iperf_stream.as_document('') == ''


def test_a_campaign_tells_each_second_and_each_mtr(tmp_path, monkeypatch, fake_popen):
    monkeypatch.setattr(iperf_stream, 'supported', lambda: True)

    def streamed(cmd):
        found = answer(cmd)
        if cmd[0] == 'iperf3' and '--json-stream' in cmd and '-u' in cmd:
            return {'stdout': events_of(found['stdout'])}
        return found

    fake_popen(streamed)
    box = Box(tmp_path, monkeypatch)
    box.run(box.create(), lines=['T2'])

    named = {name: [p for n, p in box.events if n == name] for name, _ in box.events}
    first = named['qualification_interval'][0]
    assert (first['mbps'], first['second'], first['id'] is not None) == (5.0, 1.0, True)
    assert {p['kind'] for p in named['qualification_mtr']} >= {'idle', 'load'}
    ramp = [p for p in named['qualification_state'] if p['phase'] == 'ramp']
    assert ramp[0]['mbps'] == 2 and ramp[0]['duration'] == 30 and ramp[0]['server']


def test_a_browser_arriving_late_gets_the_current_step_only():
    told = []
    run = progress.Progress(lambda name, payload: told.append(name), 'c1', 'lan', ['T1'])
    run.publish(line='T1', phase='ramp', percent=10, duration=30)
    run.interval({'second': 1.0, 'mbps': 4.0, 'sender': True})
    run.interval({'second': 2.0, 'mbps': 5.0, 'sender': True})
    run.mtr('load', {'cycle': 3})
    assert len(run.snapshot()['intervals']) == 2

    run.interval({'second': 1.0, 'mbps': 6.0, 'sender': True})  # a new try
    assert [p['mbps'] for p in run.snapshot()['intervals']] == [6.0]

    run.publish(percent=50)
    assert run.snapshot()['intervals'] == [] and run.snapshot()['mtr']['cycle'] == 3

    run.publish(phase='ramp_download', percent=10)
    assert run.snapshot()['mtr'] is None


def running_state(**changes):
    return {'id': CID, 'status': 'running', 'position': 'lan', 'line': 'T1', 'phase': 'ramp',
            'percent': 50, 'elapsed_s': 40, 'remaining_s': 400, 'server': 'a.test',
            'mbps': 50, 'duration': 30, 'step_elapsed': 12, 'sessions': None,
            'intervals': [{'second': 1.0, 'mbps': 49.5, 'sender': True}], 'mtr': None,
            **changes}


@needs_node
def test_the_running_step_and_its_rate_are_on_screen():
    data = campaign('running', [line('T1', 'lan', 'running', [attempt(status='running')])])
    found = {**responses(data), f'/api/qualification/{CID}': detail(data, True, running_state())}
    probe = 'ui.view, document.getElementById("q-now").textContent'
    result = run_page(PAGE, f'openCampaign("{CID}")', responses=found, probe=f'[{probe}]')
    written = ''.join(result['written'])

    assert result['probe'] == ['progress', 'Palier 50 % : 50 Mbps demandés en UDP avec a.test']
    assert '49.5 Mbps' in written
    assert 'qualif.' not in written


@pytest.mark.parametrize('name', ['stream_timeout.jsonl', None])
def test_an_opening_lost_in_a_stream_is_still_recognised(name):
    lost = 'unable to read from stream socket: Resource temporarily unavailable'
    stdout = read_fixture(name) if name else ''.join(
        json.dumps({'event': event, 'data': data}) + '\n'
        for event, data in (('error', lost), ('end', {})))
    document = iperf_stream.as_document(stdout)

    assert opening.is_opening_failure(document, json.loads(document)['error'], False)


def test_a_failed_mtr_and_the_end_of_a_ramp_are_said(tmp_path, monkeypatch, fake_popen):
    fake_popen(lambda cmd: {'returncode': 1} if cmd[0] == 'mtr' and '-c' in cmd
               else answer(cmd))
    box = Box(tmp_path, monkeypatch)
    box.run(box.create(), lines=['T2'])

    failed = [p for n, p in box.events if n == 'qualification_mtr' and p['state'] == 'failed']
    assert failed and all(p['error_key'] == 'qtp.mtr_silent' for p in failed)
    closing = [p['phase'] for n, p in box.events
               if n == 'qualification_state' and p.get('closing')]
    assert closing == ['ramp', 'ramp_download']
