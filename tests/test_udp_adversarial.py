"""Damaged or unusual server reports: a figure is right, or unknown, never made up.

Real captures: datagrams reordered on 4 streams, and two-way tests (300 ms away, or cut at
the end against a 3.12 server).
"""
import json
import re

import pytest
from conftest import read_fixture

from measure.iperf_tools import summarize_manual_end
from measure.server_report import parse_server_intervals

# Percentage points: what an estimate may differ from the figure of the whole report.
CLOSE = 0.1


def capture(name):
    return json.loads(read_fixture(f'{name}.json'))


def figures(report, direction):
    return summarize_manual_end(report['end'], 'udp', direction, report)


@pytest.mark.parametrize('name, percent', [('udp_reorder_upload', 0.01),
                                           ('udp_reorder_mixed_upload', 0.01)])
def test_reordered_datagrams_are_not_lost(name, percent):
    found = figures(capture(name), 'upload')

    assert found['lost_percent'] == pytest.approx(percent, abs=CLOSE)


def test_a_negative_interval_loss_is_read():
    intervals = parse_server_intervals(capture('udp_reorder_upload'))

    assert sum(i['total'] for i in intervals) == 10420
    assert any(i['lost'] < 0 for i in intervals) or sum(i['lost'] for i in intervals) == 1


def test_a_clean_two_way_test_on_a_delayed_link_loses_nothing():
    found = figures(capture('udp_bidir_delay'), 'bidir')

    assert (found['lost_percent'], found['download_lost_percent']) == (0, 0)
    assert found['download_total_packets'] == 10418


def test_a_two_way_test_cut_at_its_end_loses_as_much_both_ways():
    """tc dropped 2537 of 10420 upwards; downwards the server went on 3.35 s too long."""
    found = figures(capture('udp_bidir_mixed_cut'), 'bidir')

    assert found['lost_percent'] == pytest.approx(24.3, abs=0.2)
    assert found['download_lost_percent'] == pytest.approx(23.4, abs=1)


def test_a_two_way_test_without_the_lines_of_the_server_uses_the_durations():
    report = {**capture('udp_bidir_delay'), 'server_output_text': ''}

    assert figures(report, 'bidir')['download_lost_percent'] == pytest.approx(0, abs=CLOSE)


SOURCES = [
    ('udp_p4_loss_upload', 'upload', ('lost_percent',)),
    ('udp_p4_delay_download', 'download', ('lost_percent',)),
    ('udp_p4_cut_download', 'download', ('lost_percent',)),
    ('udp_mixed_cut_upload', 'upload', ('lost_percent',)),
    ('udp_mixed_cut_download', 'download', ('lost_percent',)),
    ('udp_reorder_mixed_upload', 'upload', ('lost_percent',)),
    ('udp_bidir_delay', 'bidir', ('lost_percent', 'download_lost_percent')),
    ('udp_bidir_mixed_cut', 'bidir', ('lost_percent', 'download_lost_percent')),
    ('udp_mixed_loss_bidir', 'bidir', ('lost_percent', 'download_lost_percent')),
]


def is_stream(line, stream):
    return re.match(rf'\[\s*{stream}\]', line) is not None


def damaged(text):
    """Every way of losing or cutting a part of the server report."""
    lines = text.split('\n')
    for index in range(len(lines)):
        yield f'line {index} removed', lines[:index] + lines[index + 1:]
        half = lines[index][:len(lines[index]) // 2]
        yield f'line {index} cut', lines[:index] + [half] + lines[index + 1:]
    for stream in sorted({int(n) for n in re.findall(r'^\[\s*(\d+)\]', text, re.MULTILINE)}):
        yield f'stream {stream} removed', [x for x in lines if not is_stream(x, stream)]
    for share in (4, 2):
        yield f'truncated to 1/{share}', lines[:len(lines) // share]
    yield 'no summaries', [x for x in lines if not x.rstrip().endswith(('receiver', 'sender'))]
    yield 'empty', []


def altered(text):
    """A figure of one line changed."""
    lines = text.split('\n')
    for index, line in enumerate(lines):
        for pattern, value in ((r'(\d+)(?=\s*/\s*\d+)', '9999'), (r'(?<=/)\d+', '7'),
                               (r'(\d+)\s*$', '7')):
            changed = re.sub(pattern, value, line, count=1)
            if changed != line:
                yield f'line {index}: {changed}', lines[:index] + [changed] + lines[index + 1:]


def misleading(source, mutations):
    name, direction, keys = source
    report = capture(name)
    reference = figures(report, direction)
    wrong = []
    for label, lines in mutations(report['server_output_text']):
        found = figures({**report, 'server_output_text': '\n'.join(lines)}, direction)
        wrong += [(label, key, found[key], reference[key]) for key in keys
                  if found[key] is not None and abs(found[key] - reference[key]) > CLOSE]
    return wrong


@pytest.mark.parametrize('source', SOURCES, ids=[s[0] for s in SOURCES])
def test_a_damaged_server_report_never_changes_the_figure(source):
    assert misleading(source, damaged) == []


@pytest.mark.parametrize('source', SOURCES, ids=[s[0] for s in SOURCES])
def test_an_altered_figure_is_never_believed_far(source):
    """A lost or total count rewritten in one line: more than 1 point off is not shown."""
    assert [w for w in misleading(source, altered) if abs(w[2] - w[3]) > 1] == []


def test_a_total_of_the_client_that_contradicts_the_bytes_is_unknown():
    """3.12 server: 0 lost in the totals, 3216 datagrams missing from the bytes."""
    found = figures({**capture('udp_mixed_cut_upload'), 'server_output_text': ''}, 'upload')

    assert (found['lost_packets'], found['lost_percent'], found['jitter_ms']) == (None, None, None)
