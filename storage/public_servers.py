# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Public iperf3 server list: read from iperf.fr, kept fresh, used for port ranges."""
import json
import logging
import os
import re
from datetime import datetime, timedelta
from html import unescape

from core.validation import (
    DEFAULT_IPERF_PORT,
    PortRange,
    parse_host,
    parse_port,
    parse_port_range,
)

SOURCE_URL = 'https://iperf.fr/iperf-servers.php'
MAX_AGE = timedelta(days=1)
RETRY_SECONDS = 300
CHECK_SECONDS = 3600
_TIME_FORMAT = '%Y-%m-%d %H:%M:%S'
# Outside config/, so that a new image or a `git pull` also updates it.
SHIPPED_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'defaults',
                            'public_servers.json')
_SKIPPED_REGIONS = ('Africa', 'Oceania')
# The page writes "5200 TCP/UDP to 5209 TCP/UDP": protocol names may sit between the numbers.
_PORTS = re.compile(r'(\d+)(?:(?:\s|TCP|UDP|/)*(?:-|\u2013|to)\s*(\d+))?')


def _clean_html(text):
    """Remove HTML tags and clean whitespace."""
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', text)).strip()


def _public_ports(text):
    """`port`, plus `port_end` for a range; the default port when none can be read."""
    match = _PORTS.search(unescape(text))
    first = parse_port(match.group(1)) if match else None
    if first is None:
        return {'port': DEFAULT_IPERF_PORT}
    ports = parse_port_range(f'{first}-{match.group(2)}') if match.group(2) else None
    if ports is None or ports.first == ports.last:
        return {'port': first}
    return {'port': first, 'port_end': ports.last}


def _row_servers(cells, region):
    """One entry per host name of a table row."""
    hosts = re.split(r'<br\s*/?>', cells[0])
    places = re.split(r'<br\s*/?>', cells[1])
    shared = {
        'datacenter': _clean_html(cells[2]), 'speed': _clean_html(cells[4]),
        'ip_version': _clean_html(cells[7]) if len(cells) > 7 else '',
    }
    ports = _public_ports(_clean_html(cells[6]))
    for index, raw in enumerate(hosts):
        hostname = _clean_html(raw)
        if '.' not in hostname or parse_host(hostname) is None:
            continue
        place = places[index] if index < len(places) else places[-1]
        yield {'hostname': hostname, **ports, 'location': _clean_html(place),
               'region': region, **shared}


def parse_iperf_servers(html):
    """Parse iperf.fr/iperf-servers.php HTML table."""
    tables = re.findall(r'<table[^>]*>(.*?)</table>', html, re.DOTALL)
    if not tables:
        return []
    servers, region = [], ''
    for row in re.findall(r'<tr[^>]*>(.*?)</tr>', tables[0], re.DOTALL):
        cells = re.findall(r'<td[^>]*>(.*?)</td>', row, re.DOTALL)
        if not cells:
            text = re.sub(r'<[^>]+>', '', row).strip()
            if text and 'iPerf3 server' not in text:
                region = text
        elif len(cells) >= 7 and region not in _SKIPPED_REGIONS:
            servers.extend(_row_servers(cells, region))
    return servers


def _cache_path(path):
    """Downloaded list, apart from the shipped file so that an update of the code still applies."""
    root, extension = os.path.splitext(path)
    return f'{root}.cache{extension}'


def load(path):
    """Downloaded list, else the shipped one, else the file of an earlier version, else none."""
    for candidate in (_cache_path(path), SHIPPED_FILE, path):
        try:
            with open(candidate) as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get('servers'), list):
            return data
    return {'servers': [], 'updated': None}


def refresh(path, fetch, now):
    """Download and store the list; return its size, 0 leaving the previous one."""
    servers = parse_iperf_servers(fetch())
    if not servers:
        return 0
    target = _cache_path(path)
    with open(f'{target}.tmp', 'w') as f:
        json.dump({'updated': now.strftime(_TIME_FORMAT), 'source': SOURCE_URL,
                   'servers': servers}, f, indent=2)
    os.replace(f'{target}.tmp', target)
    return len(servers)


def is_stale(path, now):
    try:
        updated = datetime.strptime(load(path).get('updated') or '', _TIME_FORMAT)
    except (ValueError, TypeError):
        return True
    return now - updated > MAX_AGE


def keep_fresh(path, fetch, sleep, clock=datetime.now, running=lambda: True):
    """Refresh a list older than a day; try again shortly while Internet is not reachable."""
    while running():
        delay = CHECK_SECONDS
        try:
            if is_stale(path, clock()) and not refresh(path, fetch, clock()):
                delay = RETRY_SECONDS
        except (OSError, ValueError, TypeError) as error:  # network, disk or unreadable page
            logging.getLogger(__name__).info('server list not refreshed: %s', error)
            delay = RETRY_SECONDS
        sleep(delay)


def widen(path, host, ports):
    """A single port of a listed server becomes the rest of the announced range."""
    if ports.first != ports.last:
        return ports
    for server in load(path)['servers']:
        if not isinstance(server, dict) or server.get('hostname') != host:
            continue
        first, last = parse_port(server.get('port')), parse_port(server.get('port_end'))
        if first is not None and last is not None and first <= ports.first < last:
            return PortRange(ports.first, last)
    return ports


def with_range(path, server):
    """Copy of a saved server, with `port_end` when the public list announces a range."""
    port = parse_port(server.get('port', DEFAULT_IPERF_PORT))
    if port is None or 'port_end' in server:
        return server
    ports = widen(path, server.get('host'), PortRange(port, port))
    return server if ports.last == port else {**server, 'port': port, 'port_end': ports.last}
