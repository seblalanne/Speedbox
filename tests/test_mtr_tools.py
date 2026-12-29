"""Unit tests of the pure MTR report parsing."""
import json

import pytest
from conftest import read_fixture

from measure.mtr_tools import parse_mtr_report


def test_parses_a_real_capture():
    report = parse_mtr_report(read_fixture('mtr_json_loopback.json'), 60)

    assert (report['src'], report['dst'], report['cycles']) == ('speedbox', '127.0.0.1', 5)
    assert [h['ip'] for h in report['hubs']] == ['127.0.0.1']


def test_uses_the_requested_cycles_when_the_report_is_empty():
    assert parse_mtr_report('{}', 60) == {'src': '', 'dst': '', 'cycles': 60, 'hubs': []}


def test_rejects_the_text_format():
    with pytest.raises(json.JSONDecodeError):
        parse_mtr_report(read_fixture('mtr_text_loopback.txt'), 5)
