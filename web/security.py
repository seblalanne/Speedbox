# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Who may ask: public names, other sites and framing are refused."""
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, redirect, request

from core import settings
from web import host_guard

blueprint = Blueprint('security', __name__)
SAFE_METHODS = frozenset({'GET', 'HEAD', 'OPTIONS'})


def is_cross_origin_write(method, headers, host):
    origin = headers.get('Origin')
    if method in SAFE_METHODS or origin is None:
        return False
    own_hosts = {host.lower()}
    forwarded = headers.get('X-Forwarded-Host')
    if forwarded:
        own_hosts.add(forwarded.split(',')[0].strip().lower())
    try:
        netloc = urlsplit(origin).netloc
    except ValueError:  # malformed origin, e.g. an unclosed IPv6 bracket
        return True
    return netloc.lower() not in own_hosts


# What a public name may still read: pages and files that hold nothing about the box or the
# network. Any other route, present or added later, is refused.
OPEN_ENDPOINTS = frozenset({
    'static', 'pages.index', 'pages.speedtest', 'pages.network', 'pages.diagnostic',
    'pages.history', 'pages.captive_redirect', 'qualification_pages.page',
})


def host_is_refused():
    return host_guard.is_refused(request.host, settings.CONFIG_DIR)


@blueprint.before_app_request
def guard_public_names():
    """A public name may neither write nor read data; on the access point it leads to the box."""
    if not host_is_refused():
        return None
    if request.method in SAFE_METHODS:
        if request.environ.get(host_guard.LOCAL_ADDRESS) == host_guard.HOTSPOT_ADDRESS:
            # Captive portal: every name resolves to the box there.
            return redirect(host_guard.HOTSPOT_URL)
        # An unknown address has no endpoint: it keeps its 404.
        if request.endpoint is None or request.endpoint in OPEN_ENDPOINTS:
            return None
    return refused_name()


def refused_name():
    return jsonify(success=False, message_key='srv.bad_host',
                   host=host_guard.displayed_name(request.host),
                   message=host_guard.refusal_message(request.host)), 403


@blueprint.app_context_processor
def refused_host():
    if not host_is_refused():
        return {'refused_host': None}
    return {'refused_host': host_guard.displayed_name(request.host),
            'box_url': host_guard.box_url(request.environ)}


@blueprint.after_app_request
def forbid_framing(response):
    """Clickjacking: no page of another site may show SpeedBox inside itself."""
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Content-Security-Policy'] = "frame-ancestors 'none'"
    return response


@blueprint.before_app_request
def refuse_cross_origin_writes():
    if is_cross_origin_write(request.method, request.headers, request.host):
        return jsonify(success=False, message_key='srv.bad_origin'), 403
    return None
