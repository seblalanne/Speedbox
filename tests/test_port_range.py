"""Lot 3: port ranges, their validation, storage and the public server list."""
import json

import pytest
from pages import ROOT

import storage.public_servers
import web.servers
from core.validation import PortRange, parse_port_range, parse_server_ports
from measure.iperf_ports import MAX_PORT_ATTEMPTS, candidate_ports, is_port_unavailable


@pytest.mark.parametrize('value, expected', [
    (5201, PortRange(5201, 5201)),
    ('5201', PortRange(5201, 5201)),
    ('5200-5209', PortRange(5200, 5209)),
    (' 5200 - 5209 ', PortRange(5200, 5209)),
])
def test_parses_a_port_or_a_range(value, expected):
    assert parse_port_range(value) == expected


@pytest.mark.parametrize('value', [None, '', True, 0, 70000, '5209-5200', '5200-', '-5200',
                                   '5200-5201-5202', '5200-70000', '5200;reboot', 5200.5])
def test_refuses_an_invalid_range(value):
    assert parse_port_range(value) is None


@pytest.mark.parametrize('entry, expected', [
    ({}, PortRange(5201, 5201)),
    ({'port': 5300}, PortRange(5300, 5300)),
    ({'port': 5200, 'port_end': 5209}, PortRange(5200, 5209)),
    ({'port': 5200, 'port_end': 5100}, None),
    ({'port': 5200, 'port_end': 'x'}, None),
    ({'port': 'x'}, None),
])
def test_reads_the_ports_of_a_stored_server(entry, expected):
    assert parse_server_ports(entry) == expected


def test_bounds_the_number_of_ports_tried():
    assert candidate_ports(PortRange(5200, 5240)) == tuple(range(5200, 5200 + MAX_PORT_ATTEMPTS))
    assert candidate_ports(PortRange(5201, 5201)) == (5201,)


@pytest.mark.parametrize('error, has_range, expected', [
    ('error - the server is busy running a test. try again later', False, True),
    ('unable to connect to server: Connection refused', True, True),
    ('unable to connect to server: Connection refused', False, False),
    ('unable to connect to server: Connection timed out', True, True),
    ('unable to connect to server: No route to host', True, False),
    ('server busy', True, False),
])
def test_recognizes_an_unavailable_port(error, has_range, expected):
    assert is_port_unavailable(error, has_range) is expected


def post(app, body):
    return app.app.test_client().post('/api/servers', json={'name': 'n', 'host': 'h.test', **body})


def test_saves_a_range(app):
    assert post(app, {'port': '5200-5209'}).status_code == 200

    assert web.servers.load_servers() == [{'name': 'n', 'host': 'h.test', 'port': 5200, 'port_end': 5209}]
    assert post(app, {'port': '5200-5209'}).status_code == 409


def test_saves_a_single_port_in_the_former_format(app):
    post(app, {'port': '5201'})

    assert web.servers.load_servers() == [{'name': 'n', 'host': 'h.test', 'port': 5201}]


def test_refuses_a_reversed_range(app):
    assert post(app, {'port': '5209-5200'}).status_code == 400
    assert web.servers.load_servers() == []


def row(port):
    cells = ['host.test', 'Paris', 'DC', 'x', '10 Gbit/s', 'x', port, 'IPv4']
    return '<table><tr>' + ''.join(f'<td>{c}</td>' for c in cells) + '</tr></table>'


@pytest.mark.parametrize('cell, ports', [
    ('5201 TCP/UDP', {'port': 5201}),
    ('5200-5209 TCP', {'port': 5200, 'port_end': 5209}),
    ('5200 to 5209', {'port': 5200, 'port_end': 5209}),
    ('9200 &ndash; 9240', {'port': 9200, 'port_end': 9240}),
    ('5209-5200', {'port': 5209}),
    ('', {'port': 5201}),
    ('99999', {'port': 5201}),
])
def test_keeps_the_range_of_the_public_list(app, cell, ports):
    [server] = storage.public_servers.parse_iperf_servers(row(cell))

    assert {k: v for k, v in server.items() if k.startswith('port')} == ports


@pytest.mark.parametrize('file, key', [('defaults/servers.json', 'host'),
                                       ('defaults/public_servers.json', 'hostname')])
def test_shipped_lists_hold_the_announced_ranges(file, key):
    data = json.loads((ROOT / file).read_text())
    servers = data if isinstance(data, list) else data['servers']
    ranges = {'ping.online.net': (5200, 5209), 'iperf3.moji.fr': (5200, 5240),
              'speedtest.milkywan.fr': (9200, 9240)}

    found = {s[key]: (s['port'], s.get('port_end')) for s in servers if s[key] in ranges}

    assert found and all(found[host] == ranges[host] for host in found)
