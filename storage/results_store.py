# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Result files: one JSON file per test, dated in UTC, listed newest first."""
import json
import os
import re
import time
from datetime import datetime, timezone

from measure.mtr_tools import classify_hubs

HISTORY_LIMIT = 200
RAW_KEY = 'iperf3'
# Room left in the 255 bytes of a file name for the kind, the date and the step.
MAX_NAME_LENGTH = 80
# A long history is read in turns, so that the other requests are still answered.
FILES_PER_PAUSE = 50
PAUSE_SECONDS = 0.001
_FILE_NAME = re.compile(r'[A-Za-z0-9_-]+\.json')


def utc_now():
    return datetime.now(timezone.utc)


def save(results_dir, test_type, data, test_name='', kind='', suffix=''):
    """Write a copy of `data` with its date and type; return (file name, record)."""
    now = utc_now()
    record = {**data, 'timestamp': now.isoformat(), 'test_type': test_type}
    parts = [re.sub(r'[^a-zA-Z0-9_-]', '_', test_name[:MAX_NAME_LENGTH]), kind or test_type,
             now.strftime('%Y%m%d_%H%M%SZ')]
    filename = '_'.join(part for part in parts if part) + suffix + '.json'
    with open(os.path.join(results_dir, filename), 'w') as f:
        json.dump(record, f, indent=2)
    return filename, record


def _date_of(record, path):
    """Seconds since the epoch. Older results hold a local time without offset."""
    try:
        return datetime.fromisoformat(record['timestamp']).timestamp()
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return os.path.getmtime(path)


def _read(path):
    """(date, record) of a result file, or None when it cannot be read."""
    try:
        with open(path, 'r') as f:
            record = json.load(f)
        if not isinstance(record, dict):
            return None
        return _date_of(record, path), record
    except (OSError, ValueError):
        return None


def _current(record):
    """The record with its MTR hops judged by the current rule; the file is not changed."""
    loaded = record.get('loaded_mtr')
    if isinstance(loaded, dict):
        record = {**record, 'loaded_mtr': _current(loaded)}
    hubs = record.get('hubs')
    return {**record, 'hubs': classify_hubs(hubs)} if isinstance(hubs, list) else record


def _listed(results_dir, name):
    """(date, list entry) of a file: its name is added and the raw report left out."""
    entry = _read(os.path.join(results_dir, name))
    if entry is None:
        return None
    date, record = entry
    summary = {key: value for key, value in record.items() if key != RAW_KEY}
    return date, {**summary, 'file': name}


# {folder: {name: (version of the file, list entry)}}; a folder is replaced as a whole.
_cache = {}


def _version(path):
    try:
        status = os.stat(path)
    except OSError:
        return None
    return status.st_ino, status.st_size, status.st_mtime_ns


def _entries(results_dir):
    """(date, list entry) of every result; a file is only read again once it has changed."""
    known, seen = _cache.get(results_dir, {}), {}
    names = [name for name in os.listdir(results_dir) if name.endswith('.json')]
    for number, name in enumerate(names, 1):
        version = _version(os.path.join(results_dir, name))
        kept = known.get(name)
        if kept is None or kept[0] != version:
            kept = version, _listed(results_dir, name)
        seen[name] = kept
        if number % FILES_PER_PAUSE == 0:
            time.sleep(PAUSE_SECONDS)
    _cache[results_dir] = seen
    return [entry for _, entry in seen.values() if entry is not None]


def load(results_dir, limit=HISTORY_LIMIT):
    if not os.path.exists(results_dir):
        return []
    ordered = sorted(_entries(results_dir), key=lambda entry: entry[0], reverse=True)
    return [{**_current(record)} for _, record in ordered[:limit]]


def load_one(results_dir, filename):
    """The full result stored in `filename`, or None; no path is accepted."""
    if not _FILE_NAME.fullmatch(filename):
        return None
    entry = _read(os.path.join(results_dir, filename))
    return None if entry is None else _current(entry[1])
