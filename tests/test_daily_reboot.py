"""The daily reboot is added to the crontab, even on a machine that has none yet.

Only the reboot step of each script is run, with a `crontab` of its own on the PATH.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SCRIPTS = ['install.sh', 'image/Automation_Custom_Script.sh', 'image/apply-config.sh']
REBOOT = '0 4 * * * /sbin/reboot'

# `-l` fails without a crontab, like the real one; `-` replaces it with the standard input,
# once that is complete: the script reads the old crontab while writing the new one.
FAKE_CRONTAB = """#!/bin/sh
if [ "$1" = -l ]; then
    [ -f "$STORE" ] || { echo "no crontab for root" >&2; exit 1; }
    cat "$STORE"
else
    cat > "$STORE.new" && mv "$STORE.new" "$STORE"
fi
"""


def reboot_step(script):
    text = (ROOT / script).read_text()
    step = re.search(r'^(?:echo[^\n]*|# 7\. )Reboot quotidien.*?OK[^\n]*$', text,
                     re.MULTILINE | re.DOTALL)
    return 'set -e\n' + step[0]


@pytest.fixture
def machine(tmp_path):
    """A PATH holding the fake crontab and the few tools the step needs, nothing else."""
    tools = tmp_path / 'bin'
    tools.mkdir()
    for name in ('cat', 'grep', 'mv'):
        (tools / name).symlink_to(shutil.which(name))
    (tools / 'crontab').write_text(FAKE_CRONTAB)
    (tools / 'crontab').chmod(0o755)
    store = tmp_path / 'crontab'

    def run(script):
        subprocess.run([shutil.which('bash'), '-c', reboot_step(script)], check=True,
                       env={'PATH': str(tools), 'STORE': str(store)}, capture_output=True)
        return store.read_text().splitlines()

    run.store = store
    return run


@pytest.mark.parametrize('script', SCRIPTS)
def test_is_installed_on_a_machine_without_a_crontab(machine, script):
    assert machine(script) == [REBOOT]


@pytest.mark.parametrize('script', SCRIPTS)
def test_existing_lines_are_kept_and_nothing_is_duplicated(machine, script):
    machine.store.write_text('# mine\n*/5 * * * * /usr/local/bin/check\n')

    machine(script)

    assert machine(script) == ['# mine', '*/5 * * * * /usr/local/bin/check', REBOOT]
