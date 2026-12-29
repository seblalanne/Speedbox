# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Validation of every value that reaches a command line or a system file.

The `parse_*` functions return a normalised value, or None when the input is refused.
"""
import ipaddress
import math
import re
from dataclasses import dataclass

MAX_HOST_LENGTH = 253
MAX_PORT = 65535
DEFAULT_IPERF_PORT = 5201
MAX_VLAN_ID = 4094
MAX_DURATION_SECONDS = 3600
MAX_THREADS = 128
MIN_BITRATE_MBPS = 1
MAX_BITRATE_MBPS = 1000
DEFAULT_PREFIX = 24
DIRECTIONS = ('download', 'upload', 'bidir')
PROTOCOLS = ('tcp', 'udp')

_LABEL = r'[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?'
_HOSTNAME = re.compile(rf'{_LABEL}(?:\.{_LABEL})*\.?')
_ZONE = re.compile(r'[A-Za-z0-9_.-]+')
_DIGITS = re.compile(r'[0-9]{1,10}')
_INTERFACE = re.compile(r'[A-Za-z0-9]{1,15}')
_BANDWIDTH = re.compile(r'[0-9]{1,10}(?:\.[0-9]{1,10})?[KMGkmg]?')
_LIST_SEPARATOR = re.compile(r'[ \t,]+')
_CIRCUIT_REF = re.compile(r'[A-Za-z0-9._-]{1,64}')


class ValidationError(ValueError):
    """Refused input; `message_key` is the translation key shown to the user."""

    def __init__(self, message_key, **params):
        super().__init__(message_key)
        self.message_key = message_key
        self.params = params


@dataclass(frozen=True)
class StaticConfig:
    ip: str
    prefix: int
    gateway: str
    dns: tuple


def _text(value):
    return value.strip() if isinstance(value, str) else None


def _address(value):
    """IPv4 or IPv6 address object, or None. A zone identifier must be a plain name."""
    if '%' in value and not _ZONE.fullmatch(value.split('%', 1)[1]):
        return None
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def parse_host(value):
    """Host name or IP address. Never starts with '-', so it cannot be read as an option."""
    host = _text(value)
    if not host or len(host) > MAX_HOST_LENGTH:
        return None
    if _address(host) or _HOSTNAME.fullmatch(host):
        return host
    return None


def parse_int(value, low, high):
    if isinstance(value, int) and not isinstance(value, bool):
        number = value
    else:
        text = _text(value)
        if not text or not _DIGITS.fullmatch(text):
            return None
        number = int(text)
    return number if low <= number <= high else None


def clamp_int(value, default, low, high):
    """Integer option brought back inside its bounds; `default` when it is not an integer."""
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(low, min(high, number))


def parse_port(value):
    return parse_int(value, 1, MAX_PORT)


@dataclass(frozen=True)
class PortRange:
    first: int
    last: int


def parse_port_range(value):
    """A port ('5201' or 5201) or an ascending range ('5200-5209')."""
    if isinstance(value, str) and '-' in value:
        first, _, last = value.partition('-')
    else:
        first = last = value
    first, last = parse_port(first), parse_port(last)
    if first is None or last is None or first > last:
        return None
    return PortRange(first, last)


def parse_server_ports(entry):
    """Ports of a stored server: `port`, and `port_end` when it announces a range."""
    ports = parse_port_range(entry.get('port', DEFAULT_IPERF_PORT))
    if ports is None or 'port_end' not in entry:
        return ports
    return parse_port_range(f"{ports.first}-{entry['port_end']}")


def parse_bandwidth(value):
    text = _text(value)
    if text == '':
        return '0'
    return text if text and _BANDWIDTH.fullmatch(text) else None


def parse_bitrate_mbps(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number >= MIN_BITRATE_MBPS else None


def parse_circuit_ref(value):
    """Reference used in file names: a strict list of characters, and no '..'."""
    if not isinstance(value, str) or '..' in value or not _CIRCUIT_REF.fullmatch(value):
        return None
    return value


def clean_text(value, max_length, multiline=False):
    """Free text without control characters; None when not a string or too long."""
    if value is None:
        return ''
    if not isinstance(value, str) or len(value) > max_length:
        return None
    text = value.replace('\r\n', '\n').replace('\t', ' ')
    if not multiline:
        text = text.replace('\n', ' ')
    return ''.join(c for c in text if c.isprintable() or c == '\n').strip()


def parse_interface_name(value):
    name = _text(value)
    return name if name and _INTERFACE.fullmatch(name) else None


def parse_vlan_id(value):
    return parse_int(value, 1, MAX_VLAN_ID)


def parse_ipv4(value):
    text = _text(value)
    if not text:
        return None
    try:
        return str(ipaddress.IPv4Address(text))
    except ValueError:
        return None


def parse_interface_address(value):
    """'address' or 'address/prefix' for a VLAN interface; /24 when no prefix is given."""
    text = _text(value)
    if not text:
        return None
    address, _, prefix = text.partition('/')
    parsed = _address(address)
    if parsed is None or '%' in address:
        return None
    length = parse_int(prefix, 1, parsed.max_prefixlen) if '/' in text else DEFAULT_PREFIX
    if length is None:
        return None
    return str(ipaddress.ip_interface(f'{parsed}/{length}'))


def parse_dns_list(value):
    """DNS servers separated by commas or spaces, as a tuple; a line break is refused."""
    text = _text(value)
    if text is None:
        return None
    entries = [entry for entry in _LIST_SEPARATOR.split(text) if entry]
    addresses = [None if '%' in entry else _address(entry) for entry in entries]
    if any(address is None for address in addresses):
        return None
    return tuple(str(address) for address in addresses)


def parse_static_config(ip, mask, gateway, dns):
    """Validate a whole static configuration before anything is written or executed."""
    if ip is None or _text(ip) == '':
        raise ValidationError('srv.ip_required')
    prefix = parse_int(mask, 1, ipaddress.IPV4LENGTH)
    if prefix is None:
        raise ValidationError('srv.cidr_invalid')
    address = parse_ipv4(ip)
    if address is None:
        raise ValidationError('srv.ip_invalid')
    router = '' if _text(gateway) == '' else parse_ipv4(gateway)
    if router is None:
        raise ValidationError('srv.gw_invalid')
    subnet = ipaddress.ip_network(f'{address}/{prefix}', strict=False)
    if router and ipaddress.ip_address(router) not in subnet:
        raise ValidationError('srv.gw_outside_subnet')
    servers = parse_dns_list(dns)
    if servers is None:
        raise ValidationError('srv.dns_invalid')
    return StaticConfig(address, prefix, router, servers)


def cidr_to_netmask(cidr):
    return str(ipaddress.IPv4Network(f'0.0.0.0/{int(cidr)}').netmask)


def static_options(config):
    """The lines of a static `iface` stanza, from an already validated configuration."""
    options = [f'address {config.ip}', f'netmask {cidr_to_netmask(config.prefix)}']
    if config.gateway:
        options.append(f'gateway {config.gateway}')
    if config.dns:
        options.append(f"dns-nameservers {' '.join(config.dns)}")
    return options
