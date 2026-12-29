# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""The path at rest and under load, hop by hop. Pure values.

A trace is an MTR report (`hubs`) or holds `error`; phases are `idle`, `upload`, `download`.
"""
from measure.mtr_tools import SPIKE_DELTA_MS

PHASES = ('idle', 'upload', 'download')
_SILENT_LOSS = 100
_UNKNOWN_HOST = '???'


def _cell(hub):
    loss = hub.get('loss', 0)
    return {'hop': hub.get('hop'), 'host': hub.get('hostname') or hub.get('ip'),
            'ip': hub.get('ip'), 'loss': loss, 'loss_class': hub.get('loss_class'),
            **{key: hub[key] for key in ('asn', 'as_name') if hub.get(key) not in (None, '', 'AS???')},
            # A hop that never answered has no latency: unknown, never 0.
            'avg': None if loss >= _SILENT_LOSS else hub.get('avg')}


def _gap(cell, idle):
    """The cell with what separates it from the same place at rest."""
    loss = round(cell['loss'] - idle['loss'], 1)
    known = cell['avg'] is not None and idle['avg'] is not None
    delay = round(cell['avg'] - idle['avg'], 1) if known else None
    return {**cell, 'loss_delta': loss, 'avg_delta': delay, 'worse_loss': loss > 0,
            'worse_delay': delay is not None and delay > SPIKE_DELTA_MS}


def _against_rest(cell, idle):
    """The gap, only when both traces end on the same host: a silent hop is not one."""
    if cell['ip'] != idle['ip'] or cell['ip'] == _UNKNOWN_HOST:
        return {**cell, 'comparable': False}
    return _gap(cell, idle)


def _destination(traces):
    ends = {phase: _cell(trace['hubs'][-1])
            for phase, trace in traces.items() if trace.get('hubs')}
    idle = ends.get('idle')
    if idle is None:
        return ends
    return {phase: cell if phase == 'idle' else _against_rest(cell, idle)
            for phase, cell in ends.items()}


def _hops(traces):
    by_phase = {phase: {hub.get('hop'): _cell(hub) for hub in trace.get('hubs', [])}
                for phase, trace in traces.items()}
    numbers = sorted({number for hubs in by_phase.values() for number in hubs})
    return [{'hop': number,
             **{phase: hubs[number] for phase, hubs in by_phase.items() if number in hubs}}
            for number in numbers]


def compare(traces):
    """What the traces of one server say, side by side."""
    known = {phase: traces[phase] for phase in PHASES if phase in traces}
    return {'destination': _destination(known), 'hops': _hops(known),
            'errors': {phase: {key: trace[key] for key in ('error', 'error_key') if key in trace}
                       for phase, trace in known.items() if 'error' in trace}}
