# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Questionnaire answered before a campaign: every value is checked on the server."""
from core.validation import (
    ValidationError,
    clean_text,
    parse_circuit_ref,
    parse_host,
    parse_int,
    parse_ipv4,
    parse_port,
)
from qualification import plan

# Largest subscribed rate accepted; the ramp itself is capped much lower.
MAX_SUBSCRIBED_MBPS = 400_000
CHOICES = {
    'second_site': ('yes', 'no'),
    'production_traffic': ('yes', 'no', 'unknown'),
    'service_type': ('l2', 'ip', 'unknown'),
    'symptom': ('permanent', 'intermittent', 'unknown'),
}
# field: (maximum length, several lines)
TEXTS = {
    'product': (100, False),
    'router_model': (100, False),
    'business_description': (2000, True),
    'wiring_description': (2000, True),
}


def _checked(field, value):
    if value is None:
        raise ValidationError('srv.qualif_invalid_field', field=field)
    return value


def _choice(data, field):
    value = data.get(field)
    return _checked(field, value if value in CHOICES[field] else None)


def _rate(data, field):
    return _checked(field, parse_int(data.get(field), 1, MAX_SUBSCRIBED_MBPS))


def _public_ip(data):
    value = data.get('public_ip', '')
    if value == '':
        return ''
    return _checked('public_ip', parse_ipv4(value))


def _site_b_server(data):
    """Address of an iperf3 server on the other site, or None when none is given."""
    host, port = data.get('site_b_host') or '', data.get('site_b_port') or ''
    if host == '' and port == '':
        return None
    name = parse_host(host)
    if name is None or ':' in name:
        raise ValidationError('srv.qualif_invalid_field', field='site_b_host')
    return {'host': name, 'port': _checked('site_b_port', parse_port(port))}


def _targets(data, catalog):
    chosen = data.get('targets', catalog.defaults)
    if not isinstance(chosen, dict):
        raise ValidationError('srv.qualif_invalid_field', field='targets')
    ids = [chosen.get(slot) for slot in plan.TARGET_SLOTS]
    if any(not isinstance(i, str) or catalog.get(i) is None for i in ids) or len(set(ids)) < 3:
        raise ValidationError('srv.qualif_invalid_field', field='targets')
    return dict(zip(plan.TARGET_SLOTS, ids))


def _distinct_paths(data):
    value = data.get('distinct_paths', False)
    return _checked('distinct_paths', value if isinstance(value, bool) else None)


def _local_test(data):
    """Optional: the box also moves to the local network, to compare."""
    value = data.get('local_test', 'no')
    return _checked('local_test', value if value in ('yes', 'no') else None)


def parse_context(data, catalog):
    """Normalised answers; raises ValidationError naming the refused field."""
    subscribed = _rate(data, 'subscribed_mbps')
    second_site = _choice(data, 'second_site') == 'yes'
    entered = second_site and data.get('site_b_mbps') not in (None, '')
    return {
        'circuit_ref': _checked('circuit_ref', parse_circuit_ref(data.get('circuit_ref'))),
        'subscribed_mbps': subscribed,
        **{field: _choice(data, field) for field in CHOICES},
        **{field: _checked(field, clean_text(data.get(field), length, lines))
           for field, (length, lines) in TEXTS.items()},
        'local_test': _local_test(data),
        'public_ip': _public_ip(data),
        'public_ip_verified': False,
        'site_b_mbps': _rate(data, 'site_b_mbps') if entered else subscribed,
        'site_b_mbps_entered': entered,
        'site_b_server': _site_b_server(data) if second_site else None,
        'distinct_paths': _distinct_paths(data),
        'targets': _targets(data, catalog),
    }


def confidence_reducers(context):
    """Answers that lower the confidence one may have in a conclusion."""
    reducers = []
    traffic = context['production_traffic']
    if traffic != 'no':
        reducers.append(f'production_traffic_{traffic}')
    reducers += [f'{field}_unknown' for field in ('service_type', 'symptom')
                 if context[field] == 'unknown']
    return reducers


def initial_flags(context):
    flags = []
    if context['subscribed_mbps'] > plan.ramp_base(context['subscribed_mbps']):
        flags += ['capped', 'preliminary']
    if not context['distinct_paths']:
        flags.append('localization_not_established')
    return sorted(flags)
