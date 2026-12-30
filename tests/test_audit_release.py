"""Security audit: cleaning before an image is cloned, and the publishing workflow."""
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
README = (ROOT / 'image/README-IMAGE.md').read_text()
WORKFLOW = (ROOT / '.github/workflows/docker-publish.yml').read_text()


def cleaning_commands():
    return README.split('### Étape 1')[1].split('### Étape 2')[0]


@pytest.mark.parametrize('left_over', [
    '/root/speedbox-reparation-*', '/root/servers.json.bak',
    '/etc/network/interfaces*.bak', '/etc/network/interfaces*.speedbox-orig',
    '/etc/network/interfaces.d/*.bak', '/etc/network/interfaces.d/*.speedbox-orig',
    '/etc/network/.interfaces-*.tmp', '/etc/network/interfaces.d/.interfaces-*.tmp',
    '/opt/speedbox/config/*.tmp', '/opt/speedbox/servers.json.tmp',
])
def test_the_cleaning_removes_every_copy(left_over):
    removals = [line for line in cleaning_commands().splitlines() if line.startswith('rm ')]

    assert any(left_over in line.split() for line in removals)


def test_free_space_is_overwritten_after_the_removals_and_before_shutdown():
    commands = cleaning_commands()
    wipe = commands.index('dd if=/dev/zero of="$mount/speedbox-zero.fill"')

    assert commands.rindex('rm -rf /root/speedbox-reparation-*') < wipe
    assert commands.index('systemctl stop speedbox\n') < wipe
    assert wipe < commands.index('rm -f "$mount/speedbox-zero.fill"')
    assert wipe < commands.index('\n    shutdown -h now')


def test_every_action_is_pinned_by_commit_with_its_tag():
    uses = re.findall(r'uses: (.+)', WORKFLOW)

    assert uses
    for action in uses:
        assert re.fullmatch(r'[\w.-]+/[\w.-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+', action), action


def test_no_secret_is_written_into_a_script():
    scripts = re.findall(r'\n( +)run: \|\n((?:\1 .*\n|\n)+)', WORKFLOW)

    assert scripts
    for _, script in scripts:
        assert '${{ secrets.' not in script
    assert 'DOCKERHUB_TOKEN: ${{ secrets.DOCKERHUB_TOKEN }}' in WORKFLOW
    assert 'env.DOCKERHUB_TOKEN' in WORKFLOW
    assert 'DOCKERHUB_PASSWORD' not in WORKFLOW


def final_commands():
    """From the removal of the history to the end of the commands."""
    return cleaning_commands().split('> /root/.bash_history')[1].split('\n```')[0]


def test_the_history_held_by_the_shells_is_not_written_back():
    before, root = cleaning_commands().split('\nsudo -i\n', 1)

    assert 'history -c; unset HISTFILE' in before
    assert 'history -c; unset HISTFILE' in root.split('> /root/.bash_history')[1]


@pytest.mark.parametrize('active, swapoff_status, wiped, halted', [
    (True, 0, True, True), (False, 1, True, True), (True, 1, False, False),
])
def test_a_swap_file_in_use_that_cannot_be_released_stops_before_shutdown(
        tmp_path, active, swapoff_status, wiped, halted):
    swap, swaps = tmp_path / 'swap', tmp_path / 'swaps'
    swap.write_bytes(bytes(1024 * 1024))
    swaps.write_text(f'{swap}\tfile\t1020\t0\t-2\n' if active else '')
    script = final_commands().replace('/var/swap', str(swap)).replace('/proc/swaps', str(swaps))
    stubs = ''.join(f'{name}() {{ echo "ran {name}"; }}\n'
                    for name in ('systemctl', 'dd', 'mkswap', 'shutdown', 'sync', 'rm'))
    stubs += f'swapoff() {{ return {swapoff_status}; }}\nmountpoint() {{ return 1; }}\n'

    done = subprocess.run(['bash', '-c', stubs + script], capture_output=True, text=True,
                          timeout=30, check=False)

    assert ('ran mkswap' in done.stdout) == wiped
    assert ('ran shutdown' in done.stdout) == halted
    assert ('ATTENTION' in done.stdout) != halted
