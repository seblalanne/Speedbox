# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""What the rest of the application may not do while a campaign runs."""
from flask import jsonify, request

# Refused outright: they would disturb the measures.
BLOCKED_PATHS = ('/api/ping', '/api/traceroute')
# Allowed after an explicit confirmation; the campaign is interrupted first.
DISRUPTIVE_PATHS = {
    '/api/reboot': 'reboot',
    '/api/network/apply': 'network',
    '/api/network/vlan': 'network',
    '/api/network/vlan/delete': 'network',
}


def _refused(message_key, **extra):
    return jsonify(success=False, message_key=message_key, **extra), 409


def _confirmed():
    data = request.get_json(silent=True)
    return isinstance(data, dict) and data.get('confirm_campaign') is True


def install(app, runner):
    """To be called after the origin check: a foreign page must not interrupt anything."""
    @app.before_request
    def protect_the_campaign():
        if request.method != 'POST' or runner.running_id() is None:
            return None
        if request.path in BLOCKED_PATHS:
            return _refused('srv.campaign_running')
        reason = DISRUPTIVE_PATHS.get(request.path)
        if reason is None:
            return None
        if not _confirmed():
            return _refused('srv.campaign_running', confirm_required=True)
        if not runner.interrupt(reason):
            return _refused('srv.campaign_stop_timeout')
        return None
