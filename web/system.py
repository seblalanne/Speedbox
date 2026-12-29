# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""State of the box, and its restart."""
import subprocess

from flask import Blueprint, jsonify, request

from measure import link_info
from netconfig import readings

blueprint = Blueprint('system', __name__)


@blueprint.route('/api/reboot', methods=['POST'])
def api_reboot():
    action = request.json.get('action', 'service') if request.json else 'service'
    try:
        if action == 'system':
            subprocess.Popen(['sudo', 'reboot'])
            return jsonify(success=True, message='Redémarrage système en cours...')
        else:
            subprocess.Popen(['sudo', 'systemctl', 'restart', 'speedbox'])
            return jsonify(success=True, message='Redémarrage du service en cours...')
    except Exception as e:
        return jsonify(success=False, message=str(e))


@blueprint.route('/api/status')
def api_status():
    eth_ip = readings.get_current_ip(readings.ETH_IFACE)
    ip_only = eth_ip.split('/')[0] if '/' in eth_ip else eth_ip
    mask = eth_ip.split('/')[1] if '/' in eth_ip else 'N/A'
    wlan0_ip = readings.get_current_ip('wlan0')
    return jsonify({
        'eth0': {
            'interface': readings.ETH_IFACE,
            'status': readings.get_interface_status(readings.ETH_IFACE),
            'ip': ip_only,
            'mask': '/' + mask if mask != 'N/A' else 'N/A',
            'mac': readings.get_mac_address(readings.ETH_IFACE),
            'speed': readings.get_link_speed(readings.ETH_IFACE)
        },
        'wlan0': {
            'status': readings.get_interface_status('wlan0'),
            'ip': wlan0_ip.split('/')[0] if '/' in wlan0_ip else wlan0_ip,
            'mac': readings.get_mac_address('wlan0')
        },
        'gateway': readings.get_default_gateway(),
        'dns': readings.get_dns_servers(),
        'hostname': subprocess.getoutput('hostname'),
        'uptime': subprocess.getoutput('uptime -p')
    })


@blueprint.route('/api/link-alert')
def api_link_alert():
    return jsonify(alert=link_info.detect_alert())
