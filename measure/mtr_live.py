# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""`mtr --raw` read probe by probe, into the same hops as `mtr -j`. Pure values.

One line per event: `x pos seq` a probe sent, `p pos microseconds seq` its reply,
`h pos ip` and `d pos name` who answered; `pos` counts from 0. A name is printed once per
position at most, and no AS number: see `hop_lookup`. MPLS lines are left out, as the
`mtr -j` report holds no MPLS either.
"""
from statistics import mean, stdev

UNKNOWN_HOST = '???'
UNKNOWN_AS = 'AS???'
_DIGITS = 3
_NEW_HOP = {'ip': None, 'name': None, 'probes': ()}


def empty():
    """`cycle` counts the rounds started; `reach` is the furthest hop probed in each."""
    return {'hops': {}, 'cycle': 0, 'reach': 0, 'previous_reach': None}


def starts_cycle(line):
    return line.startswith('x 0 ')


def _change(state, position, changes):
    hop = state['hops'].get(position, _NEW_HOP)
    return {**state, 'hops': {**state['hops'], position: {**hop, **changes(hop)}}}


def _sent(state, position, seq):
    changed = _change(state, position, lambda hop: {'probes': (*hop['probes'], (seq, None))})
    if position:
        return {**changed, 'reach': max(state['reach'], position)}
    return {**changed, 'cycle': state['cycle'] + 1, 'reach': 0,
            'previous_reach': state['reach'] if state['cycle'] else None}


def _replied(state, position, microseconds, seq):
    milliseconds = round(microseconds / 1000, _DIGITS)
    return _change(state, position, lambda hop: {'probes': tuple(
        (sent, milliseconds if sent == seq else time) for sent, time in hop['probes'])})


def _addressed(state, position, address):
    # Several hosts may answer for a hop: mtr keeps the last one, and its name is not
    # that of the address before.
    return _change(state, position, lambda hop: {
        'ip': address, 'name': hop['name'] if hop['ip'] in (None, address) else None})


def _named(state, position, name):
    return _change(state, position, lambda hop: {'name': name})


_TEXT_LINES = {'h': _addressed, 'd': _named}
_NUMERIC_LINES = {'x': _sent, 'p': _replied}


def feed(state, line):
    """The state with one more line; a line that is not understood changes nothing."""
    kind, *values = line.split() or ['']
    try:
        if kind in _TEXT_LINES:
            position, value = values
            return _TEXT_LINES[kind](state, int(position), value)
        if kind in _NUMERIC_LINES:
            return _NUMERIC_LINES[kind](state, *(int(value) for value in values))
    except (ValueError, TypeError):
        return state
    return state


def _length(state, max_hops, settled):
    """How many hops mtr would report: up to the destination, else one silent hop more."""
    hops = state['hops']
    answering = [position for position, hop in hops.items() if hop['ip']]
    if not answering:
        return 0
    last = max(answering)
    first = min(position for position in answering if hops[position]['ip'] == hops[last]['ip'])
    is_complete = settled or state['previous_reach'] is None
    reach = state['reach'] if is_complete else state['previous_reach']
    # Once the destination has answered, mtr probes no further than it.
    return first + 1 if reach <= first else min(last + 2, max_hops)


def _times(hop, settled):
    """The reply time of each probe, None when lost; the one in flight is left out."""
    times = [time for _, time in hop['probes']]
    return times[:-1] if not settled and times and times[-1] is None else times


def _described(hop, looked_up):
    """(host as mtr -j writes it, AS number), with what was looked up for its address."""
    address = hop['ip']
    if not address:
        return UNKNOWN_HOST, UNKNOWN_AS
    found_name, as_number = looked_up.get(address, (None, None))
    name = hop['name'] or found_name
    host = f'{name} ({address})' if name and name != address else address
    return host, as_number or UNKNOWN_AS


def _figures(times):
    replies = [time for time in times if time is not None]
    lost = len(times) - len(replies)
    return {'Loss%': round(100 * lost / len(times), _DIGITS) if times else 0,
            'Snt': len(times),
            'Last': replies[-1] if replies else 0,
            'Avg': round(mean(replies), _DIGITS) if replies else 0,
            'Best': min(replies, default=0),
            'Wrst': max(replies, default=0),
            'StDev': round(stdev(replies), _DIGITS) if len(replies) > 1 else 0}


def addresses(state):
    """The addresses that have answered so far."""
    return [hop['ip'] for hop in state['hops'].values() if hop['ip']]


def hubs(state, max_hops, settled, looked_up=None):
    """Hops in the shape of `mtr -j`; `settled` once no more replies are expected.

    `looked_up` is {address: (name, AS number)}, either of which may be None.
    """
    described = []
    for number, position in enumerate(range(_length(state, max_hops, settled)), 1):
        hop = state['hops'].get(position, _NEW_HOP)
        host, as_number = _described(hop, looked_up or {})
        described.append({'count': number, 'host': host, 'ASN': as_number,
                          **_figures(_times(hop, settled))})
    return described


def samples(state, max_hops, settled):
    """The reply time of each probe of the last hop reported."""
    length = _length(state, max_hops, settled)
    return _times(state['hops'].get(length - 1, _NEW_HOP), settled) if length else []
