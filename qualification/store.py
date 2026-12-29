# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Campaign files: `<results>/campaigns/<id>/campaign.json` and the raw outputs in `raw/`.

`campaign.json` is replaced atomically, so a power cut leaves the previous version.
"""
import json
import logging
import os
import re
import secrets
import shutil

from qualification import model
from storage import results_store

FOLDER = 'campaigns'
STATE_FILE = 'campaign.json'
RAW_FOLDER = 'raw'
_ID = re.compile(r'\d{8}T\d{6}Z-[0-9a-f]{4}')
_RAW_NAME = re.compile(r'[A-Za-z0-9_-][A-Za-z0-9._-]{0,199}')
_LOG = logging.getLogger(__name__)


def _fsync_directory(path):
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _write_atomically(path, text):
    temporary = f'{path}.tmp'
    try:
        with open(temporary, 'w') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)
    _fsync_directory(os.path.dirname(path))


def _is_partial(campaign):
    """Whether something has been measured; a damaged file holds nothing."""
    lines = campaign.get('lines')
    return isinstance(lines, list) and any(
        isinstance(line, dict) and bool(line.get('attempts')) for line in lines)


def _entry(campaign):
    context = campaign.get('context')
    reference = context.get('circuit_ref') if isinstance(context, dict) else None
    return {'id': campaign['id'], 'status': campaign.get('status'),
            'created_at': campaign.get('created_at'), 'circuit_ref': reference,
            'partial': _is_partial(campaign)}


def is_campaign_id(value):
    return isinstance(value, str) and _ID.fullmatch(value) is not None


class Store:
    def __init__(self, results_dir):
        """`results_dir` is called at each use."""
        self._results_dir = results_dir

    def root(self):
        return os.path.join(self._results_dir(), FOLDER)

    def directory(self, campaign_id):
        """Folder of a campaign, or None for anything that is not an identifier."""
        if not is_campaign_id(campaign_id):
            return None
        return os.path.join(self.root(), campaign_id)

    def create(self, campaign):
        stamp = results_store.utc_now().strftime('%Y%m%dT%H%M%SZ')
        created = {'id': f'{stamp}-{secrets.token_hex(2)}', **campaign}
        os.makedirs(os.path.join(self.directory(created['id']), RAW_FOLDER))
        self.save(created)
        return created

    def save(self, campaign):
        path = os.path.join(self.directory(campaign['id']), STATE_FILE)
        _write_atomically(path, json.dumps(campaign, indent=2))

    def load(self, campaign_id):
        """None when there is no campaign of that identifier, or its file cannot be read."""
        directory = self.directory(campaign_id)
        if directory is None:
            return None
        try:
            with open(os.path.join(directory, STATE_FILE), 'r') as f:
                campaign = json.load(f)
        except OSError:
            return None
        except ValueError:
            campaign = None
        if not isinstance(campaign, dict) or campaign.get('id') != campaign_id:
            _LOG.warning('campaign %s could not be recovered: unreadable state file',
                         campaign_id)
            return None
        return campaign

    def _all(self):
        try:
            names = os.listdir(self.root())
        except OSError:
            return []
        return [c for c in map(self.load, sorted(names, reverse=True)) if c]

    def list(self):
        """Newest first."""
        return [_entry(campaign) for campaign in self._all()]

    def delete(self, campaign_id):
        directory = self.directory(campaign_id)
        if directory is None or not os.path.isdir(directory):
            return False
        shutil.rmtree(directory)
        return True

    def write_raw(self, campaign_id, name, content):
        """Keep an output as received; return its path inside the campaign."""
        if not _RAW_NAME.fullmatch(name):
            raise ValueError(f'unsafe file name: {name!r}')
        folder = os.path.join(self.directory(campaign_id), RAW_FOLDER)
        stem, extension = os.path.splitext(name)
        candidate, number = name, 1
        while os.path.exists(os.path.join(folder, candidate)):
            number += 1
            candidate = f'{stem}-{number}{extension}'
        with open(os.path.join(folder, candidate), 'x') as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        return f'{RAW_FOLDER}/{candidate}'

    def interrupt_running(self, at):
        """After a restart, nothing is running any more; nothing is started again.

        It runs before the server listens: a damaged campaign or a full disk is logged.
        """
        for campaign in self._all():
            try:
                if campaign.get('status') == 'running':
                    recovered = model.interrupted(campaign)
                    self.save(model.add_event(recovered, at, 'restart_recovery'))
            except (OSError, KeyError, TypeError, ValueError):
                _LOG.exception('campaign %s could not be recovered', campaign.get('id'))
