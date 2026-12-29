# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Read and rewrite one interface of /etc/network/interfaces (see interfaces(5)).

Only the IPv4 stanza of that interface is touched, in the main file or in the one included
file that defines it (DietPi keeps eth0 in interfaces.d). When the files cannot be followed or
understood well enough, nothing is written and the caller is told so.
"""
import glob
import os
import re
import shutil
import stat
import tempfile
from fnmatch import fnmatch
from typing import NamedTuple

from core.validation import ValidationError

NOT_SAVED = 'srv.net_not_saved'
ENCODING = {'encoding': 'utf-8', 'errors': 'surrogateescape'}
STANZA = re.compile(r'(iface|mapping|auto|allow-\S+|source|source-dir|source-directory'
                    r'|rename|no-auto-down|no-scripts|template)$')
BOOT_KEYWORDS = ('auto', 'allow-auto', 'allow-hotplug')
SOURCE_DIRECTORIES = ('source-dir', 'source-directory')
# Names that `source-directory` reads.
DIRECTORY_ENTRY = re.compile(r'[A-Za-z0-9_-]+$')
# A `source` path is expanded by a shell-like syntax; only plain wildcards are followed here.
SHELL_EXPANSION = re.compile(r'[$`~{\\"\']')
# What describes an address: replaced as a whole, the other options stay.
ADDRESS_OPTIONS = ('address', 'netmask', 'gateway', 'dns-nameservers', 'broadcast', 'network')
METHODS = ('static', 'dhcp')
IFUP = 'ifup'
PROC_DIR = '/proc'
# Options of a bridge or a bond: its members must not get an address of their own.
MEMBER_OPTIONS = ('bridge_ports', 'bridge-ports', 'bond-slaves', 'bond_slaves', 'slaves')


class Files(NamedTuple):
    main: list
    included: list  # the lines of each file reached through `source`
    complete: bool  # False when some included file could not be followed or read
    paths: list  # where each included file was read from


class Saved(NamedTuple):
    path: str  # the file that was rewritten
    previous: bytes


def _words(line):
    stripped = line.strip()
    return [] if stripped.startswith('#') else stripped.split()


def _starts_stanza(line):
    words = _words(line)
    return bool(words) and STANZA.match(words[0]) is not None


def _read(path):
    with open(path, **ENCODING) as handle:
        return handle.read().splitlines(keepends=True)


def _sourced_paths(words, directory):
    """The files named by one `source` or `source-directory` line."""
    for word in words[1:]:
        if SHELL_EXPANSION.search(word):
            raise OSError(f'cannot follow {word}')
        pattern = os.path.join(directory, word)
        for match in sorted(glob.glob(pattern)):
            if words[0] not in SOURCE_DIRECTORIES:
                yield match
                continue
            for name in sorted(os.listdir(match)):
                if DIRECTORY_ENTRY.match(name):
                    yield os.path.join(match, name)


def load(path):
    """The main file and everything it includes; OSError when the main file is unreadable."""
    main = _read(path)
    seen = {os.path.realpath(path)}
    pending = [(path, main)]
    included = []
    paths = []
    complete = True
    while pending:
        current, lines = pending.pop(0)
        for words in map(_words, lines):
            if not words or words[0] not in ('source', *SOURCE_DIRECTORIES):
                continue
            try:
                for child in _sourced_paths(words, os.path.dirname(current)):
                    if os.path.realpath(child) not in seen:
                        seen.add(os.path.realpath(child))
                        content = _read(child)
                        included.append(content)
                        paths.append(child)
                        pending.append((child, content))
            except OSError:
                complete = False
    return Files(main, included, complete, paths)


def _headers(lines, interface):
    """Positions of the stanzas configuring the IPv4 side of this interface."""
    found = []
    for index, words in enumerate(map(_words, lines)):
        if words[:2] == ['iface', interface] and words[2:3] != ['inet6']:
            found.append(index)
    return found


def _stanza_end(lines, start):
    return next((index for index in range(start + 1, len(lines))
                 if _starts_stanza(lines[index])), len(lines))


def read_settings(path, interface):
    """(method, {option: value}) of the interface, or (None, {}) when nothing defines it."""
    try:
        files = load(path)
    except OSError:
        return None, {}
    for lines in (files.main, *files.included):
        for start in _headers(lines, interface):
            header = _words(lines[start])
            if len(header) < 4:
                continue
            options = {}
            for words in map(_words, lines[start + 1:_stanza_end(lines, start)]):
                if len(words) > 1:
                    options.setdefault(words[0], ' '.join(words[1:]))
            return header[3], options
    return None, {}


def _takes_as_member(words, interface):
    """True when a bridge or bond option names the interface, or may name it."""
    return (words[:1] != [] and words[0] in MEMBER_OPTIONS
            and any(word in ('all', 'regex', 'noregex') or fnmatch(interface, word)
                    for word in words[1:]))


def _network_manager_runs():
    for path in glob.glob(os.path.join(PROC_DIR, '[0-9]*', 'comm')):
        try:
            if _read(path) == ['NetworkManager\n']:
                return True
        except OSError:  # the process has ended meanwhile
            continue
    return False


def _can_add_a_stanza():
    """A new stanza is only honoured where ifupdown is there and alone in charge."""
    return shutil.which(IFUP) is not None and not _network_manager_runs()


def _is_safe(files, interface):
    every = (files.main, *files.included)
    lines = [line for content in every for line in content]
    # Comments and trailing blanks included: refused when in doubt.
    continued = any(line.rstrip().endswith('\\') for line in lines)
    mapped = any(words[:1] == ['mapping'] and any(fnmatch(interface, p) for p in words[1:])
                 for words in map(_words, lines))
    enslaved = any(_takes_as_member(words, interface) for words in map(_words, lines))
    found = [(content, start) for content in every for start in _headers(content, interface)]
    if not files.complete or continued or mapped or enslaved or len(found) > 1:
        return False
    if not found:
        return _can_add_a_stanza()
    content, start = found[0]
    header = _words(content[start])
    return len(header) == 4 and header[2] == 'inet' and header[3] in METHODS


def _defining_file(files, interface):
    """Position in `included` of the file that defines the interface; None for the main one."""
    return next((index for index, content in enumerate(files.included)
                 if _headers(content, interface)), None)


def _starts_at_boot(files, interface):
    return any(words[:1] and words[0] in BOOT_KEYWORDS and interface in words[1:]
               for content in (files.main, *files.included)
               for words in map(_words, content))


def _ended(lines):
    """The same lines, the last one terminated."""
    if not lines or lines[-1].endswith('\n'):
        return list(lines)
    return [*lines[:-1], lines[-1] + '\n']


def rewrite(files, interface, method, options):
    """The new content of the file that defines the interface (the main one by default)."""
    index = _defining_file(files, interface)
    lines = _ended(files.main if index is None else files.included[index])
    headers = _headers(lines, interface)
    start = headers[0] if headers else len(lines)
    end = _stanza_end(lines, start) if headers else len(lines)
    body = lines[start + 1:end]
    replaced = [line for line in body if _words(line)[:1] and _words(line)[0] in ADDRESS_OPTIONS]
    indented = replaced or [line for line in body if _words(line)]
    indent = re.match(r'[ \t]*', indented[0])[0] if indented else ''
    stanza = [] if _starts_at_boot(files, interface) else [f'allow-hotplug {interface}\n']
    stanza.append(f'iface {interface} inet {method}\n')
    stanza.extend(f'{indent}{option}\n' for option in options)
    stanza.extend(line for line in body if line not in replaced)
    before = lines[:start]
    if not headers and before and before[-1].strip():
        before = [*before, '\n']
    return ''.join([*before, *stanza, *lines[end:]])


def _write_atomically(path, data, like):
    """Replace a file as a whole, with the mode and the owner of `like`."""
    directory = os.path.dirname(os.path.abspath(path))
    handle, temporary = tempfile.mkstemp(prefix='.interfaces-', suffix='.tmp', dir=directory)
    try:
        with os.fdopen(handle, 'wb') as output:
            os.fchown(output.fileno(), like.st_uid, like.st_gid)
            os.fchmod(output.fileno(), stat.S_IMODE(like.st_mode))
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def restore(saved):
    """Put a previous content back, through a symbolic link if there is one."""
    target = os.path.realpath(saved.path)
    _write_atomically(target, saved.previous, os.stat(target))


def writable(path, interface):
    """What `save` would work on; ValidationError when it could not write safely."""
    try:
        files = load(path)
    except OSError as error:
        raise ValidationError(NOT_SAVED) from error
    if not _is_safe(files, interface):
        raise ValidationError(NOT_SAVED)
    return files


def save(path, interface, method, options):
    """Write the IPv4 settings of the interface and return what is needed to undo it.

    The previous file is copied to `.bak`, and the one found the first time to
    `.speedbox-orig`, both beside the main file: a copy left beside an included file
    could be included too and define the interface twice. `options` are lines made of
    already validated values.
    """
    files = writable(path, interface)
    content = rewrite(files, interface, method, options).encode(**ENCODING)
    index = _defining_file(files, interface)
    target, copy = path, path
    if index is not None:
        target = files.paths[index]
        copy = f'{path}.{os.path.basename(target)}'
    with open(target, 'rb') as handle:
        previous = handle.read()
    status = os.stat(target)
    if not os.path.lexists(copy + '.speedbox-orig'):
        _write_atomically(copy + '.speedbox-orig', previous, status)
    _write_atomically(copy + '.bak', previous, status)
    _write_atomically(os.path.realpath(target), content, status)
    return Saved(target, previous)
