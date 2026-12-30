# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Settings of the wired interface and its VLANs."""
import threading

from flask import Blueprint, jsonify, request

from core.validation import ValidationError, parse_static_config
from netconfig import vlan, vlan_store, wired
from netconfig.ip_command import run_ip
from web import ftp
from web.http import json_body, refusal
from web.quicktest import quicktest_running, stop_running_quicktest
from web.runtime import network_changes, quicktest_live

blueprint = Blueprint('network', __name__)
NETWORK_MODES = ('dhcp', 'static')
# Kept with the request itself: `g` is shared by requests nested in one application context.
CHANGE_KEY = 'speedbox.network_change'
# Two changes of the wired interface at once would undo each other.
network_apply_lock = threading.Lock()


@blueprint.before_request
def protect_the_quicktest():
    """Every POST here changes the network: the running QuickTest would measure nothing good."""
    if request.method != 'POST':
        return None
    # The body is read first: a sender that never ends it must not hold the QuickTest back.
    request.get_data()
    # Known before the QuickTest is looked at: a start cannot slip in between.
    request.environ[CHANGE_KEY] = network_changes.add(None, 'network')
    if not quicktest_running():
        if quicktest_live.running:
            # Stopped but still ending: a start waiting behind it must not run during the change.
            stop_running_quicktest()
        return None
    if json_body().get('confirm_campaign') is not True:
        return jsonify(success=False, message_key='srv.quicktest_running',
                       confirm_required=True, confirm_key='qtl.confirm_network'), 409
    stop_running_quicktest()
    return None


@blueprint.teardown_request
def end_the_network_change(_error):
    """However the request ended, refusal or failure, its change is over."""
    change = request.environ.pop(CHANGE_KEY, None)
    if change is not None:
        network_changes.remove(change)


@blueprint.route('/api/network/config')
def api_network_config():
    """Retourne la configuration actuelle de eth0."""
    config = wired.parse_eth0_config()
    return jsonify(config)


@blueprint.route('/api/network/apply', methods=['POST'])
def api_network_apply():
    if not network_apply_lock.acquire(blocking=False):
        return refusal('srv.apply_running')
    try:
        return apply_network_request()
    finally:
        network_apply_lock.release()


def apply_network_request():
    data = json_body()
    interface = 'eth0'
    try:
        mode = data.get('mode')
        if mode not in NETWORK_MODES:
            raise ValidationError('srv.invalid_option')
        if mode == 'dhcp':
            wired.apply_dhcp(interface, ftp.forget_ftp_password)
            return jsonify({'success': True, 'message_key': 'srv.dhcp_ok', 'iface': interface,
                            'message': 'DHCP enabled on ' + interface})
        config = parse_static_config(data.get('ip', ''), data.get('mask', '24'),
                                     data.get('gateway', ''), data.get('dns', ''))
        wired.apply_static(interface, config, ftp.forget_ftp_password)
        return jsonify({'success': True, 'message_key': 'srv.static_applied', 'iface': interface,
                        'message': f'{interface}: {config.ip}/{config.prefix}'})
    except ValidationError as e:
        return refusal(e.message_key)
    except wired.ApplyFailed as e:
        return jsonify({'success': False, 'message_key': e.message_key, 'detail': str(e)}), 500
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@blueprint.route('/api/network/vlan', methods=['POST'])
def api_network_vlan():
    data = json_body()
    try:
        interface, vlan_id, address = vlan.wired_vlan(data)
        # A list that cannot be read is reported before the network is touched.
        vlan_store.load(vlan.vlan_file())
        vlan.create_vlan(interface, vlan_id, address, on_change=ftp.forget_ftp_password)
        vlan_store.remember(vlan.vlan_file(), interface, vlan_id, address)
        suffix = f' IP {address}' if address else ''
        return jsonify({'success': True, 'message_key': 'srv.vlan_created', 'vlan_id': vlan_id,
                        'iface': interface, 'message': f'VLAN {vlan_id} on {interface}{suffix}'})
    except ValidationError as e:
        return refusal(e.message_key)
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@blueprint.route('/api/network/vlan/delete', methods=['POST'])
def api_network_vlan_delete():
    try:
        interface, vlan_id = vlan.vlan_target(json_body())
        vlan_if = f'{interface}.{vlan_id}'
        vlan_store.load(vlan.vlan_file())
        result = run_ip('link', 'delete', vlan_if, check=False)
        # A saved VLAN that could not be restored must still be removable.
        is_gone = 'Cannot find device' in result.stderr
        was_saved = ((result.returncode == 0 or is_gone)
                     and vlan_store.forget(vlan.vlan_file(), interface, vlan_id))
        if result.returncode != 0 and not (is_gone and was_saved):
            raise Exception(result.stderr.strip() or f'{vlan_if} introuvable')
        ftp.forget_ftp_password()
        return jsonify({'success': True, 'message_key': 'srv.vlan_deleted', 'vlan_id': vlan_id,
                        'message': f'VLAN {vlan_id} deleted'})
    except ValidationError as e:
        return refusal(e.message_key)
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
