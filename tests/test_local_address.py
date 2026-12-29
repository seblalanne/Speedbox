"""The address a request arrived on: it tells the access point from the wired network."""
import pytest
from gevent import pywsgi, socket

from web import host_guard

PORTAL = 'connectivitycheck.gstatic.com'
WIFI_CLIENT = '192.168.10.23'


def get(app, host, local=None, client=WIFI_CLIENT, url='/', port='5000'):
    environ = {'REMOTE_ADDR': client,
               **({host_guard.LOCAL_ADDRESS: local} if local else {})}
    return app.app.test_client().get(url, headers={'Host': host}, environ_base=environ,
                                     environ_overrides={'SERVER_PORT': port})


@pytest.mark.parametrize('url', ['/', '/generate_204', '/history'])
def test_a_request_received_by_the_access_point_is_sent_to_the_box(app, url):
    response = get(app, PORTAL, local='192.168.10.1', url=url)

    assert response.status_code == 302
    assert response.headers['Location'] == 'http://192.168.10.1:5000/'


@pytest.mark.parametrize('local', [None, '192.168.10.40', '192.168.0.100', '127.0.0.1'])
def test_a_client_address_alone_redirects_nothing(app, local):
    """A wired network may use 192.168.10.0/24 too."""
    assert get(app, PORTAL, local=local).status_code == 200


def banner_link(response):
    page = response.get_data(as_text=True)
    start = page.index('id="host-refused"')
    block = page[start:page.index('</div>', start)]
    return block.split('<a href="')[1].split('"')[0] if '<a href="' in block else None


@pytest.mark.parametrize('local, port, link', [
    ('192.168.0.100', '5000', 'http://192.168.0.100:5000/'),
    ('10.1.2.3', '80', 'http://10.1.2.3:80/'),
    (None, '5000', None), ('127.0.0.1', '5000', None), ('0.0.0.0', '5000', None),
])
def test_the_banner_links_to_the_real_address(app, local, port, link):
    response = get(app, 'box.example.org', local=local, port=port, client='192.168.0.5')

    assert banner_link(response) == link


def test_the_server_tells_on_which_address_a_request_arrived():
    seen = []

    def application(environ, start_response):
        seen.append(environ.get(host_guard.LOCAL_ADDRESS))
        start_response('200 OK', [('Content-Length', '0')])
        return [b'']

    server = pywsgi.WSGIServer(('127.0.0.1', 0), application, log=None,
                               handler_class=host_guard.LocalAddressHandler)
    server.start()
    try:
        with socket.socket() as client:
            client.settimeout(5)
            client.connect(('127.0.0.1', server.server_port))
            client.sendall(b'GET / HTTP/1.1\r\nHost: box\r\nConnection: close\r\n\r\n')
            client.recv(1024)
    finally:
        server.stop()

    assert seen == ['127.0.0.1']


def test_the_application_is_served_with_that_handler():
    from pathlib import Path

    source = (Path(__file__).parent.parent / 'app.py').read_text()

    assert 'handler_class=host_guard.LocalAddressHandler' in source
