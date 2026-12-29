"""Thresholds, and the verdict on one run. Pure: tested by tests/test_netem_matrix.py.

The reference is the drop counter of tc on the sending side(s). iperf3 counts the last
datagrams of a test and reordered ones a little differently, hence the tolerances
(largest gaps measured on 288 runs: 0.13 point, 0.21 under reordering).
"""
from scenarios import PAYLOAD_BYTES, RATE_BPS, SECONDS

# Gap allowed between the loss of the application and tc: a share of the datagrams emitted,
# never less than a few of them.
MAX_GAP_SHARE = 0.002
MAX_GAP_SHARE_REORDERED = 0.005
MIN_GAP_DATAGRAMS = 5
# Datagrams a direction must report as emitted: a smaller total is a made-up one.
EXPECTED_DATAGRAMS = RATE_BPS * SECONDS // 8 // PAYLOAD_BYTES
MIN_EMITTED_SHARE = 0.9


def allowed_gap(total, reordered):
    share = MAX_GAP_SHARE_REORDERED if reordered else MAX_GAP_SHARE
    return max(MIN_GAP_DATAGRAMS, round(total * share))


def _direction_failures(way, lost, total, dropped, reordered):
    if lost is None or total is None:
        return [f'{way}: loss unknown (tc dropped {dropped})']
    if total < EXPECTED_DATAGRAMS * MIN_EMITTED_SHARE:
        return [f'{way}: {total} datagrams emitted, {EXPECTED_DATAGRAMS} expected']
    gap = lost - dropped
    if abs(gap) > allowed_gap(total, reordered):
        limit = allowed_gap(total, reordered)
        return [f'{way}: application {lost}, tc {dropped}, gap {gap:+d} > {limit}']
    return []


def failures(row, scenario):
    """Why this run fails; empty when it passes. `row` holds one entry per direction."""
    if 'error' in row:
        return [f'error: {row["error"]}']
    if scenario.impaired and not sum(row['drops']):
        return ['the impairment was not applied: tc dropped nothing']
    ways = ('upload', 'download') if scenario.bidir else (row['direction'],)
    found = [problem
             for way, lost, total, dropped in zip(ways, row['lost'], row['total'], row['drops'],
                                                  strict=True)
             for problem in _direction_failures(way, lost, total, dropped, scenario.reordered)]
    if row.get('exceeded'):
        found = [*found, f'false overshoot: peak {row.get("peak")} Mbit/s']
    return found


def opening_failures(row, kind):
    """Verdict on a lost opening: measured after another attempt, or unknown, never 0."""
    if kind == 'blocked':
        if row.get('outcome') != 'not_measured':
            return [f'expected not_measured, got {row.get("outcome")}: {row.get("error")}']
        made_up = sorted(name for name, value in row['figures'].items() if value is not None)
        return [f'figures of a step that never opened: {made_up}'] if made_up else []
    if row.get('outcome') != 'measured':
        return [f'expected a measure, got {row.get("outcome")}: {row.get("error")}']
    if row.get('attempts', 0) < 2:
        return ['the opening was not lost: nothing was tried again']
    if not row['figures'].get('total_packets') or row['figures'].get('lost_packets') is None:
        return ['measured after a lost opening, but without figures']
    return []
