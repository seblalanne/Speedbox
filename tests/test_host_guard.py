"""DNS rebinding and clickjacking: only local names and addresses may change anything."""
import pytest

from web import host_guard

ALLOWED = ['192.168.0.100:5000', '192.168.10.1', '[fd00::1]:5000', '[::1]', 'localhost:5000',
           'speedbox:5000', 'SpeedBox.local', 'box.lan.', 'box.home:80', 'box.home.arpa']
REFUSED = ['evil.example', 'evil.example:5000', 'connectivitycheck.gstatic.com',
           'speedbox.local.evil.example', '192.168.0.100.evil.example', 'notlan.com', '',
           'evil.example:80@speedbox', 'speedbox:abc', '[::1].evil.example', 'a b',
           'speedbox/x', '[speedbox]', 'speedbox..', 'user@speedbox']
HANDSHAKE = '/socket.io/?EIO=4&transport=polling'


def request(app, method, url, host, **headers):
    return app.app.test_client().open(url, method=method, headers={'Host': host, **headers})


@pytest.mark.parametrize('host', ALLOWED)
def test_local_hosts_may_write_and_connect(app, host):
    assert request(app, 'POST', '/api/history/clear', host).status_code == 200
    assert request(app, 'GET', HANDSHAKE, host).status_code == 200


@pytest.mark.parametrize('host', REFUSED[:4])
def test_a_public_name_may_neither_write_nor_connect(app, host):
    response = request(app, 'POST', '/api/history/clear', host, Origin=f'http://{host}')

    assert response.status_code == 403
    body = response.get_json()
    assert body['message_key'] == 'srv.bad_host'
    assert 'config/allowed_hosts' in body['message'] and body['host'] == host.split(':')[0]
    handshake = request(app, 'GET', HANDSHAKE, host)
    assert handshake.status_code == 403
    assert b'config/allowed_hosts' in handshake.data


@pytest.mark.parametrize('host', REFUSED)
def test_refused_names(host):
    assert not host_guard.is_allowed(host)


def test_a_forwarded_header_does_not_make_a_name_local(app):
    response = request(app, 'POST', '/api/history/clear', 'evil.example',
                       **{'X-Forwarded-Host': 'speedbox'})

    assert response.status_code == 403


def test_a_name_listed_in_the_config_folder_is_accepted(app, tmp_path):
    (tmp_path / 'allowed_hosts').write_text('# proxy\n\nBox.Example.org:443  # NPM\n')

    assert request(app, 'POST', '/api/history/clear', 'box.example.org').status_code == 200
    assert request(app, 'GET', HANDSHAKE, 'box.example.org').status_code == 200
    assert request(app, 'POST', '/api/history/clear', 'other.example.org').status_code == 403


def test_an_unreadable_list_allows_nothing_more_and_does_not_fail(app, tmp_path):
    (tmp_path / 'allowed_hosts').write_bytes(b'\xff\xfe')

    assert request(app, 'POST', '/api/history/clear', 'box.example.org').status_code == 403
    assert request(app, 'POST', '/api/history/clear', 'speedbox').status_code == 200


def test_the_pages_tell_how_to_get_out(app):
    page = request(app, 'GET', '/', 'box.example.org').get_data(as_text=True)

    assert 'id="host-refused"' in page and 'data-host="box.example.org"' in page
    assert 'id="host-refused"' not in request(app, 'GET', '/', 'speedbox').get_data(as_text=True)


@pytest.mark.parametrize('url', ['/', '/speedtest', '/network', '/api/history', '/nowhere'])
def test_no_page_may_be_framed(app, url):
    headers = app.app.test_client().get(url).headers

    assert headers['X-Frame-Options'] == 'DENY'
    assert "frame-ancestors 'none'" in headers['Content-Security-Policy']


def test_the_list_forgives_an_editor_mark_and_a_pasted_address(app, tmp_path, caplog):
    (tmp_path / 'allowed_hosts').write_bytes(
        b'\xef\xbb\xbfbox.example.org\nhttps://proxy.example.net:8443/speedbox/\nbad name\n')

    for host in ('box.example.org', 'proxy.example.net'):
        assert request(app, 'POST', '/api/history/clear', host).status_code == 200
    assert request(app, 'POST', '/api/history/clear', 'other.example').status_code == 403
    assert 'bad name' in caplog.text


PAGES = ['/', '/speedtest', '/network', '/diagnostic', '/history', '/qualification']
PROBES = ['/generate_204', '/gen_204', '/hotspot-detect.html', '/canonical.html',
          '/connecttest.txt', '/redirect', '/success.txt', '/ncsi.txt']
DATA = ['/api/status', '/api/history', '/api/history/result.json', '/api/servers',
        '/api/public-servers', '/api/network/config', '/api/ftp/config', '/api/link-alert',
        '/api/qualification', '/api/qualification/targets', '/api/qualification/abc',
        '/api/qualification/abc/archive']


def filled_url(rule):
    return rule.rule.replace('<int:index>', '0').replace('<filename>', 'x.json').replace(
        '<campaign_id>', 'abc')


@pytest.mark.parametrize('method', ['GET', 'HEAD'])
@pytest.mark.parametrize('url', DATA)
def test_a_public_name_reads_no_data(app, method, url):
    response = request(app, method, url, 'evil.example:5000')

    assert response.status_code == 403
    if method == 'GET':
        body = response.get_json()
        assert body['message_key'] == 'srv.bad_host' and body['host'] == 'evil.example'


def test_every_route_but_the_pages_and_the_static_files_is_closed(app):
    """A route added later is closed too, unless it is listed as holding no data."""
    open_urls = {*PAGES, *PROBES}
    rules = [rule for rule in app.app.url_map.iter_rules()
             if 'GET' in rule.methods and rule.endpoint != 'static']

    for rule in rules:
        url = filled_url(rule)
        expected = 200 if url in open_urls else 403
        assert request(app, 'GET', url, 'evil.example').status_code == expected, url
    assert open_urls <= {rule.rule for rule in rules}


@pytest.mark.parametrize('url', ['/static/css/style.css', '/static/js/i18n.js'])
def test_a_public_name_still_gets_the_static_files(app, url):
    with request(app, 'GET', url, 'evil.example') as response:
        assert response.status_code == 200


def test_an_unknown_address_stays_unknown(app):
    assert request(app, 'GET', '/nowhere', 'evil.example').status_code == 404


@pytest.mark.parametrize('url', PAGES)
def test_a_page_under_a_public_name_holds_no_data(app, tmp_path, url):
    (tmp_path / 'results' / 'r.json').write_text('{"server": "secret-server.test"}')
    (tmp_path / 'servers.json').write_text('[{"name": "secret-name", "host": "10.9.8.7"}]')
    (tmp_path / 'ftp_config.json').write_text('{"host": "secret-ftp.test"}')

    page = request(app, 'GET', url, 'evil.example').get_data(as_text=True)

    assert 'id="host-refused"' in page
    for secret in ('secret-server.test', 'secret-name', '10.9.8.7', 'secret-ftp.test'):
        assert secret not in page


def test_a_listed_name_reads_the_data(app, tmp_path):
    (tmp_path / 'allowed_hosts').write_text('box.example.org\n')

    assert request(app, 'GET', '/api/history', 'box.example.org').status_code == 200


@pytest.mark.parametrize('url', ['/api/history', '/generate_204'])
def test_the_access_point_still_redirects(app, url):
    client = app.app.test_client()

    response = client.get(url, headers={'Host': 'connectivitycheck.gstatic.com'},
                          environ_overrides={host_guard.LOCAL_ADDRESS: '192.168.10.1'})

    assert response.status_code == 302
    assert response.headers['Location'] == 'http://192.168.10.1:5000/'
