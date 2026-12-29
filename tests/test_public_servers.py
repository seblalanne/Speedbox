"""The public list gives the port ranges, and refreshes itself when Internet is there."""
import json
from datetime import datetime, timedelta

import pytest

import core.settings
from core.validation import PortRange
from storage import public_servers

NOW = datetime(2026, 12, 23, 12, 0, 0)


def page(host='ping.online.net',
         ports='<small>5200 TCP/UDP<br>to<br>5209 TCP/UDP</small>'):
    cells = [f'<strong>{host}</strong>', 'France', 'DC', '-', '10 Gbit/s', 'BBR', ports, 'IPv4']
    return '<table><tr>' + ''.join(f'<td>{cell}</td>' for cell in cells) + '</tr></table>'


@pytest.fixture
def listed(tmp_path):
    path = str(tmp_path / 'public_servers.json')
    public_servers.refresh(path, lambda: page(), NOW)
    return path


@pytest.mark.parametrize('cell', [
    '<small>5200 TCP/UDP<br>to<br>5209 TCP/UDP</small>',
    '<small>5200 TCP<br>to<br>5209 TCP</small>',
    '5200 to 5209', '5200-5209',
])
def test_reads_a_range_whatever_labels_surround_it(cell):
    [server] = public_servers.parse_iperf_servers(page(ports=cell))

    assert (server['port'], server['port_end']) == (5200, 5209)


def test_a_single_port_has_no_end():
    [server] = public_servers.parse_iperf_servers(page(ports='<span>5002</span> TCP/UDP'))

    assert server['port'] == 5002 and 'port_end' not in server


def test_an_entry_that_is_not_a_host_name_is_dropped():
    assert public_servers.parse_iperf_servers(page(host='bad.example;rm -rf')) == []


def test_the_refreshed_list_leaves_the_shipped_file_alone(tmp_path):
    shipped = tmp_path / 'public_servers.json'
    shipped.write_text(json.dumps({'servers': [], 'updated': '2026-01-01 00:00:00'}))

    count = public_servers.refresh(str(shipped), lambda: page(), NOW)

    assert count == 1
    assert json.loads(shipped.read_text())['servers'] == []
    assert public_servers.load(str(shipped))['updated'] == '2026-12-23 12:00:00'


def test_an_empty_page_keeps_the_previous_list(listed):
    assert public_servers.refresh(listed, lambda: '<html></html>', NOW) == 0
    assert len(public_servers.load(listed)['servers']) == 1


@pytest.mark.parametrize('age, stale', [(timedelta(hours=1), False), (timedelta(days=2), True)])
def test_the_list_is_refreshed_once_a_day(listed, age, stale):
    assert public_servers.is_stale(listed, NOW + age) is stale


def test_a_missing_list_is_stale(tmp_path):
    assert public_servers.is_stale(str(tmp_path / 'absent.json'), NOW)


@pytest.mark.parametrize('port, expected', [(5200, PortRange(5200, 5209)),
                                            (5203, PortRange(5203, 5209)),
                                            (6000, PortRange(6000, 6000))])
def test_a_listed_server_gets_the_announced_range(listed, port, expected):
    assert public_servers.widen(listed, 'ping.online.net', PortRange(port, port)) == expected


def test_a_range_typed_by_the_user_or_an_unknown_host_is_kept(listed):
    typed = PortRange(5201, 5202)
    single = PortRange(5201, 5201)

    assert public_servers.widen(listed, 'ping.online.net', typed) == typed
    assert public_servers.widen(listed, 'my.server.lan', single) == single


def test_a_saved_server_gets_a_port_end_without_being_modified(listed):
    saved = {'name': 'Lab', 'host': 'ping.online.net', 'port': 5201}

    assert public_servers.with_range(listed, saved) == {**saved, 'port_end': 5209}
    assert 'port_end' not in saved


def test_waits_for_internet_then_refreshes(tmp_path):
    path = str(tmp_path / 'public_servers.json')
    answers = [OSError('no route'), page()]
    waits = []

    def fetch():
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    public_servers.keep_fresh(path, fetch, waits.append, lambda: NOW,
                              running=lambda: len(waits) < 2)

    assert waits == [public_servers.RETRY_SECONDS, public_servers.CHECK_SECONDS]
    assert len(public_servers.load(path)['servers']) == 1


def test_a_manual_test_on_a_listed_server_tries_the_next_port(app, fake_popen, send, listed,
                                                              monkeypatch):
    monkeypatch.setattr(core.settings, 'PUBLIC_SERVERS_FILE', listed)
    busy = {'stdout': json.dumps({'error': 'the server is busy running a test'})}
    commands = fake_popen(lambda cmd: busy)

    send('start_iperf3', {'server': 'ping.online.net', 'port': '5207'})

    assert [command[command.index('-p') + 1] for command in commands] == ['5207', '5208', '5209']
