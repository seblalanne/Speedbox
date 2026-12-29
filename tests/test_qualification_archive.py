"""Lot 5, step 7: archive, context sheet and README."""
import io
import json
import os
import re
import zipfile
from datetime import UTC, datetime

import pytest
from qualification_fakes import ANSWERS, Box, answer, line, udp_report

from qualification import archive, sheet

NOW = datetime(2026, 12, 23, 9, 30, 0, tzinfo=UTC)
NAME = re.compile(r'[A-Za-z0-9._/-]+')


@pytest.fixture
def box(tmp_path, monkeypatch, app, fake_popen):
    fake_popen(answer)
    return Box(tmp_path, monkeypatch)


def build(box, campaign):
    name, content = archive.build(campaign, box.store.directory(campaign['id']), NOW)
    with zipfile.ZipFile(io.BytesIO(content)) as zipped:
        return name, {item: zipped.read(item).decode() for item in zipped.namelist()}


def full(box, **changes):
    campaign = box.create(site_b_host='b', site_b_port=5201, **changes)
    for position in ('lan', 'termination', 'site_b'):
        campaign = box.run(campaign, position=position)
    return campaign


@pytest.mark.parametrize('iso, expected', [
    ('2026-01-15T12:00:00+00:00', '2026-01-15 12:00:00 UTC / 2026-01-15 13:00:00 Europe/Paris'),
    ('2026-07-15T23:30:00+00:00', '2026-07-15 23:30:00 UTC / 2026-07-16 01:30:00 Europe/Paris'),
    (None, '-'), ('x', '-'),
])
def test_times_are_given_in_utc_and_paris(iso, expected):
    assert sheet.both_times(iso) == expected


def test_without_time_zone_data_utc_remains(monkeypatch):
    def missing(name):
        raise sheet.ZoneInfoNotFoundError(name)

    monkeypatch.setattr(sheet, 'ZoneInfo', missing)

    assert sheet.both_times('2026-01-15T12:00:00+00:00').endswith('/ Europe/Paris: -')


def test_a_complete_archive(box):
    campaign = full(box)

    name, files = build(box, campaign)

    assert name == 'speedbox_REF-1_20261223T093000Z.zip'
    assert {'README.txt', 'context_sheet.txt', 'campaign.json'} <= set(files)
    assert json.loads(files['campaign.json']) == campaign
    assert all(NAME.fullmatch(item) and '..' not in item for item in files)
    ramps = [f for f in files if re.fullmatch(
        r'raw/T2-a1_REF-1_SiteA_C1_20M_\d{8}T\d{6}Z(-\d)?\.json', f)]
    assert len(ramps) == 1
    for label in ('mtr-idle', 'mtr-load', 'ping', 'mtu'):
        assert any(f.startswith(f'raw/T5-a1_REF-1_SiteB_C1_{label}_') for f in files), label
    assert any(f.startswith('raw/T2_REF-1_SiteA_tcp-x10_') for f in files)


def test_context_sheet(box):
    campaign = full(box, router_model='Box 3', business_description='slow\nat noon',
                    production_traffic='unknown')

    sheet = build(box, campaign)[1]['context_sheet.txt']

    for expected in ('REF-1', 'Box 3', 'slow\n    at noon', 'production_traffic_unknown',
                     'Europe/Paris', 'T6', 'speedtest.serverius.net', '3.17', 'eth0',
                     '2026-12-23 09:30:00 UTC', '5200'):
        assert expected in sheet, expected
    assert 'INCOMPLETE' not in sheet


def test_missing_lines_are_named(box):
    campaign = box.run(box.create(), lines=['T2'])

    name, files = build(box, campaign)

    assert name.endswith('_INCOMPLETE.zip')
    sheet = files['context_sheet.txt']
    assert 'INCOMPLETE' in sheet
    for missing in ('T1: pending', 'T3: pending', 'T6: not proposed'):
        assert missing in sheet


def test_an_interrupted_line_is_incomplete(box, fake_popen):
    campaign = full(box)
    fake_popen(lambda cmd: {'stdout': '{"error": "lost"}'} if cmd[0] == 'iperf3' else answer(cmd))
    broken = box.create()
    broken = box.run(broken, lines=['T2'])

    assert line(broken, 'T2')['status'] == 'failed'
    assert 'T2: failed' in build(box, broken)[1]['context_sheet.txt']
    assert not build(box, campaign)[0].endswith('_INCOMPLETE.zip')


def test_a_missing_mtr_makes_the_archive_incomplete(box, fake_popen):
    fake_popen(lambda cmd: {'returncode': 1, 'stderr': 'denied'}
               if cmd[0] == 'mtr' and '-c' in cmd else answer(cmd))

    name, files = build(box, full(box))

    assert name.endswith('_INCOMPLETE.zip')
    assert 'T1: MTR idle missing' in files['context_sheet.txt']


def test_an_empty_campaign_can_be_archived(box):
    name, files = build(box, box.create())

    assert name.endswith('_INCOMPLETE.zip')
    assert 'Europe/Paris' not in files['context_sheet.txt'].split('Lines')[1].split('T1')[0]


def test_loss_and_skipped_tcp_are_written(box, fake_popen):
    fake_popen(lambda cmd: udp_report(cmd, loss=5)
               if cmd[0] == 'iperf3' and '-u' in cmd else answer(cmd))

    sheet = build(box, full(box))[1]['context_sheet.txt']

    assert 'loss 0.5 %' in sheet
    assert 'udp_loss' in sheet


def test_nothing_outside_the_raw_folder_enters(box, tmp_path):
    campaign = box.create()
    directory = box.store.directory(campaign['id'])
    secret = tmp_path / '.secret_key'
    secret.write_text('TOPSECRET')
    os.symlink(secret, os.path.join(directory, 'raw', 'link.txt'))
    os.makedirs(os.path.join(directory, 'raw', 'folder'))
    for name in ('.hidden', 'bad name'):
        with open(os.path.join(directory, 'raw', name), 'w') as f:
            f.write('TOPSECRET')

    files = build(box, campaign)[1]

    assert not any(item.startswith('raw/') for item in files)
    assert 'TOPSECRET' not in ''.join(files.values())


def test_a_reference_starting_with_a_dot_gives_a_visible_name(box):
    campaign = box.create(circuit_ref='.x')

    assert build(box, campaign)[0].startswith('speedbox_x_')


def test_no_operator_brand_in_the_texts(box):
    files = build(box, full(box))[1]

    assert 'ielo' not in (files['README.txt'] + files['context_sheet.txt']).lower()


def test_download(app, monkeypatch):
    client = app.app.test_client()
    identifier = client.post('/api/qualification', json=ANSWERS).get_json()['campaign']['id']

    response = client.get(f'/api/qualification/{identifier}/archive')

    assert response.status_code == 200
    assert response.mimetype == 'application/zip'
    disposition = response.headers['Content-Disposition']
    assert 'attachment' in disposition and 'speedbox_REF-1_' in disposition
    assert zipfile.is_zipfile(io.BytesIO(response.data))
    assert client.get('/api/qualification/nope/archive').status_code == 404
