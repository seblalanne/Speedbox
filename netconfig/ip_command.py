# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""The `ip` command."""
import subprocess


def run_ip(*arguments, check=True):
    return subprocess.run(['ip', *arguments], capture_output=True, text=True, check=check)


def ip_lines(*arguments):
    return [line.split() for line in run_ip(*arguments).stdout.splitlines()]


def replace_address(device, address):
    """`address` becomes the only one of `device`."""
    run_ip('addr', 'flush', 'dev', device, check=False)
    run_ip('addr', 'add', address, 'dev', device)
