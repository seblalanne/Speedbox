# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Name and AS number of the addresses seen on a path, asked while it is being traced.

`mtr --raw` gives no AS number, and a name only for a hop that answers again. Asking the
DNS sends no probe: it neither lengthens the trace nor loads the routers.
"""
import ipaddress
import re
import subprocess
import threading
import time

QUERY_TIMEOUT_SECONDS = 2
# How long a finished trace waits for answers still missing.
WAIT_SECONDS = 2
_ZONES = {4: ('.in-addr.arpa', '.origin.asn.cymru.com'),
          6: ('.ip6.arpa', '.origin6.asn.cymru.com')}
_AS_NUMBER = re.compile(r'AS\d+')
# The answers of one AS are always the same: kept as long as the service runs.
_OWNERS = {}
OWNER_MAX_LENGTH = 80


def _dig(*question):
    """The lines the DNS answers, none when it does not; dig is killed after the delay."""
    command = ['dig', '+short', f'+time={QUERY_TIMEOUT_SECONDS}', '+tries=1', *question]
    try:
        answer = subprocess.run(command, capture_output=True, text=True, check=False,
                                timeout=QUERY_TIMEOUT_SECONDS + 1)
    except (OSError, subprocess.TimeoutExpired):
        return []
    lines = [line for line in answer.stdout.splitlines() if line and not line.startswith(';')]
    return [line.strip() for line in lines]


def name_of(address):
    """The reverse DNS name, or None. Not `gethostbyaddr`: it has no delay."""
    try:
        ipaddress.ip_address(address)
    except ValueError:
        return None
    # A delegated reverse zone answers the alias first, and the name last.
    answers = _dig('-x', address)
    return (answers[-1].rstrip('.') or None) if answers else None


def _question(address):
    """The TXT name that mtr itself asks; None for an address that has no origin AS."""
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return None
    if not parsed.is_global:
        return None
    reverse_zone, origin_zone = _ZONES[parsed.version]
    return parsed.reverse_pointer.removesuffix(reverse_zone) + origin_zone


def as_of(address):
    """'AS15169', or None when it is not known."""
    question = _question(address)
    if question is None:
        return None
    # "15169 | 8.8.8.0/24 | US | arin | 2023-12-28"
    answers = _dig('TXT', question)
    number = answers[0].strip('"').split('|')[0].split() if answers else []
    return f'AS{number[0]}' if number and number[0].isdigit() else None


def owner_of(as_number):
    """'PROXAD - Free SAS, FR' for 'AS12322', or None when the DNS does not say."""
    if not _AS_NUMBER.fullmatch(str(as_number)):
        return None
    if as_number not in _OWNERS:
        # "12322 | FR | ripencc | 1999-03-11 | PROXAD - Free SAS, FR"
        answers = _dig('TXT', f'{as_number}.asn.cymru.com')
        fields = answers[0].strip('"').split('|') if answers else []
        written = fields[4] if len(fields) >= 5 else ''
        # Many answers repeat the number in front of the name.
        written = written.strip().removeprefix(f'{as_number} - ')
        owner = ''.join(c for c in written if c.isprintable()).strip()[:OWNER_MAX_LENGTH]
        if not owner:
            return None
        _OWNERS[as_number] = owner
    return _OWNERS[as_number]


def with_known_owners(hubs):
    """Copies of the hops, with `as_name` where the owner of their `asn` is known."""
    return [{**hub, 'as_name': _OWNERS[hub['asn']]} if hub.get('asn') in _OWNERS else hub
            for hub in hubs]


def with_owners(hubs, wait=WAIT_SECONDS):
    """`with_known_owners` after asking the missing ones, `wait` seconds at most."""
    threads = [threading.Thread(target=owner_of, args=(as_number,), daemon=True)
               for as_number in {hub.get('asn') for hub in hubs if hub.get('asn')}]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + wait
    for thread in threads:
        thread.join(max(deadline - time.monotonic(), 0))
    return with_known_owners(hubs)


class Lookups:
    """One question per address, each in its own thread."""

    def __init__(self):
        self._asked = {}
        self._found = {}

    def _ask(self, address):
        name = name_of(address)
        # Told at once: the AS number may still be awaited when the trace ends.
        self._found[address] = (name, None)
        as_number = as_of(address)
        self._found[address] = (name, as_number)
        owner_of(as_number)

    def want(self, address):
        if address not in self._asked:
            thread = threading.Thread(target=self._ask, args=(address,), daemon=True)
            self._asked[address] = thread
            thread.start()

    def results(self, wait=0):
        """{address: (name, AS)} of the answers there are, after `wait` seconds at most."""
        deadline = time.monotonic() + wait
        for thread in self._asked.values():
            thread.join(max(deadline - time.monotonic(), 0))
        return dict(self._found)
