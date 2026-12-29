# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""The address of the wired interface: read, applied, and put back when that fails."""
import logging
import subprocess
from contextlib import contextmanager

from core import settings
from core.jobs import run_in_group
from core.validation import parse_static_config, static_options
from netconfig import interfaces_file
from netconfig.ip_command import ip_lines, replace_address, run_ip

_log = logging.getLogger(__name__)


# A DHCP client may wait 60 s for a server: ifup must not be cut before it gives up.
IFUP_TIMEOUT_SECONDS = 90
MAX_DETAIL_LENGTH = 200


def netmask_to_cidr(netmask):
    if netmask.isdigit():  # ifupdown also accepts a prefix length
        return int(netmask)
    try:
        return sum(bin(int(x)).count('1') for x in netmask.split('.'))
    except Exception:
        return 24


def parse_eth0_config():
    """Parse /etc/network/interfaces (et les fichiers inclus) pour extraire la config eth0."""
    config = {'mode': 'dhcp', 'ip': '', 'mask': '24', 'gateway': '', 'dns': ''}
    method, options = interfaces_file.read_settings(settings.INTERFACES_FILE, 'eth0')
    if method is None:
        return config
    config['mode'] = method  # 'static' ou 'dhcp'
    config['ip'], _, prefix = options.get('address', '').partition('/')
    if prefix:
        config['mask'] = prefix
    elif 'netmask' in options:
        config['mask'] = str(netmask_to_cidr(options['netmask']))
    config['gateway'] = options.get('gateway', '')
    config['dns'] = options.get('dns-nameservers', '')
    return config


def write_eth0_config(mode, ip='', mask='24', gateway='', dns=''):
    """Reecrit le bloc eth0 dans /etc/network/interfaces en preservant le reste.

    Retourne de quoi remettre le fichier modifie dans son etat precedent.
    Leve ValidationError, sans rien ecrire, si une valeur est refusee ou si le fichier
    ne peut pas etre modifie sans risque.
    """
    options = []
    if mode != 'dhcp':
        options = static_options(parse_static_config(ip, mask, gateway, dns))
    return interfaces_file.save(settings.INTERFACES_FILE, 'eth0',
                                'dhcp' if mode == 'dhcp' else 'static', options)


def take_down(interface):
    """Empty the interface; --force also when ifupdown does not hold it as up."""
    run_ip('addr', 'flush', 'dev', interface, check=False)
    subprocess.run(['ifdown', '--force', interface],
                   capture_output=True, text=True, timeout=10, check=False)


def bring_up(interface):
    """Configure the interface from /etc/network/interfaces."""
    run_in_group(['ifup', interface], timeout=IFUP_TIMEOUT_SECONDS, check=True)


def live_network(interface):
    """(addresses of the interface, default routes), or None when they cannot be read."""
    try:
        addresses = [words[3] for words in ip_lines('-o', 'addr', 'show', 'dev', interface,
                                                    'scope', 'global')]
        routes = []
        for words in ip_lines('route', 'show', 'default'):
            fields = dict(zip(words[1::2], words[2::2]))
            route = [word for key in ('via', 'dev', 'metric') if key in fields
                     for word in (key, fields[key])]
            routes.append(['default', *route])
    except (OSError, subprocess.SubprocessError, IndexError):
        return None
    return addresses, routes


def usable_ipv4(addresses):
    """The addresses a box can be reached on: neither IPv6 nor self-assigned."""
    return [a for a in addresses if ':' not in a and not a.startswith('169.254.')]


def route_device(route):
    return route[route.index('dev') + 1] if 'dev' in route else None


def put_back(interface, before, reloaded):
    """Add again what the failed change removed; True when the interface is served again.

    After a successful reload the file decides of the address: the old one is only added
    when the interface is left without any.
    """
    # ifdown --force leaves the link down: no route can be added on it. Raise it
    # first, even when the previous addresses are unknown.
    link = run_ip('link', 'set', 'dev', interface, 'up', check=False)
    if before is None:
        return False
    addresses, routes = before
    now = live_network(interface) or ([], [])
    if not (reloaded and usable_ipv4(now[0])):
        for address in addresses:
            if address not in now[0]:
                run_ip('addr', 'add', address, 'dev', interface, check=False)
    served = {route_device(route) for route in now[1]}
    for route in routes:
        if route_device(route) not in served:
            run_ip('route', 'add', *route, check=False)
    after = live_network(interface)
    if link.returncode or after is None:
        return False
    has_addresses = (bool(usable_ipv4(after[0])) or not usable_ipv4(addresses)) if reloaded \
        else set(addresses) <= set(after[0])
    return has_addresses and ({route_device(route) for route in routes}
                              <= {route_device(route) for route in after[1]})


class ApplyFailed(Exception):
    """The new configuration could not be applied; `message_key` says what was put back."""

    def __init__(self, detail, message_key):
        super().__init__(detail)
        self.message_key = message_key


def last_line(error):
    """Why a command or a write failed; a DHCP client is wordy, its last line says it."""
    detail = getattr(error, 'stderr', None) or str(error)
    if isinstance(detail, bytes):
        detail = detail.decode(errors='replace')
    return (detail.strip().splitlines() or [''])[-1][:MAX_DETAIL_LENGTH]


def attempt(step, interface):
    """Run one step of the way back; a failure is logged and told by False."""
    try:
        step(interface)
    except (OSError, subprocess.SubprocessError):
        _log.exception('could not restore %s', interface)
        return False
    return True


def undo_change(interface, previous, before):
    """Restore the file, then the interface; return the key saying what succeeded."""
    # While the new stanza is still there: ifdown stops what it started (DHCP client).
    attempt(take_down, interface)
    try:
        interfaces_file.restore(previous)
        restored = True
    except OSError:
        _log.exception('could not restore %s', settings.INTERFACES_FILE)
        restored = False
    # ifup knows nothing of an interface the file does not describe.
    described = restored and interfaces_file.read_settings(settings.INTERFACES_FILE, interface)[0]
    reloaded = bool(described) and attempt(bring_up, interface)
    try:
        is_back = put_back(interface, before, reloaded)
    except (OSError, subprocess.SubprocessError):
        _log.exception('could not bring %s back', interface)
        is_back = False
    if not restored:
        return 'srv.apply_failed_not_restored'
    if not is_back or (described and not reloaded):
        return 'srv.apply_failed_not_reloaded'
    return 'srv.apply_failed'


@contextmanager
def restoring(interface, previous, before=None):
    """Put the saved file and the interface back when the block fails.

    `before` is for a caller that has already changed the interface.
    """
    if before is None:
        before = live_network(interface)
    try:
        yield
    except (OSError, subprocess.SubprocessError) as error:
        raise ApplyFailed(last_line(error),
                          undo_change(interface, previous, before)) from error


def apply_dhcp(interface, on_change):
    """`on_change` is called once the network is about to change."""
    # Persister dans /etc/network/interfaces
    previous = write_eth0_config('dhcp')
    on_change()
    # Appliquer immediatement
    with restoring(interface, previous):
        take_down(interface)
        bring_up(interface)
        require_address(interface)


def require_address(interface):
    """ifup can succeed without a lease (dhclient gives up with status 0)."""
    state = live_network(interface)
    if state is None or not usable_ipv4(state[0]):
        raise subprocess.SubprocessError(f'no DHCP lease on {interface}')


def release_dhcp(interface, write):
    """Stop the DHCP client, then write the new file.

    Only `ifdown` knows how to stop it, and only while the file still says dhcp: left
    running, it would put its own settings back at the next renewal.
    """
    before = live_network(interface)
    written, back = False, None
    try:
        take_down(interface)
        previous = write()
        written = True
    except (OSError, subprocess.SubprocessError) as error:
        back = take_lease_again(interface, before)
        key = 'srv.apply_failed' if back else 'srv.apply_failed_not_reloaded'
        raise ApplyFailed(last_line(error), key) from error
    finally:
        # Whatever stopped us, the box must not stay without its address.
        if not written and back is None:
            take_lease_again(interface, before)
    return previous, before


def take_lease_again(interface, before):
    """Bring the interface back from the unchanged file; True when it is served again."""
    reloaded = attempt(bring_up, interface)
    try:
        return put_back(interface, before, reloaded) and reloaded
    except (OSError, subprocess.SubprocessError):
        _log.exception('could not bring %s back', interface)
        return False


def apply_static(interface, config, on_change):
    """`on_change` is called once the network is about to change."""
    def write():
        # Persister dans /etc/network/interfaces
        return write_eth0_config('static', config.ip, config.prefix, config.gateway,
                                 ' '.join(config.dns))

    # Refuse before touching the interface.
    interfaces_file.writable(settings.INTERFACES_FILE, interface)
    # While the interface is untouched: this writes a file, and may fail.
    on_change()
    before = None
    if interfaces_file.read_settings(settings.INTERFACES_FILE, interface)[0] == 'dhcp':
        previous, before = release_dhcp(interface, write)
    else:
        previous = write()
    # Appliquer immediatement
    with restoring(interface, previous, before):
        set_address(interface, config)


def set_address(interface, config):
    # ifdown leaves the link down, and no route can be added on it.
    run_ip('link', 'set', 'dev', interface, 'up')
    replace_address(interface, f'{config.ip}/{config.prefix}')
    if config.gateway:
        run_ip('route', 'del', 'default', check=False)
        run_ip('route', 'add', 'default', 'via', config.gateway, 'dev', interface)
    if config.dns:
        with open(settings.RESOLV_CONF, 'w') as f:
            f.writelines(f'nameserver {server}\n' for server in config.dns)
