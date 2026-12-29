# SpeedBox - Network Testing Web Application
# Copyright (C) 2026 slalanne
# SPDX-License-Identifier: AGPL-3.0-only
"""ZIP of one campaign: README, context sheet, structured data and raw outputs.

Only the campaign folder is read: no setting or credential of the box can enter.
"""
import io
import json
import os
import re
import zipfile

from qualification import sheet
from qualification.store import RAW_FOLDER

_SAFE_NAME = re.compile(r'[A-Za-z0-9_-][A-Za-z0-9._-]*')
README = """SpeedBox - dossier de qualification / qualification dossier

context_sheet.txt  Fiche de contexte / context sheet (UTC and Europe/Paris)
campaign.json      Données structurées / structured data (times in UTC)
raw/               Sorties brutes des commandes / raw command outputs, names:
                   <line>-a<attempt>_<circuit>_<site>_<target>_<label>_<UTC time>
                   label: rate of a UDP step, mtr-idle, mtr-load, ping, mtu, tcp-x<n>;
                   a trailing -down marks a download (the server sends)
                   mtr-*.txt: « mtr --raw », une ligne par sonde / one line per probe

Les fichiers « -stderr » contiennent les messages d'erreur des commandes.
Files ending in "-stderr" hold the error output of the commands.
Une valeur inconnue est notée « - » ou null, jamais 0.
An unknown value is written "-" or null, never 0.
"""


def archive_name(campaign, generated_at):
    reference = campaign['context']['circuit_ref'].lstrip('.-') or 'circuit'
    suffix = '_INCOMPLETE' if sheet.gaps(campaign) else ''
    return f'speedbox_{reference}_{generated_at.strftime("%Y%m%dT%H%M%SZ")}{suffix}.zip'


def _raw_files(directory):
    """(path, name) of the regular files of the raw folder with a safe name."""
    folder = os.path.join(directory, RAW_FOLDER)
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if _SAFE_NAME.fullmatch(name) and os.path.isfile(path) and not os.path.islink(path):
            yield path, name


def build(campaign, directory, generated_at):
    """(file name, content) of the archive; `generated_at` is an aware UTC date."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as zipped:
        zipped.writestr('README.txt', README)
        zipped.writestr('context_sheet.txt',
                        sheet.render(campaign, generated_at.isoformat()))
        zipped.writestr('campaign.json', json.dumps(campaign, indent=2))
        for path, name in _raw_files(directory):
            zipped.write(path, f'{RAW_FOLDER}/{name}')
    return archive_name(campaign, generated_at), buffer.getvalue()
