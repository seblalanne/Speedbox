# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Saved servers and the public list."""
import logging
import os
import socket
from datetime import datetime

import requests as http_requests
from flask import Blueprint, jsonify

from core import settings
from core.validation import DEFAULT_IPERF_PORT, parse_host, parse_port_range
from storage import public_servers, server_store
from web.http import json_body

_log = logging.getLogger(__name__)
blueprint = Blueprint('servers', __name__)
SERVER_FILES = server_store.Paths(
    user=os.path.join(settings.CONFIG_DIR, 'servers.json'),
    legacy=os.path.join(settings.APP_DIR, 'servers.json'),
    default=os.path.join(settings.APP_DIR, 'defaults', 'servers.json'))


def load_servers():
    return server_store.load(SERVER_FILES)


def save_servers(servers):
    server_store.save(SERVER_FILES, servers)


def take_over_servers():
    """Right after an update, bring the list of an earlier version into config/."""
    try:
        load_servers()
    except server_store.ServerListError as error:
        _log.error('saved servers: %s', error)


def server_refusal(message_key, error, status=400):
    return jsonify({'error': error, 'message_key': message_key}), status


@blueprint.app_errorhandler(server_store.ServerListError)
def server_list_unreadable(error):
    _log.error('saved servers: %s', error)
    return server_refusal('srv.server_list_unreadable', 'Server list unreadable', 500)


@blueprint.route('/api/servers', methods=['GET'])
def get_servers():
    return jsonify(load_servers())


@blueprint.route('/api/servers', methods=['POST'])
def add_server():
    data = json_body()
    name = str(data.get('name', '')).strip()
    if not name or not data.get('host'):
        return server_refusal('srv.server_required', 'Name and host required')
    host = parse_host(data['host'])
    ports = parse_port_range(data.get('port', DEFAULT_IPERF_PORT))
    if host is None or ports is None:
        return server_refusal('srv.invalid_target', 'Invalid host or port')
    servers = load_servers()
    stored = {'port': ports.first}
    if ports.last != ports.first:
        stored = {**stored, 'port_end': ports.last}
    if any(s.get('host') == host and s.get('port') == ports.first
           and s.get('port_end') == stored.get('port_end') for s in servers):
        return server_refusal('srv.already_registered', 'Server already registered', 409)
    save_servers([*servers, {'name': name, 'host': host, **stored}])
    return jsonify({'success': True})


@blueprint.route('/api/servers/<int:index>', methods=['DELETE'])
def delete_server(index):
    servers = load_servers()
    if 0 <= index < len(servers):
        servers.pop(index)
        save_servers(servers)
        return jsonify({'success': True})
    return jsonify({'error': 'Invalid index', 'message_key': 'srv.invalid_index'}), 404


@blueprint.route('/api/servers/<int:index>/favorite', methods=['POST'])
def toggle_favorite(index):
    servers = load_servers()
    if 0 <= index < len(servers):
        servers[index]['favorite'] = not servers[index].get('favorite', False)
        save_servers(servers)
        return jsonify(success=True, favorite=servers[index]['favorite'])
    return jsonify(success=False), 404


@blueprint.route('/api/public-servers/update', methods=['POST'])
def update_public_servers():
    """Fetch and parse iperf3 public server list from iperf.fr."""
    # Step 1: Check internet connectivity
    try:
        socket.create_connection(('8.8.8.8', 53), timeout=3)
    except OSError:
        return jsonify(success=False, message_key='srv.no_internet')
    # Step 2: Check DNS resolution
    try:
        socket.getaddrinfo('iperf.fr', 443, socket.AF_INET, socket.SOCK_STREAM)
    except socket.gaierror:
        return jsonify(success=False, message_key='srv.dns_failed')
    # Step 3: Fetch, parse and store
    try:
        count = public_servers.refresh(settings.PUBLIC_SERVERS_FILE, fetch_public_page,
                                       datetime.now())
    except Exception as e:
        return jsonify(success=False, message_key='srv.http_error', detail=str(e))
    if not count:
        return jsonify(success=False, message_key='srv.no_servers_found')
    return jsonify(success=True, message_key='srv.servers_imported', count=count,
                   message=str(count) + ' serveurs importes')


def fetch_public_page():
    response = http_requests.get(public_servers.SOURCE_URL, timeout=15)
    response.raise_for_status()
    return response.text


@blueprint.route('/api/public-servers')
def get_public_servers():
    """Return cached public server list."""
    return jsonify(public_servers.load(settings.PUBLIC_SERVERS_FILE))
