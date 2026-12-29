# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""The pages, and the addresses a phone asks to find a captive portal."""
from flask import Blueprint, render_template

from qualification import SPEEDBOX_VERSION

blueprint = Blueprint('pages', __name__)


@blueprint.app_context_processor
def version_shown():
    return {'speedbox_version': SPEEDBOX_VERSION}


@blueprint.route('/')
def index():
    return render_template('index.html')


@blueprint.route('/speedtest')
def speedtest():
    return render_template('speedtest.html')


@blueprint.route('/network')
def network():
    return render_template('network.html')


@blueprint.route('/diagnostic')
def diagnostic():
    return render_template('diagnostic.html')


@blueprint.route('/history')
def history():
    return render_template('history.html')


@blueprint.route("/generate_204")
@blueprint.route("/gen_204")
@blueprint.route("/hotspot-detect.html")
@blueprint.route("/canonical.html")
@blueprint.route("/connecttest.txt")
@blueprint.route("/redirect")
@blueprint.route("/success.txt")
@blueprint.route("/ncsi.txt")
def captive_redirect():
    return render_template("index.html"), 200
