# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""VLANs made in the interface: `ip link` settings are gone after a reboot, so they are kept."""
import json

from core.private_files import write_private


class VlanListError(Exception):
    """The list exists but cannot be read: it is left as it is for the user to repair."""


def load(path):
    try:
        with open(path, encoding='utf-8') as handle:
            vlans = json.load(handle)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as error:
        raise VlanListError(f'{path}: {error}') from error
    if not isinstance(vlans, list):
        raise VlanListError(f'{path}: not a list of VLANs')
    return vlans


def _split(vlans, interface, vlan_id):
    """(the entry of this VLAN or None, every other entry)."""
    def is_it(entry):
        return (isinstance(entry, dict) and entry.get('interface') == interface
                and entry.get('vlan_id') == vlan_id)

    return next(filter(is_it, vlans), None), [entry for entry in vlans if not is_it(entry)]


def _save(path, vlans):
    write_private(path, json.dumps(vlans, indent=2).encode())


def remember(path, interface, vlan_id, address):
    """Add or replace a VLAN; without an address, the one already kept stays."""
    previous, others = _split(load(path), interface, vlan_id)
    kept = address or (previous or {}).get('ip')
    _save(path, [*others, {'interface': interface, 'vlan_id': vlan_id, 'ip': kept}])


def forget(path, interface, vlan_id):
    """Remove a VLAN; True when it was in the list."""
    previous, others = _split(load(path), interface, vlan_id)
    if previous is None:
        return False
    _save(path, others)
    return True
