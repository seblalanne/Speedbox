# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""An iperf3 server runs one test per port: walk its range until a port is free."""
MAX_PORT_ATTEMPTS = 10
_BUSY = 'server is busy'
_REFUSED = 'connection refused'
_NO_CONNECTION = 'unable to connect to server'
_TIMED_OUT = 'timed out'


def ports_text(first, last):
    """'5201', or '5201-5210'."""
    return str(first) if first == last else f'{first}-{last}'


class PortsUnavailable(Exception):
    """Every port tried is busy or refuses the connection."""

    message_key = 'srv.ports_unavailable'

    def __init__(self, ports):
        self.ports = ports_text(ports[0], ports[-1])
        super().__init__(f'no iperf3 port available ({self.ports})')


def candidate_ports(port_range):
    """Ports to try, in order; their number is bounded."""
    end = min(port_range.last, port_range.first + MAX_PORT_ATTEMPTS - 1)
    return tuple(range(port_range.first, end + 1))


def is_port_unavailable(error, has_range):
    """A refused or silent connection points to another port only in an announced range."""
    message = str(error).lower()
    silent = _NO_CONNECTION in message and _TIMED_OUT in message
    return _BUSY in message or (has_range and (_REFUSED in message or silent))


def try_ports(port_range, attempt, is_stopped, on_next):
    """Call `attempt(port) -> (report, error)` until a port answers.

    Return (port, report, error), or None once stopped. Raise PortsUnavailable.
    """
    ports = candidate_ports(port_range)
    has_range = port_range.first != port_range.last
    for index, port in enumerate(ports):
        if index:
            if is_stopped():
                return None
            on_next(ports[index - 1], port)
        report, error = attempt(port)
        if error is None or not is_port_unavailable(error, has_range):
            return port, report, error
    if is_stopped():
        return None
    raise PortsUnavailable(ports)
