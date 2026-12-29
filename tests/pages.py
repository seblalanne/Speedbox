"""Run the scripts of a page template in node, against the fake DOM of js/dom_harness.js."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
HARNESS = Path(__file__).parent / 'js' / 'dom_harness.js'
NODE = shutil.which('node')
needs_node = pytest.mark.skipif(NODE is None, reason='node is required to run page scripts')


def expanded(template):
    """Source of a template with its `{% include %}` parts in place."""
    source = (ROOT / 'templates' / template).read_text()
    return re.sub(r"\{% include '([\w.]+)' %\}", lambda m: expanded(m.group(1)), source)


def inline_scripts(template):
    source = expanded(template)
    return re.findall(r'<script>(.*?)</script>', source, re.DOTALL)


# Pages whose scripts may only reach elements that their markup declares
STRICT_PAGES = {'qualification.html'}


def declared_ids(template):
    return re.findall(r'\sid="([\w-]+)"', expanded('base.html') + expanded(template))


def run_page(template, driver='', responses=None, probe='', confirm=True, storage=None):
    scripts = [(ROOT / 'static/js/i18n.js').read_text(),
               (ROOT / 'static/js/i18n_qualification.js').read_text(),
               (ROOT / 'static/js/i18n_quicktest.js').read_text(),
               *inline_scripts('base.html'), *inline_scripts(template)]
    payload = {'scripts': scripts, 'driver': driver, 'probe': probe,
               'responses': responses or {}, 'confirm': confirm, 'storage': storage or {},
               'ids': declared_ids(template) if template in STRICT_PAGES else None}
    result = subprocess.run([NODE, str(HARNESS)], check=False, input=json.dumps(payload),
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)
