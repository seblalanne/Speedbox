# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""REST API of the campaigns."""
import io

from flask import Blueprint, jsonify, render_template, request, send_file

from core.validation import ValidationError, parse_int
from qualification import archive, model, plan, preflight, retarget, sheet, targets
from qualification.runner import QualificationError
from storage import results_store

_UNBOUNDED_MBPS = 10 ** 9


def _body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError('srv.invalid_request')
    return data


def _refused(message_key, status, params):
    return jsonify(success=False, message_key=message_key, **params), status


def _invalid_input(error):
    return _refused(error.message_key, 400, error.params)


def _conflict(error):
    return _refused(error.message_key, error.status, error.params)


def _machine_alerts():
    subscribed = parse_int(request.args.get('subscribed_mbps', ''), 1, _UNBOUNDED_MBPS)
    if subscribed is None:
        return []
    return preflight.machine_alerts(preflight.interface_snapshot(), subscribed)


def _warnings(seconds):
    local_time = results_store.utc_now().astimezone().replace(tzinfo=None)
    return ['daily_reboot'] if plan.crosses_daily_reboot(local_time, seconds) else []


def _servers(runner, campaign):
    """Host of each line, and the servers that may replace those not measured yet."""
    try:
        catalog = targets.load_catalog(runner.env.config_dir())
    except ValidationError:
        return {'hosts': {}, 'choices': {}}
    return {'hosts': retarget.hosts(campaign, catalog),
            'choices': retarget.choices(campaign, catalog)}


def page_blueprint():
    pages = Blueprint('qualification_pages', __name__)

    @pages.get('/qualification')
    def page():
        return render_template('qualification.html')

    return pages


def create_blueprint(runner):
    api = Blueprint('qualification', __name__, url_prefix='/api/qualification')
    api.register_error_handler(ValidationError, _invalid_input)
    api.register_error_handler(QualificationError, _conflict)
    _add_reading_routes(api, runner)
    _add_writing_routes(api, runner)
    _add_download_route(api, runner)
    return api


def _add_download_route(api, runner):
    @api.get('/<campaign_id>/archive')
    def download(campaign_id):
        campaign = runner.load(campaign_id)
        name, content = archive.build(campaign, runner.env.store.directory(campaign_id),
                                      results_store.utc_now())
        return send_file(io.BytesIO(content), mimetype='application/zip',
                         as_attachment=True, download_name=name)


def _add_reading_routes(api, runner):
    @api.get('/targets')
    def list_targets():
        catalog = targets.load_catalog(runner.env.config_dir())
        lines = [{'id': item.id, 'position': item.position, 'target': item.target}
                 for item in plan.LINES]
        return jsonify(success=True, targets=targets.public_list(catalog),
                       defaults=catalog.defaults, lines=lines, positions=plan.POSITIONS,
                       connections=plan.CONNECTIONS, line_seconds=plan.LINE_SECONDS,
                       alerts=_machine_alerts())

    @api.get('')
    def list_campaigns():
        return jsonify(success=True, campaigns=runner.env.store.list(),
                       running=runner.running_id())

    @api.get('/<campaign_id>')
    def read(campaign_id):
        campaign = runner.load(campaign_id)
        return jsonify(success=True, campaign=campaign,
                       running=campaign_id == runner.running_id(),
                       progress=runner.progress_of(campaign_id),
                       gaps=sheet.gap_items(campaign),
                       tcp_pending=model.tcp_pending(campaign),
                       **_servers(runner, campaign))


def _add_writing_routes(api, runner):
    @api.post('')
    def create():
        campaign = runner.create(_body())
        return jsonify(success=True, message_key='srv.qualif_created', campaign=campaign), 201

    @api.post('/<campaign_id>/start')
    def start(campaign_id):
        runner.load(campaign_id)
        data = _body()
        lines = runner.start(campaign_id, data.get('position'), data.get('connection'),
                             data.get('lines'))
        seconds = plan.estimated_seconds(lines)
        return jsonify(success=True, message_key='srv.qualif_started', lines=lines,
                       estimated_seconds=seconds, warnings=_warnings(seconds)), 202

    @api.post('/<campaign_id>/lines/<line_id>/target')
    def change_target(campaign_id, line_id):
        runner.retarget(campaign_id, line_id, _body().get('target'))
        return jsonify(success=True, message_key='srv.qualif_target_changed')

    @api.post('/<campaign_id>/stop')
    def stop(campaign_id):
        runner.load(campaign_id)
        if not runner.stop(campaign_id):
            raise QualificationError('srv.qualif_not_running', 409)
        return jsonify(success=True, message_key='srv.qualif_stopping')

    @api.delete('/<campaign_id>')
    def delete(campaign_id):
        runner.delete(campaign_id)
        return jsonify(success=True)
