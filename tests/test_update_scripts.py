"""The update step of the install scripts never loses a list rewritten by the interface."""
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SCRIPTS = ['install.sh', 'image/Automation_Custom_Script.sh', 'image/apply-config.sh']
LISTS = ['servers.json', 'config/public_servers.json']


def update_block(name):
    return re.search(r'^# --- mise a jour : debut ---\n.*?^# --- mise a jour : fin ---$',
                     (ROOT / name).read_text(), re.DOTALL | re.MULTILINE)[0]


def environment():
    return {**os.environ, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_SYSTEM': os.devnull}


def git(folder, *args):
    identity = ['-c', 'user.name=t', '-c', 'user.email=t@test']
    return subprocess.run(['git', *identity, *args], cwd=folder, env=environment(), check=True,
                          capture_output=True, text=True).stdout


def publish(origin, lists, code):
    for name in LISTS:
        (origin / name).parent.mkdir(exist_ok=True)
        (origin / name).write_text(lists)
    (origin / 'app.py').write_text(code)
    git(origin, 'add', '-A')
    git(origin, 'commit', '-qm', code)


def clone_of(tmp_path, upstream_lists):
    origin = tmp_path / 'origin'
    origin.mkdir()
    git(origin, 'init', '-q', '-b', 'main')
    publish(origin, 'first', 'first')
    git(tmp_path, 'clone', '-q', str(origin), 'clone')
    publish(origin, upstream_lists, 'second')
    return tmp_path / 'clone'


@pytest.fixture
def clone(tmp_path):
    return clone_of(tmp_path, 'second')  # upstream changes the lists too: the worst case


def update(folder, before=''):
    script = f'set -e\n{update_block("install.sh")}\n{before}\nupdate_repo\necho done'
    return subprocess.run(['bash', '-c', script], cwd=folder, env=environment(), check=False,
                          capture_output=True, text=True)


def signal_after(command, signal):
    """Shell code that sends `signal` to the script right after one git command."""
    return (f'git() {{ local s=0; command git "$@" || s=$?; '
            f'[ "$1" != {command} ] || kill -{signal} $$; return $s; }}')


def modify(clone):
    for name in LISTS:
        (clone / name).write_text('mine')
    (clone / 'servers.json').chmod(0o600)


def lists(clone):
    return [(clone / name).read_text() for name in LISTS]


def backups(clone):
    return [p.read_text() for p in (clone / 'config').glob('backup-*/servers.json')]


def assert_restored(clone):
    assert lists(clone) == ['mine', 'mine']
    assert (clone / 'servers.json').stat().st_mode & 0o777 == 0o600
    assert set(backups(clone)) == {'mine'}


@pytest.mark.parametrize('name', SCRIPTS)
def test_every_script_updates_the_same_way(name):
    assert update_block(name) == update_block('install.sh')
    assert 'git pull' not in (ROOT / name).read_text()
    subprocess.run(['bash', '-n', str(ROOT / name)], check=True)


def test_lists_unchanged_upstream_are_never_touched(tmp_path):
    clone = clone_of(tmp_path, 'first')
    modify(clone)

    result = update(clone, 'git() { [ "$1" != checkout ] || exit 9; command git "$@"; }')

    assert result.returncode == 0, result.stderr
    assert (clone / 'app.py').read_text() == 'second'
    assert lists(clone) == ['mine', 'mine']
    assert not list((clone / 'config').glob('backup-*'))


def test_modified_lists_are_saved_and_put_back(clone):
    modify(clone)

    result = update(clone)

    assert result.returncode == 0, result.stderr
    assert (clone / 'app.py').read_text() == 'second'
    assert_restored(clone)
    assert not (clone / 'config' / 'backup-pending').exists()


def test_untouched_lists_follow_the_update_without_backup(clone):
    result = update(clone)

    assert result.returncode == 0, result.stderr
    assert lists(clone) == ['second', 'second']
    assert not list((clone / 'config').glob('backup-*'))


def test_a_failed_merge_puts_the_list_back_and_stops(clone):
    modify(clone)
    (clone / 'app.py').write_text('local change')

    result = update(clone)

    assert result.returncode != 0
    assert 'done' not in result.stdout
    assert_restored(clone)
    assert (clone / 'app.py').read_text() == 'local change'


@pytest.mark.parametrize('signal', ['INT', 'TERM', 'HUP'])
def test_an_interrupted_update_puts_the_list_back_at_once(clone, signal):
    modify(clone)

    result = update(clone, signal_after('checkout', signal))

    assert result.returncode != 0
    assert 'done' not in result.stdout
    assert_restored(clone)


@pytest.mark.parametrize('command', ['checkout', 'merge'])
def test_a_killed_update_is_repaired_by_the_next_run(clone, command):
    modify(clone)

    killed = update(clone, signal_after(command, 'KILL'))
    pending = clone / 'config' / 'backup-pending'

    assert killed.returncode != 0
    assert (pending / 'servers.json').read_text() == 'mine'

    result = update(clone)

    assert result.returncode == 0, result.stderr
    assert (clone / 'app.py').read_text() == 'second'
    assert_restored(clone)
    assert not pending.exists()


def test_the_repair_keeps_a_list_edited_since_and_the_saved_one(clone):
    modify(clone)
    update(clone, signal_after('merge', 'KILL'))
    (clone / 'servers.json').write_text('edited since')

    result = update(clone)

    assert result.returncode == 0, result.stderr
    assert (clone / 'servers.json').read_text() == 'edited since'
    assert set(backups(clone)) == {'mine'}


HOOK = """#!/bin/sh
# Kills the whole update once, while the merge has written the files but not yet moved the branch.
[ "$1" = prepared ] && grep -q refs/heads/main && [ ! -e .git/killed ] && : > .git/killed \\
    && kill -{signal} 0
exit 0
"""


def update_in_its_own_group(folder):
    script = f'set -e\n{update_block("install.sh")}\nupdate_repo\necho done'
    return subprocess.run(['setsid', '-w', 'bash', '-c', script], cwd=folder, env=environment(),
                          check=False, capture_output=True, text=True)


@pytest.mark.parametrize('signal', ['KILL', 'TERM', 'INT'])
def test_a_signal_during_the_merge_loses_nothing(clone, signal):
    modify(clone)
    hook = clone / '.git' / 'hooks' / 'reference-transaction'
    hook.write_text(HOOK.replace('{signal}', signal))
    hook.chmod(0o755)

    killed = update_in_its_own_group(clone)

    assert (clone / '.git' / 'killed').exists()
    assert 'done' not in killed.stdout
    if signal != 'KILL':
        assert_restored(clone)
    for lock in (clone / '.git').rglob('*.lock'):  # left by a killed git, as documented
        lock.unlink()

    result = update(clone)

    assert result.returncode == 0, result.stderr
    assert (clone / 'app.py').read_text() == 'second'
    assert lists(clone) == ['mine', 'mine']
    assert set(backups(clone)) == {'mine'}
    assert not (clone / 'config' / 'backup-pending').exists()


def test_an_empty_saved_copy_is_never_put_back(clone):
    pending = clone / 'config' / 'backup-pending'
    pending.mkdir(parents=True)
    (pending / 'servers.json').touch()

    result = update(clone)

    assert result.returncode == 0, result.stderr
    assert lists(clone) == ['second', 'second']


@pytest.mark.parametrize('name', SCRIPTS)
def test_the_saved_copy_is_on_disk_before_the_list_is_removed(name):
    assert re.search(r'\n +sync\n +mv -T "\$staging" config/backup-pending', update_block(name))


# --- The two ways an existing install could not be updated ---

def another_owner(clone):
    """Shell code making Git see every folder as another account's, the local origin excepted:
    on a real box origin is a web address, and only the installed folder is in question."""
    config = clone.parent / 'gitconfig'
    origin = clone.parent / 'origin'
    config.write_text(f'[safe]\n\tdirectory = {origin}\n\tdirectory = {origin}/.git\n')
    return f"export GIT_CONFIG_GLOBAL='{config}' GIT_TEST_ASSUME_DIFFERENT_OWNER=1"


def test_a_folder_owned_by_another_user_is_updated(clone):
    modify(clone)

    result = update(clone, another_owner(clone))

    assert result.returncode == 0, result.stderr
    assert (clone / 'app.py').read_text() == 'second'
    assert_restored(clone)


def test_a_branch_that_tracks_nothing_follows_origin(clone):
    git(clone, 'branch', '--unset-upstream')
    modify(clone)

    result = update(clone)

    assert result.returncode == 0, result.stderr
    assert (clone / 'app.py').read_text() == 'second'
    assert git(clone, 'rev-parse', '--abbrev-ref', '@{u}').strip() == 'origin/main'
    assert_restored(clone)


@pytest.mark.parametrize('leave', [['checkout', '-q', '-b', 'mine'],
                                   ['checkout', '-q', '--detach']])
def test_an_unknown_branch_stops_and_says_why(clone, leave):
    git(clone, *leave)
    modify(clone)

    result = update(clone)

    assert result.returncode != 0
    assert 'done' not in result.stdout
    assert 'origin' in result.stderr
    assert (clone / 'app.py').read_text() == 'first'
    assert lists(clone) == ['mine', 'mine']


def test_a_failure_midway_puts_the_lists_back_in_a_folder_of_another_user(clone):
    modify(clone)
    fail_second_checkout = (another_owner(clone) + '\n'
                            'git() { if [ "$1" = checkout ]; then n=$((n+1)); [ "$n" != 2 ] || return 9; fi;'
                            ' command git "$@"; }')

    result = update(clone, fail_second_checkout)

    assert result.returncode != 0
    assert_restored(clone)
