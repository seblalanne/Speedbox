# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""List of test servers: shipped with the package, replaceable from the config directory."""
import json
import os
from dataclasses import dataclass

from core.validation import ValidationError, parse_host, parse_port_range
from measure.iperf_ports import ports_text
from qualification.plan import TARGET_SLOTS

DEFAULT_FILE = os.path.join(os.path.dirname(__file__), 'targets_default.json')
OVERRIDE_NAME = 'qualification_targets.json'


@dataclass(frozen=True)
class Endpoint:
    host: str
    ports: object


@dataclass(frozen=True)
class Target:
    id: str
    host: str
    ports: object
    udp: bool
    verified_on: str = None
    fallback: Endpoint = None


@dataclass(frozen=True)
class Catalog:
    targets: tuple
    defaults: dict

    def get(self, target_id):
        """The target of that identifier, only if it supports UDP."""
        return next((t for t in self.targets if t.id == target_id and t.udp), None)


def _endpoint(entry):
    host, ports = parse_host(entry.get('host')), parse_port_range(entry.get('ports'))
    if host is None or ports is None:
        raise ValueError('invalid host or ports')
    return Endpoint(host, ports)


def _target(entry):
    endpoint = _endpoint(entry)
    fallback = entry.get('fallback')
    return Target(str(entry['id']), endpoint.host, endpoint.ports, entry.get('udp') is True,
                  entry.get('verified_on'), _endpoint(fallback) if fallback else None)


def _catalog(data):
    found = tuple(_target(entry) for entry in data['targets'])
    catalog = Catalog(found, {slot: data['defaults'][slot] for slot in TARGET_SLOTS})
    if not found:
        raise ValueError('no target')
    return catalog


def load_catalog(config_dir):
    override = os.path.join(config_dir, OVERRIDE_NAME)
    path = override if os.path.isfile(override) else DEFAULT_FILE
    try:
        with open(path, 'r') as f:
            return _catalog(json.load(f))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise ValidationError('srv.qualif_targets_invalid') from error


def public_list(catalog):
    """What the page may propose."""
    return [{'id': t.id, 'host': t.host, 'ports': ports_text(t.ports.first, t.ports.last),
             'verified_on': t.verified_on,
             'fallback': t.fallback and {'host': t.fallback.host,
                                         'ports': ports_text(t.fallback.ports.first,
                                                             t.fallback.ports.last)}}
            for t in catalog.targets if t.udp]
