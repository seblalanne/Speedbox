"""Every iperf3 reader against altered captures, generated from a fixed seed.

Two promises: no reader raises, whatever it is given; and when data is removed, a figure
stays what it was or becomes unknown. Never a 0, nor another value, made out of nothing.
A failing case names its fixture and number: the same seed builds it again.
"""
import copy
import json
import math
import random

from conftest import FIXTURES

from measure import iperf_stream, server_text
from measure.iperf_tools import (
    decode_output,
    extract_raw,
    judge_udp_step,
    out_of_order,
    summarize_manual_end,
    summarize_manual_interval,
    summarize_quicktest_end,
    summarize_reverse_interval,
)
from measure.server_report import parse_client_intervals, parse_server_intervals
from qualification import measures, opening

SEED = 20261224
CASES_PER_FIXTURE = 250
REQUESTED_BPS = 10_000_000
REPORTS = sorted(p for p in FIXTURES.glob('*.json') if p.name.startswith(('udp_', 'tcp_')))
STREAMS = sorted(FIXTURES.glob('stream_*.jsonl'))
JUNK = (None, '', 'x', '12', True, -1, 0, 7, 2.5, [], [None], ['x'], {}, {'sum': None},
        10 ** 30, 1e308, float('nan'), float('inf'))
# Gap a figure may move when one of the two sources that agreed on it is gone.
TOLERANCE_SHARE = 0.002
TOLERANCE_DATAGRAMS = 5
_LOSS = ('lost_packets', 'total_packets', 'download_lost_packets', 'download_total_packets')


def direction_of(report):
    test = report.get('start', {}).get('test_start', {})
    if test.get('bidir') or any('bidir_reverse' in key for key in report.get('end', {})):
        return 'bidir'
    return 'download' if test.get('reverse') else 'upload'


def paths(node, prefix=()):
    """Every place of a document that can be removed or replaced."""
    items = node.items() if isinstance(node, dict) else \
        enumerate(node) if isinstance(node, list) else ()
    for key, value in items:
        yield (*prefix, key)
        yield from paths(value, (*prefix, key))


def _pick(document, rng):
    """A path, shallow ones as likely as the many of the intervals."""
    found = list(paths(document))
    by_depth = {}
    for path in found:
        by_depth.setdefault(len(path), []).append(path)
    return rng.choice(by_depth[rng.choice(sorted(by_depth))])


def _parent(document, path):
    for key in path[:-1]:
        document = document[key]
    return document


def remove(document, rng):
    path = _pick(document, rng)
    del _parent(document, path)[path[-1]]


def replace(document, rng):
    path = _pick(document, rng)
    _parent(document, path)[path[-1]] = copy.deepcopy(rng.choice(JUNK))


def alter_text(text, rng, only_removing):
    """Server report with a line gone, cut or (unless `only_removing`) rewritten."""
    lines = text.split('\n')
    index = rng.randrange(len(lines))
    kinds = ['drop', 'stop'] if only_removing else ['drop', 'stop', 'cut', 'double', 'digit']
    kind = rng.choice(kinds)
    if kind == 'drop':
        changed = [*lines[:index], *lines[index + 1:]]
    elif kind == 'stop':
        changed = lines[:index]
    elif kind == 'cut':
        changed = [*lines[:index], lines[index][:rng.randrange(len(lines[index]) + 1)],
                   *lines[index + 1:]]
    elif kind == 'double':
        changed = [*lines[:index], lines[index], *lines[index:]]
    else:
        junk = rng.choice(['-', '9' * 400, '1.2.3', 'nan', ' '])
        changed = [*lines[:index], lines[index].replace(str(rng.randrange(10)), junk, 1),
                   *lines[index + 1:]]
    return '\n'.join(changed)


def mutate(original, rng, only_removing):
    document = copy.deepcopy(original)
    for _ in range(rng.choice((1, 1, 1, 2, 3))):
        text = document.get('server_output_text') if isinstance(document, dict) else None
        if isinstance(text, str) and rng.random() < 0.25:
            document['server_output_text'] = alter_text(text, rng, only_removing)
        elif document:
            (remove if only_removing or rng.random() < 0.4 else replace)(document, rng)
    return document


def read_report(stdout, direction, protocol):
    """What the three tests make of one output: their figures, and their live intervals."""
    report, error = decode_output(stdout, '', 0, 'bad json', 'failed')
    opening.is_opening_failure(stdout, error or '', False)
    if error is not None:
        return None
    end = report.get('end', {})
    found = {'quicktest': summarize_quicktest_end(end, protocol, direction, report),
             'manual': summarize_manual_end(end, protocol, direction, report)}
    extract_raw(report)
    if protocol == 'udp':
        judge_udp_step(found['quicktest'], report, REQUESTED_BPS, direction)
        found['order'] = out_of_order(report, direction)
        if direction != 'bidir':
            found['qualification'] = read_step(report, direction)
    found['live'] = [values for interval in report.get('intervals', [])
                     for values in (summarize_manual_interval(interval, protocol),
                                    summarize_reverse_interval(interval, protocol))
                     if values is not None]
    return found


def read_step(report, direction):
    figures = measures._udp_figures(report, direction)
    measures._judgement(figures, report, REQUESTED_BPS, direction)
    parse_client_intervals(report)
    parse_server_intervals(report)
    return figures


def _same(name, value, expected, total):
    if value is None or value == expected:
        return True
    if expected is None or type(value) not in (int, float):
        return False
    if name in _LOSS:
        return abs(value - expected) <= max(TOLERANCE_DATAGRAMS, total * TOLERANCE_SHARE)
    if name.endswith('lost_percent'):
        return abs(value - expected) <= max(TOLERANCE_SHARE * 100, 500 / max(total, 1))
    return math.isclose(value, expected, rel_tol=0.01, abs_tol=0.02)


def invented(found, original):
    """Figures that are neither what the whole capture says nor unknown."""
    wrong = []
    for reader in ('quicktest', 'manual', 'order', 'qualification'):
        total = (original.get('quicktest') or {}).get('total_packets') or 0
        for name, value in found.get(reader, {}).items():
            expected = original[reader].get(name)
            if isinstance(expected, str) or _same(name, value, expected, total):
                continue
            wrong.append(f'{reader}.{name}: {expected} -> {value}')
    known = [json.dumps(values, sort_keys=True) for values in original['live']]
    for values in found['live']:
        # `sender` only chooses the arrow shown beside the rate.
        if any(all(v is None or n == 'sender' or v == json.loads(k).get(n)
                   for n, v in values.items())
               for k in known):
            continue
        wrong.append(f'live: {values}')
    return wrong


def cases(path, only_removing):
    original = json.loads(path.read_text())
    rng = random.Random(f'{SEED}-{path.name}-{only_removing}')
    for number in range(CASES_PER_FIXTURE):
        yield number, original, mutate(original, rng, only_removing)


def test_the_corpus_covers_every_kind_of_run():
    kinds = {(p.name[:3], direction_of(json.loads(p.read_text()))) for p in REPORTS}
    assert len(REPORTS) >= 20 and len(STREAMS) >= 5
    assert {(protocol, way) for protocol in ('udp', 'tcp')
            for way in ('upload', 'download', 'bidir')} <= kinds


def _collect(problems):
    """One example of each kind of defect, with their number."""
    kinds = {}
    for case, problem in problems:
        kinds.setdefault(problem.split(':')[0], []).append(f'{case}: {problem}')
    return [f'{len(found)} x {found[0]}' for found in kinds.values()]


def _fuzz_reports(only_removing):
    for path in REPORTS:
        protocol, direction = path.name[:3], direction_of(json.loads(path.read_text()))
        original = read_report(path.read_text(), direction, protocol)
        for number, _, document in cases(path, only_removing):
            case = f'{path.name}#{number}'
            try:
                found = read_report(json.dumps(document), direction, protocol)
                # What the browser gets must be JSON: no NaN, no infinity.
                json.dumps(found, allow_nan=False)
            except Exception as failure:  # noqa: BLE001 - the defect looked for
                yield case, f'{type(failure).__name__} {_where(failure)}: {failure}'[:200]
                continue
            if only_removing and found is not None:
                for problem in invented(found, original):
                    yield case, problem


def _where(failure):
    frame = failure.__traceback__
    while frame.tb_next:
        frame = frame.tb_next
    return f'{frame.tb_frame.f_code.co_name}@{frame.tb_lineno}'


def test_no_reader_raises_on_an_altered_report():
    assert _collect(_fuzz_reports(only_removing=False)) == []


def test_missing_data_never_makes_a_figure_up():
    assert _collect(_fuzz_reports(only_removing=True)) == []


def test_a_cut_output_is_refused():
    rng = random.Random(SEED)
    for path in REPORTS:
        text = path.read_text().rstrip()
        for _ in range(CASES_PER_FIXTURE // 5):
            cut = text[:rng.randrange(len(text))]
            assert decode_output(cut, '', 0, 'bad json', 'failed') == (None, 'bad json')


def _alter_stream(lines, rng):
    """One line of a stream gone, cut, or with an altered event."""
    index = rng.randrange(len(lines))
    kind = rng.choice(('drop', 'cut', 'replace', 'replace', 'remove'))
    if kind == 'drop':
        new = []
    elif kind == 'cut':
        new = [lines[index][:rng.randrange(len(lines[index]))]]
    else:
        event = json.loads(lines[index])
        (remove if kind == 'remove' else replace)(event, rng)
        new = [json.dumps(event)]
    return [*lines[:index], *new, *lines[index + 1:]]


def _read_stream(lines):
    stdout = '\n'.join(lines)
    report, error = iperf_stream.decode_stream(stdout, '', 0, 'bad json', 'failed')
    for line in lines:
        event = iperf_stream.parse_line(line)
        if event and event[0] == 'interval':
            json.dumps(iperf_stream.live_value(event[1]), allow_nan=False)
    if error is None:
        read_report(json.dumps(report), direction_of(report), 'udp')
        read_report(json.dumps(report), direction_of(report), 'tcp')


def _fuzz_streams():
    rng = random.Random(SEED)
    for path in STREAMS:
        lines = path.read_text().splitlines()
        for number in range(CASES_PER_FIXTURE):
            try:
                _read_stream(_alter_stream(lines, rng))
            except Exception as failure:  # noqa: BLE001 - the defect looked for
                yield (f'{path.name}#{number}',
                       f'{type(failure).__name__} {_where(failure)}: {failure}'[:200])


def test_no_reader_raises_on_an_altered_stream():
    assert _collect(_fuzz_streams()) == []


def test_no_reader_of_the_server_text_raises_on_noise():
    rng = random.Random(SEED)
    texts = [t for p in REPORTS if (t := json.loads(p.read_text()).get('server_output_text'))]
    for _ in range(CASES_PER_FIXTURE * 8):
        text = rng.choice(texts)
        for _ in range(rng.randrange(1, 5)):
            text = alter_text(text, rng, only_removing=False)
        server_text.read(text, rng.choice((None, 0, 1, 4)))
    for junk in JUNK:
        server_text.read(junk)
