# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Change eth0 from a file on the card's boot partition, the one any computer can read.

Run before the network starts (speedbox-netfile.service), for a box that can no longer be
reached: power it off, put the card in a computer, write `speedbox-network.txt`.
"""
import ipaddress
import logging
import os
import shutil

from core.validation import ValidationError, parse_static_config, static_options
from netconfig import interfaces_file

BOOT_DIR = '/boot/firmware'
REQUEST = 'speedbox-network.txt'
APPLIED = 'speedbox-network.applied.txt'
REJECTED = 'speedbox-network.rejected.txt'
EXAMPLE = 'speedbox-network.example.txt'
MAX_BYTES = 4096
INTERFACE = 'eth0'
STATIC_KEYS = ('ip', 'mask', 'gateway', 'dns')

LOGGER = logging.getLogger(__name__)

EXAMPLE_TEXT = f"""# SpeedBox : changer le reseau filaire sans acces a la boite
# 1. Retirez les # des lignes voulues et adaptez les valeurs.
# 2. Enregistrez sous le nom {REQUEST}, ici, puis redemarrez la SpeedBox.
# Le fichier est ensuite renomme : {APPLIED} ou {REJECTED}.
#
# Change the wired network of an unreachable box: remove the # signs, save as
# {REQUEST} next to this file, then start the SpeedBox.
#
# Adresse automatique / automatic address:
# mode=dhcp
#
# Adresse fixe / fixed address:
# mode=static
# ip=192.168.1.50
# mask=24
# gateway=192.168.1.1
# dns=192.168.1.1
"""

REASONS = {
    'srv.ip_required': 'ip manquante / missing ip',
    'srv.ip_invalid': 'ip invalide / invalid ip',
    'srv.cidr_invalid': 'mask invalide / invalid mask (24 ou/or 255.255.255.0)',
    'srv.gw_invalid': 'gateway invalide / invalid gateway',
    'srv.gw_outside_subnet': 'gateway hors du reseau / gateway outside the subnet',
    'srv.dns_invalid': 'dns invalide / invalid dns',
}


class Refused(Exception):
    """The file is not applied; the message says why."""


def parse(data):
    """{key: value} of the file; empty when it only holds comments."""
    if len(data) > MAX_BYTES:
        raise Refused('fichier trop long / file too long')
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError as error:
        raise Refused('enregistrez en UTF-8 / save as UTF-8') from error
    values = {}
    for line in (line.strip() for line in text.splitlines()):
        if not line or line.startswith('#'):
            continue
        key, separator, value = (part.strip() for part in line.partition('='))
        key = key.lower()
        if not separator or key not in ('mode', *STATIC_KEYS) or key in values:
            raise Refused(f'ligne inattendue / unexpected line: {line[:60]}')
        values[key] = value
    return values


def _prefix(mask):
    """'24' for '24' or '255.255.255.0'; anything else is returned for validation to refuse."""
    if '.' not in mask:
        return mask
    try:
        return str(ipaddress.IPv4Network(f'0.0.0.0/{mask}').prefixlen)
    except ValueError:
        return ''


def settings(values):
    """(method, stanza options, DNS servers) from validated values."""
    mode = values.get('mode', '').lower()
    if mode == 'dhcp':
        return 'dhcp', [], ()
    if mode != 'static':
        raise Refused('mode=dhcp ou/or mode=static')
    try:
        config = parse_static_config(values.get('ip', ''), _prefix(values.get('mask', '24')),
                                     values.get('gateway', ''), values.get('dns', ''))
    except ValidationError as error:
        raise Refused(REASONS.get(error.message_key, error.message_key)) from error
    return 'static', static_options(config), config.dns


def _write(path, content):
    with open(path, 'w', encoding='utf-8', newline='\r\n') as handle:
        handle.write(content)


def _apply(data, interfaces, resolv):
    """True when the file asked for something, now written."""
    values = parse(data)
    if not values:
        return False
    method, options, dns = settings(values)
    _refuse_networkmanager(interfaces)
    try:
        interfaces_file.save(interfaces, INTERFACE, method, options)
    except (ValidationError, OSError) as error:
        raise Refused(f'{interfaces}: ecriture impossible / cannot be written') from error
    if dns:
        _write_dns(resolv, dns)
    return True


def _refuse_networkmanager(interfaces):
    """Adding a stanza would take eth0 away from it; it does not run yet, so look for it."""
    try:
        method = interfaces_file.read_settings(interfaces, INTERFACE)[0]
    except OSError as error:
        raise Refused(f'{interfaces}: illisible / cannot be read') from error
    if method is None and shutil.which('NetworkManager'):
        raise Refused('eth0 est geree par NetworkManager / eth0 is managed by NetworkManager')


def _write_dns(resolv, servers):
    # The address is already written: a failure here must not leave the request to be replayed.
    try:
        with open(resolv, 'w', encoding='utf-8') as handle:
            handle.writelines(f'nameserver {server}\n' for server in servers)
    except OSError as error:
        LOGGER.warning('%s: DNS not written: %s', resolv, error)


def run(boot_dir=BOOT_DIR, interfaces='/etc/network/interfaces', resolv='/etc/resolv.conf'):
    if not os.path.isdir(boot_dir):
        return
    try:
        _handle_request(boot_dir, interfaces, resolv)
    finally:
        _offer_example(boot_dir)


def _offer_example(boot_dir):
    example = os.path.join(boot_dir, EXAMPLE)
    try:
        if not os.path.exists(example):
            _write(example, EXAMPLE_TEXT)
    except OSError as error:
        LOGGER.warning('%s not written: %s', example, error)


def _handle_request(boot_dir, interfaces, resolv):
    request = os.path.join(boot_dir, REQUEST)
    try:
        with open(request, 'rb') as handle:
            data = handle.read(MAX_BYTES + 1)
    except FileNotFoundError:
        return
    try:
        if _apply(data, interfaces, resolv):
            os.replace(request, os.path.join(boot_dir, APPLIED))
            LOGGER.info('network settings applied from %s', request)
    except Refused as reason:
        LOGGER.error('%s refused: %s', request, reason)
        with open(os.path.join(boot_dir, REJECTED), 'wb') as handle:
            handle.write(data[:MAX_BYTES] + f'\n# REFUSE / REJECTED: {reason}\n'.encode())
        os.unlink(request)


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    run()
