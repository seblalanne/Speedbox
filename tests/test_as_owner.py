"""The hops of a path show their AS number and, when the DNS answers, who owns it."""
import json
import subprocess

import pytest
from conftest import read_fixture, saved_results
from pages import needs_node, run_page

import web.runtime
from measure import hop_lookup

ANSWER = '"12322 | FR | ripencc | 1999-03-11 | PROXAD - Free SAS, FR"\n'


@pytest.fixture(autouse=True)
def forget_owners(monkeypatch):
    monkeypatch.setattr(hop_lookup, '_OWNERS', {})


def answering(monkeypatch, output):
    asked = []

    def run(cmd, **kwargs):
        asked.append(cmd[-1])
        return subprocess.CompletedProcess(cmd, 0, output, '')

    monkeypatch.setattr(subprocess, 'run', run)
    return asked


def test_the_owner_is_asked_once_per_as(monkeypatch):
    asked = answering(monkeypatch, ANSWER)

    hubs = hop_lookup.with_owners([{'asn': 'AS12322'}, {'asn': 'AS12322'}, {'asn': 'AS???'}, {}])

    assert hubs == [{'asn': 'AS12322', 'as_name': 'PROXAD - Free SAS, FR'},
                    {'asn': 'AS12322', 'as_name': 'PROXAD - Free SAS, FR'}, {'asn': 'AS???'}, {}]
    assert asked == ['AS12322.asn.cymru.com']


@pytest.mark.parametrize('output', ['', 'garbage\n', ';; connection timed out\n', '"1 | FR"\n'])
def test_without_an_answer_no_owner_is_made_up_and_it_is_asked_again(monkeypatch, output):
    asked = answering(monkeypatch, output)

    for _ in range(2):
        assert hop_lookup.with_owners([{'asn': 'AS1'}]) == [{'asn': 'AS1'}]
    assert len(asked) == 2


def test_an_owner_is_cleaned_and_bounded(monkeypatch):
    answering(monkeypatch, '"1 | FR | ripencc | 2000 | ' + 'A\x1b\x07' * 200 + '"\n')

    [hub] = hop_lookup.with_owners([{'asn': 'AS1'}])

    assert len(hub['as_name']) <= 80 and hub['as_name'].isprintable()


def test_the_lookups_of_a_trace_bring_the_owner(monkeypatch):
    monkeypatch.setattr(hop_lookup, 'name_of', lambda address: None)
    monkeypatch.setattr(hop_lookup, 'as_of', lambda address: 'AS12322')
    answering(monkeypatch, ANSWER)
    lookups = hop_lookup.Lookups()
    lookups.want('212.27.35.0')

    assert lookups.results(wait=2) == {'212.27.35.0': (None, 'AS12322')}
    assert hop_lookup._OWNERS['AS12322'] == 'PROXAD - Free SAS, FR'


HUB = {'hop': 1, 'hostname': 'gw', 'ip': '212.27.35.0', 'asn': 'AS12322', 'loss': 0,
       'loss_class': 'good', 'snt': 3, 'last': 1, 'avg': 1, 'best': 1, 'wrst': 1, 'stdev': 0,
       'as_name': 'Free <img src=x>'}


@needs_node
def test_the_live_table_shows_the_as_and_its_owner():
    start = {'test_name': 't', 'total_steps': 1, 'plan': [
        {'server_index': 0, 'server_name': 'Lab', 'kind': 'mtr', 'name': 'MTR', 'duration': 60,
         'streams': 1}]}
    live = {'step': 1, 'cycles': 60, 'rest_avg': None, 'state': 'running', 'cycle': 3,
            'hops': [HUB, {**HUB, 'hop': 2, 'asn': 'AS???', 'as_name': None}], 'samples': [1, 1, 1]}
    driver = (f'fire("quicktest_started", {json.dumps(start)});'
              f'fire("quicktest_mtr", {json.dumps(live)})')

    table = ''.join(run_page('speedtest.html', driver)['written'])

    assert 'AS12322' in table and 'Free &lt;img' in table and '<img src=x>' not in table
    assert 'AS???' not in table


@needs_node
@pytest.mark.parametrize('asn, expected', [('AS12322', 'AS12322 · Free'), ('AS???', ''),
                                           (None, ''), ('AS1', 'AS1')])
def test_the_pages_write_an_as_the_same_way(asn, expected):
    name = 'Free' if asn == 'AS12322' else None

    probe = f'asText({json.dumps({"asn": asn, "as_name": name})})'

    assert run_page('history.html', probe=probe)['probe'] == expected


def test_an_owner_does_not_repeat_the_as_number(monkeypatch):
    answering(monkeypatch, '"3215 | FR | ripencc | 1994-04-15 | AS3215 - Orange S.A., FR"\n')

    [hub] = hop_lookup.with_owners([{'asn': 'AS3215'}])

    assert hub['as_name'] == 'Orange S.A., FR'


def test_a_manual_mtr_stopped_while_the_owner_is_awaited_keeps_nothing(app, send, fake_popen,
                                                                       monkeypatch):
    fake_popen(lambda cmd: {'stdout': read_fixture('mtr_json_loopback.json')})

    def stopped_meanwhile(hubs):
        web.runtime.jobs.stop_every('mtr')
        return hubs

    monkeypatch.setattr(hop_lookup, 'with_owners', stopped_meanwhile)

    events = send('run_mtr', {'host': '127.0.0.1'})

    assert 'mtr_result' not in dict(events) and saved_results(app) == {}


@needs_node
def test_several_origin_as_stay_visible():
    probe = 'asText({"asn": "AS1234 5678"})'

    assert run_page('history.html', probe=probe)['probe'] == 'AS1234 5678'
