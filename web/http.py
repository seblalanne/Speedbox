# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""What every route shares: the JSON body it receives, and how it refuses."""
from flask import Blueprint, jsonify, request

from core.validation import ValidationError

blueprint = Blueprint('http', __name__)


def json_body():
    """The JSON object sent with the request; anything else is refused before any effect."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError('srv.invalid_request')
    return data


def refusal(message_key):
    return jsonify(success=False, message_key=message_key), 400


@blueprint.app_errorhandler(ValidationError)
def refuse_invalid_input(error):
    return refusal(error.message_key)


@blueprint.app_errorhandler(413)
def refuse_oversized_request(_error):
    return jsonify(success=False, message_key='srv.request_too_large'), 413
