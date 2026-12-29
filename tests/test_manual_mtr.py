"""Characterization of the MTR parsing and of the manual MTR run (socket event `run_mtr`)."""

import pytest
from conftest import read_fixture, saved_results

from measure.mtr_tools import parse_mtr_hubs


def hub(count, avg=10.0, loss=0.0, **extra):
    return {'count': count, 'host': f'h{count}', 'Avg': avg, 'Loss%': loss, **extra}


def test_runs_mtr_and_saves_the_report(app, send, fake_popen):
    commands = fake_popen(lambda cmd: {'stdout': read_fixture('mtr_json_loopback.json')})

    events = send('run_mtr', {'host': '127.0.0.1', 'cycles': 500, 'maxhops': 1})

    assert commands == [['mtr', '-j', '-z', '-e', '-b', '-c', '100', '-m', '5', '127.0.0.1']]
    result = dict(events)['mtr_result']
    assert result == {
        'src': 'speedbox', 'dst': '127.0.0.1', 'cycles': 5,
        'hubs': [{
            'hop': 1, 'hostname': 'localhost', 'ip': '127.0.0.1', 'asn': 'AS???',
            'loss': 0.0, 'loss_class': 'good', 'snt': 5, 'last': 0.055, 'avg': 0.056,
            'best': 0.042, 'wrst': 0.085, 'stdev': 0.015, 'spike': False, 'mpls': None,
        }],
    }
    [stored] = saved_results(app).values()
    assert stored['hubs'] == result['hubs'] and stored['test_type'] == 'mtr'


def test_falls_back_to_requested_cycles_on_an_empty_report(send, fake_popen):
    fake_popen(lambda cmd: {'stdout': '{}'})

    events = send('run_mtr', {'host': 'example.test', 'cycles': 7})

    assert dict(events)['mtr_result'] == {'src': '', 'dst': '', 'cycles': 7, 'hubs': []}


@pytest.mark.parametrize('output, error', [
    ({'stdout': 'garbage'}, {'tool': 'mtr', 'message_key': 'srv.mtr_parse_error'}),
    ({'stderr': 'no route', 'returncode': 1}, {'tool': 'mtr', 'message': 'no route'}),
    ({'returncode': 1}, {'tool': 'mtr', 'message': 'MTR error'}),
])
def test_reports_mtr_failures(send, fake_popen, output, error):
    fake_popen(lambda cmd: output)

    assert send('run_mtr', {'host': 'example.test'})[-1] == ('diag_error', error)


@pytest.mark.parametrize('host', ['', None, 'a b', 'x;reboot'])
def test_refuses_an_invalid_target(send, host):
    assert send('run_mtr', {'host': host}) == [
        ('diag_error', {'tool': 'mtr', 'message_key': 'srv.invalid_target'})]


@pytest.mark.parametrize('loss, loss_class', [
    (0, 'good'), (0.1, 'warn'), (5, 'warn'), (5.1, 'degraded'),
    (20, 'degraded'), (20.1, 'critical'), (100, 'critical'),
])
def test_classifies_loss(loss, loss_class):
    assert parse_mtr_hubs([hub(1, loss=loss)])[0]['loss_class'] == loss_class


def test_flags_latency_spikes():
    hubs = parse_mtr_hubs([hub(1, 2), hub(2, 17), hub(3, 0), hub(4, 38), hub(5, 40)])

    assert [h['spike'] for h in hubs] == [False, True, False, True, False]


@pytest.mark.parametrize('previous, latency, spike', [
    (0.6, 3.7, False),    # fibre access: tripled, but only 3 ms more
    (2, 11.9, False),     # tripled, just under the minimal rise
    (2, 12, True),        # tripled, at the minimal rise
    (6, 18, False),       # exactly three times is not more than three times
    (6, 18.5, True),
    (30, 50, False),      # neither tripled nor more than 20 ms
    (30, 50.5, True),     # more than 20 ms, whatever the ratio
])
def test_a_tripled_latency_needs_a_real_rise_to_be_flagged(previous, latency, spike):
    assert parse_mtr_hubs([hub(1, previous), hub(2, latency)])[1]['spike'] is spike


def test_never_flags_a_spike_on_the_first_hop():
    assert parse_mtr_hubs([hub(1, 80)])[0]['spike'] is False


def test_reads_missing_fields_and_mpls_labels():
    empty, mpls = parse_mtr_hubs([{}, hub(2, Mplss=['L=1'])])

    assert (empty['hostname'], empty['ip'], empty['hop'], empty['loss']) == ('???', '???', 0, 0)
    assert mpls['mpls'] == ['L=1']


def test_intermediate_loss_absent_at_destination_is_not_alerted():
    hubs = parse_mtr_hubs([hub(1), hub(2, loss=60.0), hub(3, loss=0.0)])

    assert hubs[1]['loss_class'] not in ('warn', 'degraded', 'critical')


@pytest.mark.parametrize('losses, classes', [
    ([0, 3, 3], ['good', 'warn', 'warn']),
    ([60, 1, 1], ['warn', 'warn', 'warn']),
    ([10, 0, 30], ['good', 'good', 'critical']),
    ([100, 0, 0], ['good', 'good', 'good']),
    ([0, 0, 100], ['good', 'good', 'critical']),
])
def test_only_loss_that_reaches_the_destination_is_classified(losses, classes):
    hubs = parse_mtr_hubs([hub(n, loss=loss) for n, loss in enumerate(losses, 1)])

    assert [h['loss_class'] for h in hubs] == classes
    assert [h['loss'] for h in hubs] == losses


def test_ignores_latency_that_does_not_reach_the_destination():
    hubs = parse_mtr_hubs([hub(1, 2), hub(2, 90), hub(3, 3)])

    assert [h['spike'] for h in hubs] == [False, False, False]
