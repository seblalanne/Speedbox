"""The CI refuses new ruff remarks, without asking to fix the existing ones."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('ruff_baseline', ROOT / 'tools/ruff_baseline.py')
ruff_baseline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ruff_baseline)


def remark(name, code, line=1):
    return {'filename': str(ROOT / name), 'code': code, 'message': code,
            'location': {'row': line}}


@pytest.fixture
def frozen(tmp_path, monkeypatch):
    path = tmp_path / 'baseline.json'
    path.write_text(json.dumps({'app.py BLE001': 1}))
    monkeypatch.setattr(ruff_baseline, 'BASELINE', path)
    return path


@pytest.mark.parametrize(('found', 'status'), [
    ([remark('app.py', 'BLE001', 900)], 0),
    ([], 0),
    ([remark('app.py', 'BLE001'), remark('app.py', 'BLE001', 2)], 1),
    ([remark('app.py', 'F401')], 1),
    ([remark('jobs.py', 'BLE001')], 1),
])
def test_only_a_new_remark_fails(frozen, monkeypatch, found, status):
    monkeypatch.setattr(ruff_baseline, 'remarks', lambda: found)
    assert ruff_baseline.main([]) == status


def test_update_freezes_the_current_remarks(frozen, monkeypatch):
    monkeypatch.setattr(ruff_baseline, 'remarks', lambda: [remark('jobs.py', 'S110')])
    assert ruff_baseline.main(['--update']) == 0
    assert json.loads(frozen.read_text()) == {'jobs.py S110': 1}
