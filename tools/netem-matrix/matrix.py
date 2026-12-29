"""iperf3 versions under netem: what the application reports against the counters of tc.

Exit status: 0 all runs within the thresholds, 1 a run failed, 2 the lab could not run.
"""
import argparse
import json
import signal
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

import lab
import runs
import verdict
from scenarios import (
    FULL_OPENINGS,
    FULL_PAIRS,
    OPENING_PAIR,
    QUICK_OPENINGS,
    QUICK_PAIRS,
    QUICK_SCENARIOS,
    SCENARIOS,
    VERSIONS,
)

EXIT_OK, EXIT_FAILED, EXIT_NO_LAB = 0, 1, 2
# iperf3 version from which the QuickTest reads the output as it runs.
STREAMING_VERSIONS = ('v318',)
_PRINTING = threading.Lock()


def _record(output, row, problems, raw):
    name = f'{row["client"]}-{row["server"]}.{row["scenario"]}.{row["direction"]}'
    (output / f'{name}.out').write_text(raw)
    with _PRINTING:
        figures = '' if 'drops' not in row else f' tc={row["drops"]} app={row.get("lost")}'
        print(f'{"FAIL" if problems else "ok  "} {name}{figures}'
              + ''.join(f'\n       {problem}' for problem in problems), flush=True)
    return {**row, 'failures': problems}


def _guarded(run):
    """A run that breaks is a failed run: it must not hide the others."""
    try:
        return run()
    except Exception as failure:  # noqa: BLE001
        return {'error': repr(failure)[:300]}, ''


def _with_pair(campaign, pair, label, body):
    """`body(client, server, address)` between two fresh containers."""
    names = []
    try:
        for role, version in (('c', pair[0]), ('s', pair[1])):
            names = [*names, campaign.start(f'{role}-{label}', version)]
        return body(*names, lab.address(names[1]))
    finally:
        for name in names:
            campaign.stop(name)


def _scenario_row(output, ends, pair, scenario, direction):
    row, raw = _guarded(partial(runs.run_scenario, *ends, direction, scenario,
                                pair[0] in STREAMING_VERSIONS))
    row = {'client': pair[0], 'server': pair[1], 'scenario': scenario.name,
           'direction': direction, **row}
    problems = _problems(partial(verdict.failures, row, scenario))
    return _record(output, row, problems, raw)


def _scenario_rows(campaign, output, names, pair):
    def body(*ends):
        return [_scenario_row(output, ends, pair, scenario, direction)
                for scenario in (SCENARIOS[name] for name in names)
                for direction in scenario.directions]

    return _with_pair(campaign, pair, '-'.join(pair), body)


def _opening_rows(campaign, output, case):
    kind, direction = case

    def body(client, server, address):
        row, raw = _guarded(lambda: runs.run_opening(client, server, address, direction, kind))
        row = {'client': OPENING_PAIR[0], 'server': OPENING_PAIR[1],
               'scenario': f'opening_{kind}', 'direction': direction, **row}
        problems = _problems(lambda: verdict.opening_failures(row, kind))
        return [_record(output, row, problems, raw)]

    return _with_pair(campaign, OPENING_PAIR, f'{kind}-{direction}', body)


def _problems(judge):
    """A row the verdict cannot read fails."""
    try:
        return judge()
    except (KeyError, TypeError, ValueError) as failure:
        return [f'unreadable result: {failure!r}']


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--full', action='store_true',
                        help='9 version pairs and every scenario (default: quick)')
    parser.add_argument('--scenario', action='append', choices=sorted(SCENARIOS),
                        help='only these scenarios, without the opening cases')
    parser.add_argument('--jobs', type=int, default=4, help='version pairs run at once')
    parser.add_argument('--output', type=Path, help='where raw outputs and matrix.json go')
    parser.add_argument('--rebuild', action='store_true', help='rebuild the images')
    return parser.parse_args(argv)


def plan(args):
    """(version pairs, scenario names, opening cases)."""
    pairs = FULL_PAIRS if args.full else QUICK_PAIRS
    names = args.scenario or (tuple(SCENARIOS) if args.full else QUICK_SCENARIOS)
    openings = () if args.scenario else (FULL_OPENINGS if args.full else QUICK_OPENINGS)
    return pairs, names, openings


def run_campaign(campaign, output, args):
    pairs, names, openings = plan(args)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [*(pool.submit(_scenario_rows, campaign, output, names, p) for p in pairs),
                   *(pool.submit(_opening_rows, campaign, output, c) for c in openings)]
        try:
            return [row for future in futures for row in future.result()]
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            campaign.close()  # the runs in progress end with their containers
            raise


def _interrupt(signum, frame):
    raise KeyboardInterrupt


def main(argv=None):
    args = parse_args(argv)
    signal.signal(signal.SIGTERM, _interrupt)
    output = args.output or Path(tempfile.mkdtemp(prefix=f'{lab.PREFIX}-'))
    output.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    campaign = lab.Lab()
    try:
        lab.build_images(VERSIONS, args.rebuild)
        campaign.open()
        rows = run_campaign(campaign, output, args)
    except (lab.LabError, OSError) as failure:
        print(f'the lab cannot run: {failure}', file=sys.stderr)
        return EXIT_NO_LAB
    finally:
        campaign.close()
    (output / 'matrix.json').write_text(json.dumps(rows, indent=1))
    failed = sum(bool(row['failures']) for row in rows)
    print(f'{len(rows)} runs, {failed} failed, {time.monotonic() - started:.0f} s. '
          f'Outputs: {output}')
    return EXIT_FAILED if failed or not rows else EXIT_OK


if __name__ == '__main__':
    sys.exit(main())
