"""A line is qualified upload first, then download (`-R`), never above the subscribed rate."""
import pytest
from qualification_fakes import Box, answer, attempt

from qualification import model, plan, sheet


@pytest.fixture
def run(tmp_path, monkeypatch, fake_popen):
    commands = fake_popen(answer)
    box = Box(tmp_path, monkeypatch)
    return box.run(box.create()), commands


def rates(cmd):
    return int(cmd[cmd.index('-b') + 1][:-1]) * 1000


def test_each_line_ramps_up_then_down(run):
    campaign, _ = run

    steps = attempt(campaign, 'T2')['steps']

    assert [(s['direction'], s['percent']) for s in steps] == [
        (d, p) for d in ('upload', 'download') for p in (10, 50, 90, 100)]


def test_download_uses_reverse_and_never_exceeds_the_subscribed_rate(run):
    _, commands = run
    iperf = [c for c in commands if c[0] == 'iperf3' and '--version' not in c]

    assert any('-R' in c for c in iperf) and all('--bidir' not in c for c in iperf)
    for cmd in iperf:
        streams = int(cmd[cmd.index('-P') + 1]) if '-P' in cmd else 1
        assert 0 < rates(cmd) * streams <= 20_000_000


def test_download_has_its_own_loaded_path_trace(run):
    campaign, _ = run

    traces = attempt(campaign, 'T2')['mtr']

    assert set(traces) == {'idle', 'load', 'load_download'}
    assert traces['load_download']['hubs']


def test_tcp_is_measured_in_both_directions(run):
    campaign, _ = run

    tests = campaign['tcp']['tests']

    assert [(t['direction'], t['sessions']) for t in tests] == [
        ('upload', 1), ('upload', 10), ('download', 1), ('download', 10)]
    assert not model.tcp_pending(campaign)


def test_a_campaign_measured_upload_only_is_not_reopened(run):
    campaign, _ = run
    old = [{'sessions': 1}, {'sessions': 10}]

    assert not model.tcp_pending({**campaign, 'tcp': {'line': 'T2', 'tests': old}})


def test_an_unfinished_download_tcp_stays_pending(run):
    campaign, _ = run
    half = campaign['tcp']['tests'][:2]

    assert model.tcp_pending({**campaign, 'tcp': {'line': 'T2', 'tests': half}})


def test_the_sheet_says_which_way_each_figure_goes(run):
    campaign, _ = run

    text = sheet.render(campaign, '2026-12-23T12:00:00+00:00')

    assert 'montant / upload' in text and 'descendant / download' in text
    assert 'x10 descendant / download' in text


def test_a_slow_server_is_not_blamed_on_the_box(tmp_path, monkeypatch, fake_popen):
    def slow_server(cmd):
        output = answer(cmd)
        if '-u' in cmd and '-R' in cmd:
            return {'stdout': output['stdout'].replace('"bits_per_second": 2000000.0',
                                                       '"bits_per_second": 1000000.0')}
        return output

    fake_popen(slow_server)
    box = Box(tmp_path, monkeypatch)

    steps = attempt(box.run(box.create()), 'T2')['steps']

    assert steps[4]['inconclusive_reasons'] == ['server_limited']
    assert steps[0]['inconclusive_reasons'] == []


def test_the_announced_duration_covers_both_directions():
    assert plan.estimated_seconds(['T1']) >= 500
