# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""Where the box keeps its files. Read as `settings.NAME` at each use: tests move them."""
import os

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS_DIR = '/opt/speedbox/results'
CONFIG_DIR = '/opt/speedbox/config'
FTP_CONFIG_FILE = os.path.join(CONFIG_DIR, 'ftp_config.json')
PUBLIC_SERVERS_FILE = os.path.join(CONFIG_DIR, 'public_servers.json')
INTERFACES_FILE = '/etc/network/interfaces'
RESOLV_CONF = '/etc/resolv.conf'
