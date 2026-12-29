"""Hosts, ports and options reaching a command line are validated."""
import subprocess

import pytest

import web.servers

BAD_HOSTS = ['-f', '--help', '8.8.8.8;id', 'a b', 'host\nx', '', 'fe80::1%\nx', '.-x', 'a.-b']
GOOD_HOSTS = ['8.8.8.8', '2001:db8::1', 'fe80::1%eth0', 'ping.online.net', 'srv_1.lan.']


@pytest.fixture
def commands(app, monkeypatch):
    run = []

    def fake_run(cmd, **kwargs):
        run.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, '', '')

    monkeypatch.setattr(subprocess, 'run', fake_run)
    return run


@pytest.mark.parametrize('url', ['/api/ping', '/api/traceroute', '/api/dns'])
@pytest.mark.parametrize('target', BAD_HOSTS)
def test_rest_tools_reject_a_bad_target(app, commands, url, target):
    response = app.app.test_client().post(url, json={'target': target})

    assert response.status_code == 400
    assert commands == []


@pytest.mark.parametrize('url', ['/api/ping', '/api/traceroute', '/api/dns'])
@pytest.mark.parametrize('target', GOOD_HOSTS)
def test_rest_tools_accept_a_valid_target(app, commands, url, target):
    response = app.app.test_client().post(url, json={'target': target})

    assert response.status_code == 200
    assert target in commands[0]


def test_dns_route_rejects_an_option_as_server(app, commands):
    body = {'target': 'example.com', 'dns_server': '-debug'}

    assert app.app.test_client().post('/api/dns', json=body).status_code == 400
    assert commands == []


@pytest.mark.parametrize('count, sent', [('-f', '4'), (10 ** 9, '50'), (0, '1'), (None, '4')])
def test_ping_route_bounds_the_count(app, commands, count, sent):
    app.app.test_client().post('/api/ping', json={'target': '8.8.8.8', 'count': count})

    assert commands[0][:3] == ['ping', '-c', sent]


@pytest.mark.parametrize('event, payload', [
    ('run_ping', {'host': '-f'}),
    ('run_mtr', {'host': '--version'}),
    ('run_dns', {'host': '-debug'}),
    ('run_dns', {'host': 'example.com', 'server': '-debug'}),
])
def test_socket_tools_reject_a_bad_target(send, commands, fake_popen, event, payload):
    started = fake_popen(lambda cmd: {})

    events = send(event, payload)

    tool = event.removeprefix('run_')
    assert events == [('diag_error', {'tool': tool, 'message_key': 'srv.invalid_target'})]
    assert started == [] and commands == []


@pytest.mark.parametrize('change', [
    {'server': '-s'}, {'server': 'a;b'}, {'port': '0'}, {'port': 70000}, {'port': '5201 -F x'},
    {'duration': '-1'}, {'duration': 'x'}, {'threads': '0'}, {'threads': '999'},
    {'bandwidth': '-F/etc/passwd'}, {'direction': 'sideways'}, {'protocol': 'sctp'},
])
def test_iperf3_rejects_a_bad_value(send, fake_popen, change):
    started = fake_popen(lambda cmd: {})

    events = send('start_iperf3', {'server': 'iperf.example', **change})

    assert [name for name, _ in events] == ['iperf3_error']
    assert events[0][1]['message_key'] in ('srv.invalid_target', 'srv.invalid_option')
    assert started == []


@pytest.mark.parametrize('server, bitrate', [
    ({'host': '-s'}, 100), ({'host': 'ok.lan', 'port': 'x'}, 100),
    ({'host': 'ok.lan'}, 'nan'), ({'host': 'ok.lan'}, 'abc'), ({'host': 'ok.lan'}, -5),
])
def test_quicktest_rejects_a_bad_value(app, send, fake_popen, server, bitrate):
    web.servers.save_servers([{'name': 'x', 'favorite': True, **server}])
    started = fake_popen(lambda cmd: {})

    events = send('start_quicktest', {'target_bitrate': bitrate})

    assert [name for name, _ in events] == ['quicktest_error']
    assert started == []


@pytest.mark.parametrize('body', [
    {'name': 'x', 'host': '-s'},
    {'name': 'x', 'host': '<img src=x>'},
    {'name': 'x', 'host': 'ok.lan', 'port': 0},
    {'name': 'x', 'host': 'ok.lan', 'port': 'abc'},
])
def test_server_registry_rejects_a_bad_entry(app, body):
    response = app.app.test_client().post('/api/servers', json=body)

    assert response.status_code == 400
    assert response.get_json()['error']
    assert web.servers.load_servers() == []


def test_server_registry_stores_a_valid_entry(app):
    client = app.app.test_client()
    body = {'name': 'Lab', 'host': ' ok.lan ', 'port': '5201'}

    assert client.post('/api/servers', json=body).status_code == 200
    assert client.post('/api/servers', json=body).status_code == 409
    assert web.servers.load_servers() == [
        {'name': 'Lab', 'host': 'ok.lan', 'port': 5201}]


@pytest.mark.parametrize('bitrate', [0, 0.5, '0.99'])
def test_quicktest_needs_at_least_one_mbps(app, send, fake_popen, bitrate):
    web.servers.save_servers([{'name': 'x', 'host': 'ok.lan', 'favorite': True}])
    started = fake_popen(lambda cmd: {})

    events = send('start_quicktest', {'target_bitrate': bitrate})

    assert events == [('quicktest_error', {'message_key': 'srv.invalid_option'})]
    assert started == []


@pytest.mark.parametrize('bitrate', [1, 2, 3])
def test_quicktest_never_asks_for_an_unlimited_rate(app, send, fake_popen, bitrate):
    web.servers.save_servers([{'name': 'x', 'host': 'ok.lan', 'favorite': True}])
    commands = fake_popen(lambda cmd: {'stdout': '{}'})

    send('start_quicktest', {'target_bitrate': bitrate})

    rates = [cmd[cmd.index('-b') + 1] for cmd in commands if '-b' in cmd and cmd[0] == 'iperf3']
    pairs = (f'{bitrate}M', f'{bitrate}M', f'{bitrate * 250}K')
    assert rates == [rate for rate in pairs for _ in ('up', 'down')]
