# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""The VLANs of the wired interface."""
import logging
import os

from core import settings
from core.validation import (
    ValidationError,
    parse_interface_address,
    parse_interface_name,
    parse_vlan_id,
)
from netconfig import readings, vlan_store
from netconfig.ip_command import replace_address, run_ip

_log = logging.getLogger(__name__)


def vlan_target(data):
    """Return (parent interface, VLAN id), both validated."""
    vlan_id = parse_vlan_id(data.get('vlan_id', ''))
    if vlan_id is None:
        raise ValidationError('srv.vlan_invalid')
    interface = parse_interface_name(data.get('interface', 'eth0'))
    if interface is None:
        raise ValidationError('srv.iface_invalid')
    return interface, vlan_id


def create_vlan(interface, vlan_id, address, on_change=lambda: None):
    vlan_if = f'{interface}.{vlan_id}'
    result = run_ip('link', 'add', 'link', interface, 'name', vlan_if,
                    'type', 'vlan', 'id', str(vlan_id), check=False)
    if result.returncode != 0 and 'File exists' not in result.stderr:
        raise Exception(result.stderr.strip() or 'VLAN creation error')
    # From here the network has changed, even if a later command fails.
    on_change()
    run_ip('link', 'set', vlan_if, 'up')
    if address:
        replace_address(vlan_if, address)


def wired_vlan(data):
    """(parent, id, address or None) of a VLAN to create, validated."""
    interface, vlan_id = vlan_target(data)
    # Wired only: a VLAN over the access point is not covered by its firewall rules.
    if interface not in ('eth0', readings.ETH_IFACE):
        raise ValidationError('srv.iface_invalid')
    requested = data.get('ip') or ''
    address = parse_interface_address(requested)
    if address is None and str(requested).strip():
        raise ValidationError('srv.ip_invalid')
    return interface, vlan_id, address


def vlan_file():
    return os.path.join(settings.CONFIG_DIR, 'vlans.json')


def restore_vlans():
    """Make the saved VLANs again: a reboot removed them."""
    try:
        saved = vlan_store.load(vlan_file())
    except vlan_store.VlanListError as error:
        _log.error('VLANs not restored: %s', error)
        return
    for entry in saved:
        try:
            interface, vlan_id, address = wired_vlan(entry if isinstance(entry, dict) else {})
            # At boot the parent may still be down, and its VLAN could not be brought up.
            run_ip('link', 'set', 'dev', interface, 'up')
            create_vlan(interface, vlan_id, address)
        except Exception:
            _log.exception('could not restore the VLAN %r', entry)
