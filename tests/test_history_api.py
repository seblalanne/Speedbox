"""History list without the raw iperf3 report; one result in full for its download."""
import json
from pathlib import Path

import pytest

import core.settings

RECORD = {'timestamp': '2026-01-01T00:00:00+00:00', 'test_type': 'iperf3',
          'iperf3': {'intervals': [1]}}


@pytest.fixture
def http(app):
    (Path(core.settings.RESULTS_DIR) / 'site_iperf3_20260101_000000Z.json').write_text(json.dumps(RECORD))
    return app.app.test_client()


def test_the_list_has_the_file_name_and_no_raw_report(http):
    [item] = http.get('/api/history').get_json()

    assert item['file'] == 'site_iperf3_20260101_000000Z.json'
    assert 'iperf3' not in item


def test_the_detail_is_the_full_stored_result(http):
    response = http.get('/api/history/site_iperf3_20260101_000000Z.json')

    assert response.get_json() == RECORD


@pytest.mark.parametrize('name', [
    'missing.json', 'clear', '.secret_key', '..%2Fservers.json', '..%5Cservers.json',
    'a.b.json', 'site_iperf3_20260101_000000Z.json%00', 'ftp_config.json%0A',
])
def test_the_detail_refuses_any_other_name(app, http, name):
    (Path(core.settings.CONFIG_DIR) / 'servers.json').write_text('{"secret": 1}')

    response = http.get('/api/history/' + name)

    assert response.status_code == 404
    assert b'secret' not in response.data


def test_the_detail_of_an_unreadable_file_is_not_found(app, http):
    (Path(core.settings.RESULTS_DIR) / 'broken.json').write_text('{')

    assert http.get('/api/history/broken.json').status_code == 404
