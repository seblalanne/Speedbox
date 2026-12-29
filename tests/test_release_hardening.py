"""Image scripts, image preparation, ignored files and accessibility rules before release."""
import re
from itertools import pairwise
from pathlib import Path

import pytest

from qualification import SPEEDBOX_VERSION

ROOT = Path(__file__).parent.parent
STYLE = (ROOT / 'static/css/style.css').read_text()


@pytest.mark.parametrize('name', ['Automation_Custom_Script.sh', 'apply-config.sh'])
def test_the_access_point_offers_no_tkip(name):
    script = (ROOT / 'image' / name).read_text()

    assert 'TKIP' not in script and 'rsn_pairwise=CCMP' in script


@pytest.mark.parametrize('item', [
    'ssh_host_', 'dropbear_', 'speedbox-hostkeys.service', 'ssh-keygen -A', 'authorized_keys',
    'wpa_supplicant', 'dietpi-wifi', 'config/allowed_hosts',
])
def test_the_cloning_procedure_removes_what_is_personal(item):
    assert item in (ROOT / 'image/README-IMAGE.md').read_text()


@pytest.mark.parametrize('name', ['.gitignore', '.dockerignore'])
@pytest.mark.parametrize('path', ['config/qualification_targets.json', 'config/allowed_hosts'])
def test_private_configuration_stays_out_of_git_and_the_image(name, path):
    assert path in (ROOT / name).read_text().splitlines()


def test_a_container_stops_when_docker_asks():
    """Python running as process 1 ignores SIGTERM: Docker would wait, then kill it."""
    assert '\nSTOPSIGNAL SIGINT\n' in (ROOT / 'Dockerfile').read_text()


def test_the_docker_image_holds_every_module():
    dockerfile = (ROOT / 'Dockerfile').read_text()

    packages = [folder.parent.name for folder in ROOT.glob('*/__init__.py')]

    assert all(module.name in dockerfile for module in ROOT.glob('*.py'))
    assert 'web' in packages
    assert all(f'COPY {name}/ {name}/\n' in dockerfile for name in packages)


def rule(selector):
    return re.search(rf'^{re.escape(selector)} \{{(.*?)\}}', STYLE, re.MULTILINE)[1]


def test_cards_may_shrink_on_a_narrow_screen():
    assert 'min-width: 0' in rule('.card')


def test_the_focus_ring_is_not_animated_in():
    """`transition: all` would start the outline from the blue of the link."""
    assert not re.search(r'transition: [\d.]+s', rule('.card'))
    assert 'color: inherit' in rule('.card-link')


def test_fields_have_a_two_pixel_focus_ring():
    assert 'outline: 2px solid' in rule('.form-group input:focus, .form-group select:focus')


def test_speedtest_headings_follow_the_title_level():
    page = (ROOT / 'templates/speedtest.html').read_text()
    levels = [int(level) for level in re.findall(r'<h([1-6])[ >]', page)]

    assert levels[0] == 1 and levels[1] == 2
    assert all(after - before <= 1 for before, after in pairwise(levels))


def test_nothing_in_a_card_is_wider_than_a_narrow_screen():
    """Measured at 320 px: a saved server row, and the history chart before its data."""
    page = (ROOT / 'templates/speedtest.html').read_text()

    assert 'margin-bottom:6px;min-width:0;max-width:100%;' in page
    assert 'max-width: 100%' in rule('.card canvas')


README_IMAGE = (ROOT / 'image/README-IMAGE.md').read_text()


@pytest.mark.parametrize('item', [
    'sudo -i', 'systemctl enable speedbox-hostkeys.service && rm -f /etc/ssh/ssh_host_',
    'rm -f "$key"', 'config/private-*.tmp', 'config/servers-*.tmp', '\n    shutdown -h now',
])
def test_the_cloning_commands_cannot_half_succeed(item):
    assert item in README_IMAGE


def test_the_root_shell_comes_before_the_cleaning():
    assert README_IMAGE.index('sudo -i') < README_IMAGE.index('results/*.json')
    assert 'sudo shutdown' not in README_IMAGE


def test_a_new_host_key_is_flushed_to_the_card():
    script = README_IMAGE.split("<< 'HOSTKEYS'\n")[1].split('\nHOSTKEYS')[0]

    assert script.index('rm -f "$key"') < script.index('dropbearkey -t')
    assert script.rstrip().endswith('sync\nexit "$status"')


def test_a_key_that_could_not_be_created_fails_the_service():
    script = README_IMAGE.split("<< 'HOSTKEYS'\n")[1].split('\nHOSTKEYS')[0]

    assert 'ssh-keygen -A || status=1' in script
    assert 'dropbearkey -t "$type" -f "$key" || status=1' in script


@pytest.mark.parametrize('word', ['authorized_keys', 'identité SSH', 'Pi source perd'])
def test_the_source_machine_is_warned_before_the_cleaning(word):
    warning = README_IMAGE[:README_IMAGE.index('sudo -i')].split('### Étape 1')[1]

    assert word in warning


def test_the_pages_show_the_version_of_the_package(app):
    page = app.app.test_client().get('/').get_data(as_text=True)

    assert f'v{SPEEDBOX_VERSION}</a>' in page
    assert 'v2.' not in (ROOT / 'templates/base.html').read_text()
