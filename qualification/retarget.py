# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Which server each line aims at, and what may replace one that does not answer."""
from qualification import model, plan


def target_id(campaign, line):
    """The server chosen for this line since the questionnaire, else the answer given there."""
    return line.get('server_id') or campaign['context']['targets'].get(line['target'])


def host(campaign, line, catalog):
    if line['target'] == plan.SITE_B_TARGET:
        return (campaign['context']['site_b_server'] or {}).get('host')
    target = catalog.get(target_id(campaign, line))
    return target.host if target else None


def hosts(campaign, catalog):
    """{line: host name} of the lines whose server is known."""
    found = {line['id']: host(campaign, line, catalog) for line in campaign['lines']}
    return {line_id: name for line_id, name in found.items() if name}


def allowed(campaign, line_id, catalog):
    """Servers this line may take: not its own, nor one of another target of the matrix.

    Three different paths are what lets a fault be told from a server's problem.
    """
    line = model.line(campaign, line_id)
    taken = {target_id(campaign, other) for other in campaign['lines']
             if other['target'] != line['target']}
    taken.add(target_id(campaign, line))
    found = [target for target in catalog.targets if target.udp and target.id not in taken]
    # The first one is proposed: those whose answer has been checked come first.
    return sorted(found, key=lambda target: target.verified_on is None)


def choices(campaign, catalog):
    """{line: [{id, host}]} for the lines that are not measured yet."""
    return {line['id']: [{'id': target.id, 'host': target.host}
                         for target in allowed(campaign, line['id'], catalog)]
            for line in campaign['lines']
            if line['status'] != 'done' and line['target'] != plan.SITE_B_TARGET}
