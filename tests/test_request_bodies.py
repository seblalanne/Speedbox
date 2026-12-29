"""A missing, unreadable or non-object body is refused and changes nothing."""
import subprocess
from pathlib import Path

import pytest

import core.settings
import web.servers

URLS = ['/api/network/apply', '/api/network/vlan', '/api/network/vlan/delete',
        '/api/ftp/config', '/api/ftp/test', '/api/ftp/send', '/api/servers']
BODIES = [{}, {'data': '{broken', 'content_type': 'application/json'},
          {'data': '["a"]', 'content_type': 'application/json'},
          {'data': 'mode=dhcp', 'content_type': 'application/x-www-form-urlencoded'},
          {'json': None}]


@pytest.mark.parametrize('url', URLS)
@pytest.mark.parametrize('body', BODIES, ids=['none', 'broken', 'list', 'form', 'null'])
def test_refuses_an_unusable_body(app, url, body):
    Path(core.settings.INTERFACES_FILE).write_text('untouched')

    response = app.app.test_client().post(url, **body)

    assert response.status_code == 400
    assert response.get_json()['message_key'] == 'srv.invalid_request'
    assert Path(core.settings.INTERFACES_FILE).read_text() == 'untouched'
    assert not Path(core.settings.FTP_CONFIG_FILE).exists()
    assert not Path(web.servers.SERVER_FILES.user).exists()


@pytest.mark.parametrize('body', [{}, {'mode': 'DHCP'}, {'mode': ''}, {'mode': None},
                                  {'ip': '10.0.0.2'}])
def test_apply_requires_an_explicit_mode(app, monkeypatch, body):
    run = []
    monkeypatch.setattr(subprocess, 'run', lambda cmd, **kwargs: run.append(cmd))
    Path(core.settings.INTERFACES_FILE).write_text('untouched')

    response = app.app.test_client().post('/api/network/apply', json=body)

    assert response.status_code == 400
    assert Path(core.settings.INTERFACES_FILE).read_text() == 'untouched'
    assert run == []
