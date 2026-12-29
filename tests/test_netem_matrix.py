"""The network matrix, without Docker: its thresholds, its plan and what it removes."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools' / 'netem-matrix'))

import lab
import matrix
import runs
import verdict
from scenarios import SCENARIOS


def row(lost=10, total=8333, dropped=10, **more):
    return {'direction': 'upload', 'lost': [lost], 'total': [total], 'drops': [dropped], **more}


def test_a_run_close_to_tc_passes():
    assert verdict.failures(row(lost=26, dropped=10), SCENARIOS['loss']) == []


@pytest.mark.parametrize(('values', 'reason'), [
    (row(lost=0, dropped=80), 'gap -80'),
    (row(lost=28, dropped=10), 'gap +18'),
    (row(lost=None), 'unknown'),
    (row(total=None), 'unknown'),
    (row(total=100), '100 datagrams emitted'),
    (row(lost=0, dropped=0), 'not applied'),
    (row(exceeded=True, peak=19.0), 'false overshoot'),
    ({'error': 'bad json'}, 'bad json'),
])
def test_a_wrong_or_unknown_figure_fails(values, reason):
    assert reason in verdict.failures(values, SCENARIOS['loss'])[0]


def test_reordering_gets_a_wider_margin():
    assert verdict.failures(row(lost=30, dropped=0), SCENARIOS['reorder']) == []
    assert verdict.failures(row(lost=30, dropped=0), SCENARIOS['clean'])


def test_each_direction_of_a_two_way_run_is_judged():
    values = {'direction': 'bidir', 'lost': [80, 0], 'total': [8333, 8333], 'drops': [80, 90]}
    assert verdict.failures(values, SCENARIOS['bidir_loss'])[0].startswith('download')


FIGURES = {'total_packets': 300, 'lost_packets': 0}
UNKNOWN = {'total_packets': None, 'lost_packets': None}


@pytest.mark.parametrize(('kind', 'values', 'passes'), [
    ('recovered', {'outcome': 'measured', 'attempts': 2, 'figures': FIGURES}, True),
    ('recovered', {'outcome': 'measured', 'attempts': 1, 'figures': FIGURES}, False),
    ('recovered', {'outcome': 'measured', 'attempts': 2, 'figures': UNKNOWN}, False),
    ('recovered', {'outcome': 'failed', 'error': 'x'}, False),
    ('blocked', {'outcome': 'not_measured', 'figures': UNKNOWN}, True),
    ('blocked', {'outcome': 'not_measured', 'figures': {'lost_packets': 0}}, False),
    ('blocked', {'outcome': 'measured', 'figures': FIGURES}, False),
])
def test_a_lost_opening_is_measured_later_or_unknown(kind, values, passes):
    assert (verdict.opening_failures(values, kind) == []) is passes


def test_the_modes_cover_what_they_announce():
    quick = matrix.plan(matrix.parse_args([]))
    full = matrix.plan(matrix.parse_args(['--full']))
    assert (len(quick[0]), len(full[0])) == (4, 9)
    assert set(quick[1]) < set(full[1]) == set(SCENARIOS)
    assert matrix.plan(matrix.parse_args(['--scenario', 'clean']))[1:] == (['clean'], ())


@pytest.mark.parametrize(('name', 'streamed', 'expected'), [
    ('clean', True, ['--json-stream']),
    ('P4_clean', False, ['-J', '-P', '4']),
    ('bidir_clean', False, ['--bidir']),
])
def test_the_commands_are_those_of_the_application(name, streamed, expected):
    argv, is_streamed = runs.build_command('10.0.0.2', 'bidir' if 'bidir' in name else 'upload',
                                           SCENARIOS[name], True)
    assert is_streamed is streamed and set(expected) <= set(argv)


def test_an_unreadable_output_is_an_error_not_a_figure():
    done = SimpleNamespace(stdout='{', stderr='', returncode=1)
    assert runs.read_report(done, False, 'upload', SCENARIOS['clean']) == {'error': 'bad json'}


@pytest.fixture
def commands(monkeypatch):
    seen = []

    def fake(*args, **kwargs):
        seen.append(args)
        return SimpleNamespace(returncode=0, stdout='', stderr='')

    monkeypatch.setattr(lab, 'docker', fake)
    return seen


def test_only_what_was_created_is_removed_by_exact_name(commands):
    campaign = lab.Lab()
    campaign.open()
    name = campaign.start('c-v318-v312', 'v318')
    campaign.close()
    removals = [c for c in commands if c[0] == 'rm' or c[:2] == ('network', 'rm')]
    assert removals == [('rm', '-f', name), ('network', 'rm', campaign.network)]
    assert name.startswith(f'sbx-netem-{campaign.token}-')


def test_nothing_is_created_once_closed(commands):
    campaign = lab.Lab()
    campaign.close()
    with pytest.raises(lab.LabError):
        campaign.start('c', 'v318')
    assert commands == []


@pytest.mark.parametrize(('rows', 'status'), [
    ([{'failures': []}], 0), ([{'failures': ['gap']}], 1), ([], 1),
])
def test_the_exit_status_tells_a_failure(commands, monkeypatch, tmp_path, rows, status):
    monkeypatch.setattr(matrix, 'run_campaign', lambda *a: rows)
    assert matrix.main(['--output', str(tmp_path)]) == status


def test_a_lab_that_cannot_run_is_not_a_failure(monkeypatch, tmp_path):
    def broken(*args, **kwargs):
        raise OSError('no docker')

    monkeypatch.setattr(lab, 'docker', broken)
    monkeypatch.setattr(lab.Lab, 'close', lambda self: None)
    assert matrix.main(['--output', str(tmp_path)]) == matrix.EXIT_NO_LAB


def test_the_tool_stays_out_of_the_docker_image():
    assert 'tools/' in (ROOT / '.dockerignore').read_text().splitlines()
    copied = [line for line in (ROOT / 'Dockerfile').read_text().splitlines()
              if line.startswith('COPY')]
    assert not any('tools/' in line for line in copied)
