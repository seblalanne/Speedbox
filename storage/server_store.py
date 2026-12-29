# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Saved iperf3 servers: kept in config/ (a Docker volume), taken over from earlier versions.

Earlier versions rewrote the Git-tracked `servers.json` next to the application. That file is
now only read, once, and must never change upstream: a change would make `git pull` fail.
"""
import json
import logging
import os
import stat
import tempfile
from typing import NamedTuple

DEFAULT_MODE = 0o644
# Where `update_repo` of the install scripts sets the earlier list aside, relative to config/.
PENDING_UPDATE = os.path.join('backup-pending', 'servers.json')

# What `servers.json` holds when no earlier version has rewritten it.
LEGACY_SHIPPED = [
    {'name': 'France', 'host': 'ping.online.net', 'port': 5200, 'favorite': False},
    {'name': 'France', 'host': 'iperf3.moji.fr', 'port': 5200, 'favorite': True},
    {'name': 'France', 'host': 'speedtest.milkywan.fr', 'port': 9200, 'favorite': False},
]


class Paths(NamedTuple):
    user: str
    legacy: str
    default: str


class ServerListError(Exception):
    """A list exists but cannot be read: it is left as it is for the user to repair."""


def _read(path):
    """The list stored in `path`, None without such a file."""
    try:
        with open(path, encoding='utf-8') as handle:
            servers = json.load(handle)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        raise ServerListError(f'{path}: {error}') from error
    if not isinstance(servers, list) or not all(isinstance(s, dict) for s in servers):
        raise ServerListError(f'{path}: not a list of servers')
    return servers


def _status(path):
    try:
        return os.stat(path)
    except FileNotFoundError:
        return None


def _write(path, servers, like):
    """Replace `path` in one step, with the permissions and owner of `like` when it exists."""
    target = os.path.realpath(path)
    folder = os.path.dirname(target)
    os.makedirs(folder, exist_ok=True)
    previous = _status(like)
    handle, temporary = tempfile.mkstemp(dir=folder, prefix='servers-', suffix='.tmp')
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as out:
            json.dump(servers, out, indent=2)
            out.flush()
            os.fchmod(out.fileno(), stat.S_IMODE(previous.st_mode) if previous else DEFAULT_MODE)
            if previous and os.geteuid() == 0:
                os.fchown(out.fileno(), previous.st_uid, previous.st_gid)
            os.fsync(out.fileno())
        os.replace(temporary, target)
    except BaseException:
        os.unlink(temporary)
        raise


def _first_list(paths):
    """The list of an earlier version if it was edited, else the shipped one, with its file."""
    # Set aside by an update that was interrupted before putting it back: it comes first.
    pending = os.path.join(os.path.dirname(paths.user), PENDING_UPDATE)
    unreadable = None
    for source in (pending, paths.legacy):
        try:
            servers = _read(source)
        except ServerListError as error:
            if source != pending:
                raise
            unreadable = error
            continue
        if servers is not None and servers != LEGACY_SHIPPED:
            if unreadable:
                logging.getLogger(__name__).warning('copy set aside ignored: %s', unreadable)
            return servers, source
    if unreadable:  # it may be the only copy of the user's list
        raise unreadable
    return _read(paths.default), paths.default


def load(paths):
    """The saved servers; the first call creates the user's file."""
    servers = _read(paths.user)
    if servers is not None:
        return servers
    servers, source = _first_list(paths)
    if servers is None:
        return []
    try:
        _write(paths.user, servers, like=source)
    except OSError as error:
        logging.getLogger(__name__).warning('server list not copied to %s: %s', paths.user, error)
    return servers


def save(paths, servers):
    _write(paths.user, servers, like=os.path.realpath(paths.user))
