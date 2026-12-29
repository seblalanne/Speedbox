from gevent import monkey

monkey.patch_all()
# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""SpeedBox: the application is put together here, and started by `python app.py`."""
import os
from contextlib import suppress

from flask import Flask

from core import private_files, settings
from netconfig import vlan
from qualification import guards as qualification_guards
from qualification.routes import create_blueprint as qualification_blueprint
from qualification.routes import page_blueprint as qualification_pages
from storage import public_servers
from web import (
    diagnostics,
    ftp,
    history,
    host_guard,
    http,
    iperf3,  # noqa: F401  (Socket.IO events only)
    network,
    pages,
    quicktest,  # noqa: F401  (Socket.IO events only)
    security,
    servers,
    system,
)
from web.runtime import qualification_runner, socketio

# Everything a page sends is small: forms, a server list, a questionnaire.
MAX_REQUEST_BYTES = 256 * 1024
MAX_SOCKET_MESSAGE_BYTES = 64 * 1024

app = Flask(__name__)


def _asset_version():
    """Changes whenever a static file does, so a browser never keeps an outdated one."""
    return int(max((os.path.getmtime(os.path.join(folder, name))
                    for folder, _, names in os.walk(app.static_folder) for name in names),
                   default=0))


ASSET_VERSION = _asset_version()


@app.url_defaults
def add_asset_version(endpoint, values):
    if endpoint == 'static':
        values.setdefault('v', ASSET_VERSION)


os.makedirs(settings.CONFIG_DIR, exist_ok=True)
app.config['SECRET_KEY'] = private_files.secret_key(
    os.path.join(settings.CONFIG_DIR, '.secret_key'))
app.config['MAX_CONTENT_LENGTH'] = MAX_REQUEST_BYTES
# Made now: a key that cannot be written must show at the start, not at the first sending.
ftp.cipher()

socketio.init_app(app, async_mode='gevent', max_http_buffer_size=MAX_SOCKET_MESSAGE_BYTES)
# DNS rebinding: see host_guard. Installed after Socket.IO to be called before it.
app.wsgi_app = host_guard.SocketHostGuard(app.wsgi_app, lambda: settings.CONFIG_DIR)

# First: its checks run before any other, the guard of the campaigns included.
app.register_blueprint(security.blueprint)
app.register_blueprint(qualification_blueprint(qualification_runner))
app.register_blueprint(qualification_pages())
qualification_guards.install(app, qualification_runner)
for part in (http, pages, system, network, diagnostics, servers, history, ftp):
    app.register_blueprint(part.blueprint)


if __name__ == '__main__':
    os.makedirs(settings.RESULTS_DIR, exist_ok=True)
    qualification_runner.recover()
    servers.take_over_servers()
    vlan.restore_vlans()
    socketio.start_background_task(public_servers.keep_fresh, settings.PUBLIC_SERVERS_FILE,
                                   servers.fetch_public_page, socketio.sleep)
    print("=" * 50)
    print("  SpeedBOX - http://0.0.0.0:5000")
    print("=" * 50)
    # Ctrl-C, or `docker stop` (see STOPSIGNAL in the Dockerfile): an ordinary end.
    with suppress(KeyboardInterrupt):
        socketio.run(app, host='0.0.0.0', port=5000, debug=False,
                     handler_class=host_guard.LocalAddressHandler)
