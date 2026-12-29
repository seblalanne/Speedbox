"""Fail on any ruff remark that the frozen reference does not hold.

The reference counts the remarks by file and rule, so that moving a line changes nothing.
`--update` freezes the current state again: only after reading what it adds.
"""
import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / 'tools' / 'ruff-baseline.json'
# ruff answers 1 when it has remarks, anything above when it could not check.
RUFF_REMARKS = 1


def remarks():
    done = subprocess.run(['ruff', 'check', '--no-cache', '--output-format=json', '.'],
                          cwd=ROOT, capture_output=True, text=True, check=False)
    if done.returncode > RUFF_REMARKS:
        raise SystemExit(f'ruff could not check: {done.stderr.strip()}')
    return json.loads(done.stdout)


def _key(remark):
    path = Path(remark['filename'])
    name = path.relative_to(ROOT) if path.is_absolute() else path
    return f'{name.as_posix()} {remark["code"]}'


def count(found):
    return dict(sorted(Counter(map(_key, found)).items()))


def compare(current, reference):
    """(keys with more remarks than the reference, keys with fewer)."""
    more = {k: n - reference.get(k, 0) for k, n in current.items() if n > reference.get(k, 0)}
    fewer = {k: n - current.get(k, 0) for k, n in reference.items() if n > current.get(k, 0)}
    return more, fewer


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--update', action='store_true', help='freeze the current remarks')
    args = parser.parse_args(argv)
    found = remarks()
    current = count(found)
    if args.update:
        BASELINE.write_text(json.dumps(current, indent=1) + '\n')
        print(f'{sum(current.values())} remarks frozen')
        return 0
    more, fewer = compare(current, json.loads(BASELINE.read_text()))
    for remark in found:
        if _key(remark) in more:
            print(f'{_key(remark)}, line {remark["location"]["row"]}: {remark["message"]}')
    for key, number in more.items():
        print(f'NEW: {number} more than the reference for {key}')
    if fewer:
        print(f'{sum(fewer.values())} remarks gone: run with --update to tighten the reference')
    print(f'{sum(current.values())} remarks, {sum(more.values())} new')
    return 1 if more else 0


if __name__ == '__main__':
    sys.exit(main())
