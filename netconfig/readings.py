# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""The state of the network interfaces, as the system tells it."""
import os
import re
import subprocess


def detect_eth_interface():
    """Retourne le nom de l'interface filaire principale.
    Priorité : variable ETH_INTERFACE > eth0 si existant > interface avec route par défaut.
    """
    override = os.environ.get('ETH_INTERFACE')
    if override:
        return override
    try:
        ifaces = os.listdir('/sys/class/net')
        if 'eth0' in ifaces:
            return 'eth0'
        result = subprocess.run(['ip', 'route', 'show', 'default'],
                                capture_output=True, text=True, timeout=5)
        match = re.search(r'dev (\S+)', result.stdout)
        if match and match.group(1) in ifaces:
            return match.group(1)
    except Exception:
        pass
    return 'eth0'


ETH_IFACE = detect_eth_interface()


def first_match(command, pattern, default):
    """What `pattern` captures in the output of `command`, else `default`."""
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=5, check=False)
        match = re.search(pattern, result.stdout)
        return match.group(1) if match else default
    except Exception:
        return default


def get_current_ip(interface='eth0'):
    return first_match(['ip', '-4', 'addr', 'show', interface],
                       r'inet (\d+\.\d+\.\d+\.\d+/\d+)', '--')


def get_interface_status(interface='eth0'):
    try:
        if not os.path.exists(f'/sys/class/net/{interface}'):
            return 'NOT_FOUND'
        result = subprocess.run(['ip', 'link', 'show', interface],
                                capture_output=True, text=True, timeout=5)
        return 'UP' if 'state UP' in result.stdout else 'DOWN'
    except Exception:
        return 'UNKNOWN'


def get_link_speed(interface='eth0'):
    return first_match(['ethtool', interface], r'Speed: (\S+)', 'N/A')


def get_mac_address(interface='eth0'):
    return first_match(['ip', 'link', 'show', interface], r'link/ether ([0-9a-f:]+)', 'N/A')


def get_default_gateway():
    return first_match(['ip', 'route', 'show', 'default'], r'default via (\S+)', '--')


def get_dns_servers():
    try:
        with open('/etc/resolv.conf', 'r') as f:
            servers = re.findall(r'nameserver\s+(\S+)', f.read())
        return ', '.join(servers) if servers else '--'
    except Exception:
        return '--'
