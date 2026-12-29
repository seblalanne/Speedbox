"""The saved servers live in config/ and are taken over from older installations without loss."""
import json
import os
import stat

import pytest

from storage import server_store

OLD_DEFAULT = server_store.LEGACY_SHIPPED
NEW_DEFAULT = [{'name': 'new', 'host': 'new.test', 'port': 1, 'port_end': 9}]
MINE = [{'name': 'mine', 'host': '10.99.0.1', 'port': 5201, 'favorite': True}]


@pytest.fixture
def files(tmp_path):
    paths = server_store.Paths(str(tmp_path / 'config' / 'servers.json'),
                               str(tmp_path / 'servers.json'),
                               str(tmp_path / 'default.json'))
    write(paths.default, NEW_DEFAULT)
    return paths


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as handle:
        handle.write(data if isinstance(data, str) else json.dumps(data))


def read(path):
    with open(path) as handle:
        return handle.read()


def test_a_new_installation_starts_with_the_shipped_list(files):
    assert server_store.load(files) == NEW_DEFAULT
    assert json.loads(read(files.user)) == NEW_DEFAULT


@pytest.mark.parametrize('legacy', [MINE, [], [*OLD_DEFAULT, *MINE]])
def test_a_list_edited_by_an_earlier_version_is_taken_over(files, legacy):
    write(files.legacy, legacy)

    assert server_store.load(files) == legacy
    assert json.loads(read(files.user)) == legacy
    assert json.loads(read(files.legacy)) == legacy


def test_an_untouched_earlier_list_gets_the_new_default(files):
    write(files.legacy, OLD_DEFAULT)

    assert server_store.load(files) == NEW_DEFAULT


def test_the_earlier_list_is_taken_over_only_once(files):
    write(files.user, [])
    write(files.legacy, MINE)

    assert server_store.load(files) == []


@pytest.mark.parametrize('content', ['', '{broken', '{"a": 1}', '["text"]', b'\xff\xfe'])
@pytest.mark.parametrize('which', ['user', 'legacy'])
def test_an_unreadable_list_is_reported_and_left_as_it_is(files, which, content):
    path = getattr(files, which)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    raw = content if isinstance(content, bytes) else content.encode()
    with open(path, 'wb') as handle:
        handle.write(raw)

    with pytest.raises(server_store.ServerListError):
        server_store.load(files)

    with open(path, 'rb') as handle:
        assert handle.read() == raw
    assert which == 'user' or not os.path.exists(files.user)


def test_a_list_that_cannot_be_opened_is_not_replaced(files):
    os.makedirs(files.user)

    with pytest.raises(server_store.ServerListError):
        server_store.load(files)


def test_without_any_file_the_list_is_empty(files):
    os.unlink(files.default)

    assert server_store.load(files) == []
    assert not os.path.exists(files.user)


def test_an_unwritable_config_still_shows_the_earlier_list(files, monkeypatch):
    write(files.legacy, MINE)
    monkeypatch.setattr(os, 'replace', failing)

    assert server_store.load(files) == MINE
    assert not os.path.exists(files.user)


def failing(*args):
    raise OSError('disk full')


def test_a_failed_save_keeps_the_previous_list_and_no_temporary_file(files, monkeypatch):
    write(files.user, MINE)
    monkeypatch.setattr(os, 'replace', failing)

    with pytest.raises(OSError):
        server_store.save(files, [])

    assert json.loads(read(files.user)) == MINE
    assert os.listdir(os.path.dirname(files.user)) == ['servers.json']


@pytest.mark.parametrize('mode', [0o600, 0o640, 0o664])
def test_saving_keeps_the_permissions(files, mode):
    write(files.user, MINE)
    os.chmod(files.user, mode)

    server_store.save(files, [])

    assert stat.S_IMODE(os.stat(files.user).st_mode) == mode


def test_the_taken_over_list_keeps_its_permissions(files):
    write(files.legacy, MINE)
    os.chmod(files.legacy, 0o600)

    server_store.load(files)

    assert stat.S_IMODE(os.stat(files.user).st_mode) == 0o600


def test_a_new_list_is_readable_like_before(files):
    server_store.save(files, MINE)

    assert stat.S_IMODE(os.stat(files.user).st_mode) == 0o644


def test_saving_follows_a_symbolic_link(files, tmp_path):
    target = str(tmp_path / 'elsewhere.json')
    write(target, MINE)
    os.makedirs(os.path.dirname(files.user))
    os.symlink(target, files.user)

    server_store.save(files, [])

    assert os.path.islink(files.user)
    assert json.loads(read(target)) == []


def pending(files):
    return os.path.join(os.path.dirname(files.user), 'backup-pending', 'servers.json')


def test_a_list_set_aside_by_an_interrupted_update_comes_first(files):
    write(pending(files), MINE)
    write(files.legacy, OLD_DEFAULT)

    assert server_store.load(files) == MINE
    assert json.loads(read(pending(files))) == MINE


def test_a_list_set_aside_does_not_replace_the_current_one(files):
    write(files.user, [])
    write(pending(files), MINE)

    assert server_store.load(files) == []


@pytest.mark.parametrize('content', ['', '{broken'])
def test_an_unreadable_copy_set_aside_does_not_hide_a_healthy_list(files, content, caplog):
    write(pending(files), content)
    write(files.legacy, MINE)

    assert server_store.load(files) == MINE
    assert pending(files) in caplog.text
    assert read(pending(files)) == content


@pytest.mark.parametrize('legacy', [None, OLD_DEFAULT])
def test_an_unreadable_copy_that_may_be_the_only_one_is_reported(files, legacy):
    write(pending(files), '{broken')
    if legacy:
        write(files.legacy, legacy)

    with pytest.raises(server_store.ServerListError, match='backup-pending'):
        server_store.load(files)

    assert not os.path.exists(files.user)
    assert read(pending(files)) == '{broken'
