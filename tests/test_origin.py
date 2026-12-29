"""Same-origin only, whatever name or address is used to reach the SpeedBox."""
import pytest

import web.servers

HOSTS = ['192.168.0.100:5000', 'speedbox:5000', '192.168.10.1:5000',
         'speedbox.local', '[fd00::1]:5000']
# A public name, which the captive portal of the access point resolves to the box
PORTAL = 'connectivitycheck.gstatic.com'
HANDSHAKE = '/socket.io/?EIO=4&transport=polling'


def request(app, method, url, host, origin=None, **kwargs):
    headers = {'Host': host, **({'Origin': origin} if origin else {})}
    return app.app.test_client().open(url, method=method, headers=headers, **kwargs)


@pytest.mark.parametrize('host', HOSTS)
def test_socketio_accepts_its_own_origin(app, host):
    assert request(app, 'GET', HANDSHAKE, host, f'http://{host}').status_code == 200


@pytest.mark.parametrize('origin', ['http://evil.example', 'http://192.168.0.100:8080', 'null'])
def test_socketio_refuses_another_origin(app, origin):
    response = request(app, 'GET', HANDSHAKE, '192.168.0.100:5000', origin)

    assert response.status_code == 400


@pytest.mark.parametrize('method, url', [
    ('POST', '/api/history/clear'), ('POST', '/api/reboot'), ('DELETE', '/api/servers/0'),
    ('POST', '/api/servers/0/favorite'), ('POST', '/api/network/apply'),
])
@pytest.mark.parametrize('origin', ['http://evil.example', 'http://192.168.0.100:8080', 'null'])
def test_refuses_a_cross_origin_write(app, method, url, origin):
    web.servers.save_servers([{'name': 'a', 'host': 'a.lan', 'port': 1}])

    response = request(app, method, url, '192.168.0.100:5000', origin)

    assert response.status_code == 403
    assert response.get_json()['message_key'] == 'srv.bad_origin'
    assert web.servers.load_servers() == [{'name': 'a', 'host': 'a.lan', 'port': 1}]


@pytest.mark.parametrize('host', HOSTS)
def test_accepts_a_same_origin_write(app, host):
    assert request(app, 'POST', '/api/history/clear', host, f'http://{host}').status_code == 200


def test_accepts_a_write_behind_a_tls_proxy(app):
    response = app.app.test_client().post('/api/history/clear', headers={
        'Host': 'speedbox:5000', 'X-Forwarded-Host': 'box.example.org',
        'Origin': 'https://box.example.org'})

    assert response.status_code == 200


def test_accepts_a_write_without_origin(app):
    assert app.app.test_client().post('/api/history/clear').status_code == 200


def test_cross_origin_reads_stay_possible_without_cors_headers(app):
    response = request(app, 'GET', '/api/history', 'speedbox:5000', 'http://evil.example')

    assert response.status_code == 200
    assert 'Access-Control-Allow-Origin' not in response.headers


@pytest.mark.parametrize('url', ['/generate_204', '/hotspot-detect.html', '/ncsi.txt'])
def test_captive_portal_pages_answer_any_host(app, url):
    assert request(app, 'GET', url, 'captive.apple.com').status_code == 200


@pytest.mark.parametrize('origin', ['http://[', 'http://[abc', 'http://]', '//['])
def test_a_malformed_origin_is_refused_not_an_error(app, origin):
    response = request(app, 'POST', '/api/history/clear', 'speedbox:5000', origin)

    assert response.status_code == 403


@pytest.mark.parametrize('url', ['/', '/generate_204', '/history'])
def test_a_wifi_client_under_a_public_name_is_sent_to_the_box(app, url):
    response = app.app.test_client().get(url, headers={'Host': PORTAL}, environ_base={
        'REMOTE_ADDR': '192.168.10.23', 'speedbox.local_address': '192.168.10.1'})

    assert response.status_code == 302
    assert response.headers['Location'] == 'http://192.168.10.1:5000/'


@pytest.mark.parametrize('address', ['192.168.10.23', '192.168.0.50'])
def test_a_public_name_never_writes_even_from_wifi(app, address):
    response = app.app.test_client().post(
        '/api/history/clear', headers={'Host': PORTAL, 'Origin': f'http://{PORTAL}'},
        environ_base={'REMOTE_ADDR': address})

    assert response.status_code == 403


def test_a_wifi_client_under_a_local_name_is_served(app):
    response = app.app.test_client().get('/', headers={'Host': '192.168.10.1:5000'},
                                         environ_base={'REMOTE_ADDR': '192.168.10.23'})

    assert response.status_code == 200
