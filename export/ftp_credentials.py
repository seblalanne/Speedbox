# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Stored FTP password: never sent to the browser, only reused for the same connection."""
import base64
import binascii

from cryptography.fernet import InvalidToken

SECRET_KEYS = ('password', 'password_enc', 'password_b64')


def default_ftp_port(protocol):
    return 21 if protocol == 'ftp' else 22


def _connection(settings):
    """What the stored password is bound to: protocol, host, port, TLS and user."""
    protocol = settings.get('protocol', 'ftp')
    return (
        protocol,
        str(settings.get('host') or '').strip().rstrip('.').lower(),
        str(settings.get('port', default_ftp_port(protocol))).strip(),
        bool(settings.get('tls', False)),
        str(settings.get('username') or ''),
    )


def stored_password(config, fernet):
    try:
        if config.get('password_enc'):
            return fernet.decrypt(config['password_enc'].encode()).decode()
        if config.get('password_b64'):  # legacy format
            return base64.b64decode(config['password_b64']).decode()
    except (InvalidToken, binascii.Error, UnicodeDecodeError):
        return ''
    return ''


def public_config(config, fernet):
    """The saved configuration without any secret, plus `has_password`."""
    if not config:
        return {}
    visible = {key: value for key, value in config.items() if key not in SECRET_KEYS}
    has_password = bool(stored_password(config, fernet))
    # Saved, but the key that encrypted it is gone.
    is_lost = not has_password and _holds_password(config)
    return {**visible, 'has_password': has_password,
            **({'password_lost': True} if is_lost else {})}


def _holds_password(config):
    return any(config.get(key) for key in SECRET_KEYS)


def forget_password(config):
    """`config` without its password, saying so; unchanged when it holds none."""
    if not _holds_password(config):
        return config
    kept = {key: value for key, value in config.items() if key not in SECRET_KEYS}
    return {**kept, 'password_forgotten': True}


def resolve_password(request_data, config, fernet):
    """The typed password, else the stored one if the request targets the same connection."""
    typed = request_data.get('password')
    if typed:
        return str(typed)
    saved = _connection(config)
    if saved[1] and _connection(request_data) == saved:
        return stored_password(config, fernet)
    return ''
