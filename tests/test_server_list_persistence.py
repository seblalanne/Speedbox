"""The application, the image and the shipped files around the saved server list."""
import hashlib
import json
from pathlib import Path

import pytest

import web.servers

ROOT = Path(__file__).parent.parent
MINE = {'name': 'mine', 'host': '10.99.0.1', 'port': 5201, 'favorite': True}
# Content of the two files on `main` before version 2. A change here would make
# `git pull` fail on every installation whose interface has rewritten them.
FROZEN = {
    'servers.json': '98a6dc9a3df87badf904ccb868b4965404bfd43b7e3ec669fa2c74df43191cbf',
    'config/public_servers.json': 'd298865397b9d6216c724b6a7422bc3e416f5bca8f8429de5c9f4d3561bdbd72',
}


def test_the_list_is_kept_in_the_config_volume(app_module):
    assert web.servers.SERVER_FILES.user == '/opt/speedbox/config/servers.json'
    assert Path(web.servers.SERVER_FILES.legacy) == ROOT / 'servers.json'
    assert Path(web.servers.SERVER_FILES.default) == ROOT / 'defaults' / 'servers.json'


@pytest.mark.parametrize('name', FROZEN)
def test_files_rewritten_by_earlier_versions_are_never_changed(name):
    assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == FROZEN[name]


def test_the_frozen_list_is_the_one_treated_as_untouched():
    from storage import server_store

    assert json.loads((ROOT / 'servers.json').read_text()) == server_store.LEGACY_SHIPPED


def test_an_earlier_list_is_served_and_then_edited_in_config(app):
    legacy = Path(web.servers.SERVER_FILES.legacy)
    legacy.write_text(json.dumps([MINE]))
    client = app.app.test_client()

    assert client.get('/api/servers').get_json() == [MINE]
    assert client.delete('/api/servers/0').status_code == 200
    assert client.get('/api/servers').get_json() == []
    assert json.loads(legacy.read_text()) == [MINE]


@pytest.mark.parametrize('method, url, body', [
    ('get', '/api/servers', None),
    ('post', '/api/servers', {'name': 'n', 'host': 'h.test'}),
    ('delete', '/api/servers/0', None),
    ('post', '/api/servers/0/favorite', None),
])
def test_a_corrupt_list_is_refused_and_never_rewritten(app, method, url, body):
    path = Path(web.servers.SERVER_FILES.user)
    path.write_text('{broken')

    response = getattr(app.app.test_client(), method)(url, json=body)

    assert response.status_code == 500
    assert response.get_json()['message_key'] == 'srv.server_list_unreadable'
    assert path.read_text() == '{broken'


def test_the_quicktest_reports_a_corrupt_list(app, send):
    Path(web.servers.SERVER_FILES.user).write_text('{broken')

    assert send('start_quicktest', {}) == [
        ('quicktest_error', {'message_key': 'srv.server_list_unreadable'})]


def test_the_message_exists_in_both_languages():
    assert (ROOT / 'static/js/i18n.js').read_text().count("'srv.server_list_unreadable'") == 2


def test_the_image_holds_the_defaults_outside_the_volumes():
    dockerfile = (ROOT / 'Dockerfile').read_text()

    assert 'COPY defaults/ defaults/' in dockerfile


@pytest.mark.parametrize('name', ['README.md', 'README.docker.md', 'Dockerfile'])
def test_every_documented_docker_run_keeps_its_volumes(name):
    text = (ROOT / name).read_text().replace('\\\n', ' ')
    commands = [line for line in text.splitlines() if 'docker run ' in line]

    assert commands
    for command in commands:
        assert 'speedbox-config:/opt/speedbox/config' in command, command
        assert 'speedbox-results:/opt/speedbox/results' in command, command


def test_starting_the_application_takes_over_the_earlier_list(app):
    Path(web.servers.SERVER_FILES.legacy).write_text(json.dumps([MINE]))

    web.servers.take_over_servers()

    assert json.loads(Path(web.servers.SERVER_FILES.user).read_text()) == [MINE]


def test_starting_with_a_corrupt_list_logs_it_and_goes_on(app, caplog):
    Path(web.servers.SERVER_FILES.user).write_text('{broken')

    web.servers.take_over_servers()

    assert 'saved servers' in caplog.text
    assert Path(web.servers.SERVER_FILES.user).read_text() == '{broken'


@pytest.mark.parametrize('name, line', [
    ('.gitignore', 'speedbox-backup/'),
    ('.gitignore', 'config/backup-*/'),
    ('.dockerignore', 'speedbox-backup/'),
    ('.dockerignore', 'config/.fernet_key'),
    ('.dockerignore', 'config/servers-*.tmp'),
    ('.dockerignore', 'config/backup-*/'),
])
def test_secrets_and_backups_stay_out(name, line):
    assert line in (ROOT / name).read_text().splitlines()


def test_the_documented_docker_backup_is_outside_the_repository():
    text = (ROOT / 'README.docker.md').read_text()

    assert ' speedbox-backup/' not in text
    assert '~/speedbox-backup/' in text


def test_the_shipped_public_list_is_found_where_it_is_delivered():
    from storage import public_servers

    assert Path(public_servers.SHIPPED_FILE) == ROOT / 'defaults' / 'public_servers.json'
