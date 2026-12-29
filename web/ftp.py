# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Sending the results to an FTP or SFTP server."""
import io
import json
import os
import socket
from datetime import datetime
from functools import lru_cache

from cryptography.fernet import Fernet
from flask import Blueprint, jsonify, request

from core import private_files, settings
from core.validation import ValidationError, parse_port
from export.ftp_credentials import (
    default_ftp_port,
    forget_password,
    public_config,
    resolve_password,
)
from export.transfer import (
    RemoteFolderMissing,
    ftp_session,
    list_ftp_folder,
    list_sftp_folder,
    sftp_session,
)
from web.http import json_body

blueprint = Blueprint('ftp', __name__)


@lru_cache(maxsize=1)
def cipher():
    """The key that encrypts the FTP password at rest, made once and kept."""
    return Fernet(private_files.fernet_key(os.path.join(settings.CONFIG_DIR, '.fernet_key')))


def load_ftp_config():
    try:
        with open(settings.FTP_CONFIG_FILE, 'r') as f:
            config = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    return config if isinstance(config, dict) else {}


def save_ftp_config(data):
    keep = data.get('save_password', True)
    host = data.get('host', '')
    previous = load_ftp_config()
    password = resolve_password(data, previous, cipher()) if keep else ''
    save_data = {
        'protocol': data.get('protocol', 'ftp'),
        'host': host,
        'port': data.get('port', default_ftp_port(data.get('protocol', 'ftp'))),
        'username': data.get('username', ''),
        'password_enc': cipher().encrypt(password.encode()).decode() if password else '',
        'remote_path': data.get('remote_path', '/'),
        'tls': data.get('tls', False),
        'save_password': keep
    }
    if keep and not password and previous.get('password_forgotten'):
        save_data['password_forgotten'] = True
    write_ftp_config(save_data)


def write_ftp_config(config):
    os.makedirs(settings.CONFIG_DIR, exist_ok=True)
    private_files.write_private(settings.FTP_CONFIG_FILE, json.dumps(config, indent=2).encode())


def forget_ftp_password():
    """Network or DNS about to change: the saved host name could lead somewhere else."""
    config = load_ftp_config()
    forgotten = forget_password(config)
    if forgotten != config:
        write_ftp_config(forgotten)


@blueprint.route('/api/ftp/config', methods=['GET', 'POST'])
def ftp_config():
    if request.method == 'POST':
        save_ftp_config(json_body())
        return jsonify({'success': True})
    return jsonify(public_config(load_ftp_config(), cipher()))


def ftp_connection(data):
    """Connection values of a test or send request; raises ValidationError on a bad port."""
    proto = data.get('protocol', 'ftp')
    host = data.get('host', '')
    port = parse_port(data.get('port', default_ftp_port(proto)))
    if port is None:
        raise ValidationError('srv.invalid_option')
    password = resolve_password(data, load_ftp_config(), cipher())
    return proto, host, port, data.get('username', ''), password


def export_test_answer(protocol, listing):
    if listing is None:
        return jsonify(success=True, message_key='srv.ok_no_listing', protocol=protocol,
                       listing=[])
    return jsonify(success=True, message_key=f'srv.{protocol.lower()}_ok',
                   message=f'{protocol} OK', listing=listing[:50])


@blueprint.route('/api/ftp/test', methods=['POST'])
def ftp_test():
    data = json_body()
    try:
        proto, host, port, user, passwd = ftp_connection(data)
    except ValidationError as e:
        return jsonify({'success': False, 'message_key': e.message_key})
    remote = data.get('remote_path') or data.get('remote') or '/'

    if not host or not user:
        return jsonify({'success': False, 'message_key': 'srv.ftp_server_user_required'})

    try:
        if proto in ('sftp', 'scp'):
            with sftp_session(host, port, user, passwd) as sftp:
                listing = list_sftp_folder(sftp, remote)
            return export_test_answer('SFTP', listing)
        with ftp_session(host, port, user, passwd, data.get('tls', False)) as ftp:
            listing = list_ftp_folder(ftp, remote)
        return export_test_answer('FTP', listing)
    except RemoteFolderMissing:
        return jsonify(success=False, message_key='srv.remote_dir_missing', path=remote)
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@blueprint.route('/api/ftp/send', methods=['POST'])
def ftp_send():
    data = json_body()
    try:
        proto, host, port, user, passwd = ftp_connection(data)
    except ValidationError as e:
        return jsonify({'success': False, 'message_key': e.message_key})
    remote = data.get('remote_path') or data.get('remote', '/')
    tls = data.get('tls', False)
    source = data.get('file_source', 'all_results')
    filename = data.get('filename', '').strip()

    if not host or not user:
        return jsonify({'success': False, 'message_key': 'srv.ftp_server_user_required'})

    # Preparer le contenu
    try:
        result_files = sorted(
            [f for f in os.listdir(settings.RESULTS_DIR) if f.endswith('.json')],
            key=lambda x: os.path.getmtime(os.path.join(settings.RESULTS_DIR, x)),
            reverse=True
        )
    except Exception:
        result_files = []

    if not result_files:
        return jsonify({'success': False, 'message_key': 'srv.no_results'})

    if source == 'last_result':
        filepath = os.path.join(settings.RESULTS_DIR, result_files[0])
        with open(filepath, 'r') as f:
            content_data = json.load(f)
    else:
        content_data = []
        for rf in result_files:
            try:
                with open(os.path.join(settings.RESULTS_DIR, rf), 'r') as f:
                    content_data.append(json.load(f))
            except Exception:
                pass

    if not filename:
        hostname = socket.gethostname()
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'speedbox_{hostname}_{ts}.json'
    if not filename.endswith('.json'):
        filename += '.json'

    json_bytes = json.dumps(content_data, indent=2, ensure_ascii=False).encode('utf-8')
    file_obj = io.BytesIO(json_bytes)

    remote_file = remote.rstrip('/') + '/' + filename

    try:
        if proto in ('sftp', 'scp'):
            with sftp_session(host, port, user, passwd) as sftp:
                sftp.putfo(file_obj, remote_file)
        else:
            with ftp_session(host, port, user, passwd, tls) as ftp:
                ftp.storbinary(f'STOR {remote_file}', file_obj)

        nb = len(content_data) if isinstance(content_data, list) else 1
        size_kb = len(json_bytes) / 1024
        return jsonify({'success': True, 'message_key': 'srv.send_ok', 'filename': filename,
                        'size': round(size_kb, 1), 'count': nb,
                        'message': f'{filename} ({size_kb:.1f} KB, {nb} result(s))'})
    except Exception as e:
        return jsonify({'success': False, 'message_key': 'srv.send_error', 'detail': str(e),
                        'message': f'Send error: {e!s}'})
