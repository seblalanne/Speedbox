# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""DNS rebinding: a web page can point its own public name at the SpeedBox.

Changes, data reads and Socket.IO connections are only accepted when the box is called by an
address or a name that cannot be registered on the Internet. Other names are listed by the user,
one per line, in `config/allowed_hosts`.
"""
import ipaddress
import logging
import os
import re

from gevent import pywsgi

ALLOWED_HOSTS_FILE = 'allowed_hosts'
LOCAL_SUFFIXES = ('.local', '.lan', '.home', '.home.arpa')
SOCKET_PATH = '/socket.io'
# The access point of the image scripts, where every name resolves to the box.
HOTSPOT_ADDRESS = '192.168.10.1'
HOTSPOT_URL = f'http://{HOTSPOT_ADDRESS}:5000/'
# Where `LocalAddressHandler` puts the address of the box that received the request.
LOCAL_ADDRESS = 'speedbox.local_address'
# A bracketed IPv6 address, or a name or IPv4 address; then an optional port.
_HOST = re.compile(r'(?:\[(?P<v6>[0-9a-f:.]+(?:%[\w.~-]+)?)\]'
                   r'|(?P<name>[a-z0-9_-]+(?:\.[a-z0-9_-]+)*)\.?)(?::\d{1,5})?', re.ASCII)
_log = logging.getLogger(__name__)


def host_name(host):
    """Name or address of a `Host` value, without port or final dot; '' when malformed."""
    match = _HOST.fullmatch(str(host or '').strip().lower())
    if not match:
        return ''
    if match['v6'] is None:
        return match['name']
    return match['v6'] if _is_address(match['v6']) else ''


class LocalAddressHandler(pywsgi.WSGIHandler):
    """Tells the application which of its addresses the connection reached."""

    def get_environ(self):
        return {**super().get_environ(), LOCAL_ADDRESS: self.socket.getsockname()[0]}


def box_url(environ):
    """The address of the box that this request reached, None when it helps nobody."""
    try:
        address = ipaddress.ip_address(environ.get(LOCAL_ADDRESS, ''))
    except ValueError:
        return None
    if address.is_loopback or address.is_unspecified:
        return None
    return f'http://{address}:{environ["SERVER_PORT"]}/'


def _is_address(name):
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def is_allowed(host, extra_names=frozenset()):
    name = host_name(host)
    if not name:
        return False
    return ('.' not in name or name.endswith(LOCAL_SUFFIXES) or _is_address(name)
            or name in extra_names)


def _listed_name(line):
    """The name of a line, which may be a pasted address (`https://name:port/path`)."""
    return host_name(line.partition('://')[2 if '://' in line else 0].partition('/')[0])


def allowed_names(config_dir):
    """Names added by the user; read at each use, so that no restart is needed."""
    path = os.path.join(config_dir, ALLOWED_HOSTS_FILE)
    try:
        # utf-8-sig: Windows editors may start the file with a byte order mark.
        with open(path, encoding='utf-8-sig') as handle:
            lines = [line.partition('#')[0].strip() for line in handle]
    except FileNotFoundError:
        return frozenset()
    except (OSError, UnicodeDecodeError) as error:
        _log.warning('%s ignored: %s', path, error)
        return frozenset()
    names = {line: _listed_name(line) for line in lines if line}
    for line, name in names.items():
        if not name:
            _log.warning('%s: line ignored, not a host name: %r', path, line)
    return frozenset(filter(None, names.values()))


def is_refused(host, config_dir):
    """The list of the user is only read for a name that is not local."""
    return not (is_allowed(host) or is_allowed(host, allowed_names(config_dir)))


def displayed_name(host):
    return host_name(host) or '?'


def refusal_message(host):
    name = displayed_name(host)
    return (f"SpeedBox refuses the name '{name}'. Open it by its IP address, "
            f"or add the line '{name}' to config/{ALLOWED_HOSTS_FILE}. / "
            f"SpeedBox refuse le nom '{name}'. Ouvrez-la par son adresse IP, "
            f"ou ajoutez la ligne '{name}' dans config/{ALLOWED_HOSTS_FILE}.")


class SocketHostGuard:
    """WSGI layer in front of Socket.IO, which Flask hooks do not see."""

    def __init__(self, application, config_dir):
        self._application = application
        self._config_dir = config_dir

    def __call__(self, environ, start_response):
        if environ.get('PATH_INFO', '').startswith(SOCKET_PATH):
            host = environ.get('HTTP_HOST', '')
            if is_refused(host, self._config_dir()):
                body = refusal_message(host).encode()
                start_response('403 Forbidden', [('Content-Type', 'text/plain; charset=utf-8'),
                                                 ('Content-Length', str(len(body)))])
                return [body]
        return self._application(environ, start_response)
