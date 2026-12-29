"""After the review of the live MTR: changing hops, names, AS numbers, an empty trace."""
import subprocess
from types import SimpleNamespace

import pytest
from pages import needs_node
from test_quicktest_live import step
from test_quicktest_mtr_live import card, mtr_event, read, screen
from test_quicktest_mtr_views import udp

from measure import hop_lookup, mtr_live
from quicktest import mtr, sequence


def test_a_hop_answered_by_several_hosts_keeps_the_last_one_as_mtr_does():
    state = read('x 0 1\nh 0 10.0.0.1\nd 0 first.example\np 0 100 1\n'
                 'x 0 2\nh 0 10.0.0.2\np 0 100 2\n')

    hub = mtr_live.hubs(state, 20, settled=True)[0]

    assert hub['host'] == '10.0.0.2'  # the name of the earlier address does not follow


def test_a_name_and_an_as_number_looked_up_complete_a_hop_that_answered_once():
    state = read('x 0 1\nh 0 10.0.0.1\np 0 100 1\n')

    hub = mtr_live.hubs(state, 20, True, {'10.0.0.1': ('gw.example', 'AS64500')})[0]

    assert (hub['host'], hub['ASN']) == ('gw.example (10.0.0.1)', 'AS64500')


def test_mpls_is_not_recorded_as_the_json_report_has_none():
    state = read('x 0 1\nh 0 10.0.0.1\nm 0 16001 0 1 1\np 0 100 1\n')

    assert 'MPLS' not in mtr_live.hubs(state, 20, settled=True)[0]


def answering(monkeypatch, output, asked):
    def run(cmd, **kwargs):
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, output, '')

    monkeypatch.setattr(subprocess, 'run', run)


IPV6_QUESTION = ('1.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.6.8.4.1.0.0.2'
                 '.origin6.asn.cymru.com')


@pytest.mark.parametrize('address, question', [
    ('8.8.4.4', '4.4.8.8.origin.asn.cymru.com'),
    ('2001:4860::1', IPV6_QUESTION),
])
def test_the_as_number_is_asked_for_as_mtr_does(monkeypatch, address, question):
    asked = []
    answering(monkeypatch, '"15169 | 8.8.4.0/24 | US | arin | 2023-12-28"\n', asked)

    assert hop_lookup.as_of(address) == 'AS15169'
    assert asked[0][-2:] == ['TXT', question]


@pytest.mark.parametrize('output', ['', 'garbage\n', ';; connection timed out\n'])
def test_an_unanswered_as_question_is_unknown(monkeypatch, output):
    answering(monkeypatch, output, [])

    assert hop_lookup.as_of('8.8.8.8') is None


def test_a_private_address_is_not_asked_about(monkeypatch):
    asked = []
    answering(monkeypatch, '', asked)

    assert hop_lookup.as_of('192.168.0.1') is None and hop_lookup.as_of('???') is None
    assert asked == []


def test_the_lookups_run_beside_the_probes_and_are_waited_for_briefly(monkeypatch):
    import gevent

    def slow(address):
        gevent.sleep(10 if address == '10.0.0.9' else 0)
        return f'host-{address}'

    monkeypatch.setattr(hop_lookup, 'name_of', slow)
    monkeypatch.setattr(hop_lookup, 'as_of', lambda address: 'AS1')
    lookups = hop_lookup.Lookups()
    lookups.want('10.0.0.1')
    lookups.want('10.0.0.9')

    assert lookups.results(wait=0.05) == {'10.0.0.1': ('host-10.0.0.1', 'AS1')}


def empty_trace():
    return udp(2, 'upload', loaded_mtr={'dst': 'd', 'cycles': 59, 'hubs': []})


@needs_node
def test_a_trace_without_any_hop_is_not_shown_as_no_loss():
    block = card(empty_trace())

    assert 'pas de mesure' in block and '0.0%' not in block.split('path-mtr')[1]


@needs_node
def test_a_trace_at_rest_without_any_hop_says_so_too():
    result = {'type': 'mtr', 'server_name': 'A', 'dst': 'd', 'hops': 0, 'cycles': 60,
              'last_hop_loss': 0, 'last_hop_avg': 0, 'hubs': []}

    view = screen(('quicktest_step', {'step': 1, 'total': 8, 'status': 'done', 'attempt': 1,
                                      'label': 'MTR - A', 'server_name': 'A', 'result': result}))

    assert 'pas de mesure' in view['list'] and '0.0%' not in view['list']


def test_a_silent_destination_has_no_average_at_rest():
    silent = {'idle': {'hubs': [{'loss': 100, 'avg': 0}]}}

    assert 'rest_avg' not in sequence._with_rest_average({}, silent)


def test_a_delegated_reverse_zone_gives_the_name_and_not_the_alias(monkeypatch):
    answering(monkeypatch, '1.0/25.2.0.192.in-addr.arpa.\ngw.example.\n', [])

    assert hop_lookup.name_of('192.0.2.1') == 'gw.example'


def test_a_name_is_kept_when_the_as_number_is_still_awaited(monkeypatch):
    import gevent

    monkeypatch.setattr(hop_lookup, 'name_of', lambda address: 'gw.example')
    monkeypatch.setattr(hop_lookup, 'as_of', lambda address: gevent.sleep(10))
    lookups = hop_lookup.Lookups()
    lookups.want('10.0.0.1')

    assert lookups.results(wait=0.05) == {'10.0.0.1': ('gw.example', None)}


def test_a_stop_while_the_last_names_are_awaited_gives_no_report(monkeypatch):
    job = SimpleNamespace(stopped=False)
    run = SimpleNamespace(job=job, emit=lambda *message: None)

    def traced_then_stopped(*args):
        args[-1]('x 0 1')
        return '', '', 0

    def stopped_meanwhile(self, wait=0):
        job.stopped = job.stopped or wait > 0
        return {}

    monkeypatch.setattr(mtr, 'launch_streaming', traced_then_stopped)
    monkeypatch.setattr(hop_lookup.Lookups, 'results', stopped_meanwhile)

    assert mtr.rest_report(run, 1, 'host.example', lambda elapsed: None) is None


@needs_node
def test_a_hop_whose_only_probe_is_in_flight_shows_no_figure():
    name, message = mtr_event(2)
    waiting = {**message['hops'][0], 'snt': 0, 'loss': 0, 'loss_class': 'ok'}

    rows = screen(step(2), (name, {**message, 'hops': [waiting]}))['rows']

    assert rows.count('<td>-</td>') == 5
