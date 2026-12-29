"""Lot 2: UTC timestamps, history sorted by date, old results still readable."""
import json
import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from storage import results_store

ROOT = Path(__file__).parent.parent


def write(directory, name, record):
    (directory / name).write_text(record if isinstance(record, str) else json.dumps(record))


def test_saves_an_iso_8601_utc_timestamp_without_touching_the_input(tmp_path):
    data = {'a': 1}

    filename, record = results_store.save(str(tmp_path), 'ping', data)

    assert data == {'a': 1}
    assert datetime.fromisoformat(record['timestamp']).utcoffset() == timedelta(0)
    assert json.loads((tmp_path / filename).read_text()) == record
    assert filename.startswith('ping_') and filename.endswith('Z.json')


def test_sorts_by_date_not_by_name(tmp_path):
    write(tmp_path, 'a.json', {'n': 'newest', 'timestamp': '2026-03-01T00:00:00+00:00'})
    write(tmp_path, 'z.json', {'n': 'oldest', 'timestamp': '2024-01-01T00:00:00'})
    write(tmp_path, 'm.json', {'n': 'middle', 'timestamp': '2025-06-01T12:00:00.123456'})

    assert [r['n'] for r in results_store.load(str(tmp_path))] == ['newest', 'middle', 'oldest']
    assert [r['n'] for r in results_store.load(str(tmp_path), limit=1)] == ['newest']


@pytest.mark.parametrize('extra', [{}, {'timestamp': 'yesterday'}, {'timestamp': 12}])
def test_a_result_without_a_usable_date_is_sorted_by_file_time(tmp_path, extra):
    write(tmp_path, 'old.json', {'n': 'no date', **extra})
    os.utime(tmp_path / 'old.json', (0, 0))
    write(tmp_path, 'new.json', {'n': 'dated', 'timestamp': '2020-01-01T00:00:00'})

    assert [r['n'] for r in results_store.load(str(tmp_path))] == ['dated', 'no date']


def test_ignores_unreadable_files(tmp_path):
    write(tmp_path, 'broken.json', '{')
    write(tmp_path, 'list.json', [1])
    (tmp_path / 'binary.json').write_bytes(b'\xff\xfe\x00')
    write(tmp_path, 'note.txt', 'x')

    assert results_store.load(str(tmp_path)) == []
    assert results_store.load(str(tmp_path / 'missing')) == []


def test_old_mtr_results_are_classified_with_the_current_rule(tmp_path):
    hubs = [{'hop': 1, 'loss': 0, 'avg': 1},
            {'hop': 2, 'loss': 60, 'avg': 80, 'loss_class': 'critical', 'spike': True},
            {'hop': 3, 'loss': 0, 'avg': 2}]
    write(tmp_path, 'a.json', {'hubs': hubs})

    [record] = results_store.load(str(tmp_path))

    assert (record['hubs'][1]['loss_class'], record['hubs'][1]['spike']) == ('good', False)
