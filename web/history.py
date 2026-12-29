# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Saved results."""
import os

from flask import Blueprint, jsonify

from core import settings
from storage import results_store

blueprint = Blueprint('history', __name__)


@blueprint.route('/api/history')
def api_history():
    return jsonify(results_store.load(settings.RESULTS_DIR))


@blueprint.route('/api/history/<filename>')
def api_history_detail(filename):
    record = results_store.load_one(settings.RESULTS_DIR, filename)
    if record is None:
        return jsonify(success=False), 404
    return jsonify(record)


@blueprint.route('/api/history/clear', methods=['POST'])
def api_clear_history():
    for f in os.listdir(settings.RESULTS_DIR):
        if f.endswith('.json'):
            os.remove(os.path.join(settings.RESULTS_DIR, f))
    return jsonify({'success': True})
