"""Lot 6: names, labels, keyboard access, live regions, dialogs and contrast (WCAG 2.1 AA)."""
import re
from html.parser import HTMLParser

import pytest
from pages import ROOT, expanded, needs_node, run_page

PAGES = ['index.html', 'speedtest.html', 'network.html', 'diagnostic.html', 'history.html',
         'qualification.html']
VOID = {'input', 'img', 'br', 'hr', 'meta', 'link', 'path'}
# Mouse shortcuts around a real button that does the same
MOUSE_SHORTCUTS = {'hist-card-header'}


class Markup(HTMLParser):
    """Elements of a template (scripts left out) with their attributes, ancestors and text."""

    def __init__(self, source):
        super().__init__()
        self.elements, self._open = [], []
        self.feed(re.sub(r'<(script|style)>.*?</\1>|\{[%{].*?[%}]\}', '', source,
                         flags=re.DOTALL))

    def handle_starttag(self, tag, attrs):
        node = {'tag': tag, 'attrs': dict(attrs), 'text': '',
                'parents': [n['tag'] for n in self._open]}
        self.elements.append(node)
        if tag not in VOID:
            self._open.append(node)

    def handle_endtag(self, tag):
        while self._open and self._open.pop()['tag'] != tag:
            pass

    def handle_data(self, data):
        for node in self._open:
            node['text'] += data.strip()


def elements(page):
    return Markup(expanded(page)).elements


@pytest.mark.parametrize('page', PAGES)
def test_every_field_has_a_name(page):
    nodes = elements(page)
    labelled = {n['attrs'].get('for') for n in nodes if n['tag'] == 'label'}
    unnamed = [n['attrs'] for n in nodes
               if n['tag'] in ('input', 'select', 'textarea') and n['attrs'].get('type') != 'hidden'
               and n['attrs'].get('id') not in labelled and 'label' not in n['parents']
               and 'aria-label' not in n['attrs']]

    assert unnamed == []


@pytest.mark.parametrize('page', PAGES)
def test_every_label_points_at_a_field(page):
    for node in elements(page):
        if node['tag'] == 'label':
            inner = 'for' in node['attrs']
            wraps = any(n['parents'] and 'label' in n['parents'] and n['tag'] == 'input'
                        for n in elements(page))
            assert inner or wraps, node


@pytest.mark.parametrize('page', PAGES)
def test_clickable_elements_work_from_the_keyboard(page):
    wrong = [n['attrs'] for n in elements(page)
             if 'onclick' in n['attrs'] and n['tag'] not in ('button', 'a', 'summary')
             and not MOUSE_SHORTCUTS & set(n['attrs'].get('class', '').split())]

    assert wrong == []


@pytest.mark.parametrize('page', PAGES)
def test_icon_buttons_are_named(page):
    for node in elements(page):
        if node['tag'] == 'button' and not re.search(r'[A-Za-z0-9]', node['text']):
            assert 'aria-label' in node['attrs'] or 'data-i18n-label' in node['attrs'], node


@pytest.mark.parametrize('page', PAGES)
def test_accordions_state_whether_they_are_open(page):
    for node in elements(page):
        if 'section-header' in node['attrs'].get('class', '').split():
            assert node['tag'] == 'button'
            assert node['attrs']['aria-expanded'] in ('true', 'false')
            assert node['attrs']['aria-controls']


@pytest.mark.parametrize('page, element_id', [
    ('index.html', 'toast-container'), ('network.html', 'ip-result'),
    ('network.html', 'vlan-result'), ('network.html', 'ftpStatus'),
    ('network.html', 'sendStatus'), ('diagnostic.html', 'sr-status'),
    ('speedtest.html', 'spinner-msg'), ('speedtest.html', 'qt-step-label'),
    ('speedtest.html', 'test-failure'), ('index.html', 'reboot-msg'),
    ('qualification.html', 'q-error'), ('qualification.html', 'q-offline'),
    ('qualification.html', 'q-progress-status'), ('qualification.html', 'q-blockers'),
])
def test_statuses_are_announced(page, element_id):
    nodes = elements(page) + elements('base.html')
    node = next(n for n in nodes if n['attrs'].get('id') == element_id)

    assert node['attrs'].get('role') in ('status', 'alert')


@pytest.mark.parametrize('page, element_id', [
    ('speedtest.html', 'quicktest-overlay'), ('speedtest.html', 'qt-complete-overlay'),
    ('index.html', 'reboot-overlay'),
])
def test_modals_are_dialogs(page, element_id):
    node = next(n for n in elements(page) if n['attrs'].get('id') == element_id)

    assert node['attrs']['role'] in ('dialog', 'alertdialog')
    assert node['attrs']['aria-modal'] == 'true' and node['attrs']['aria-labelledby']


@needs_node
def test_a_dialog_takes_the_focus_and_gives_it_back():
    driver = ('var opener = document.getElementById("btn-quicktest"); opener.focus();'
              'openQuickTest(); var inside = document.activeElement.id; closeQuickTest()')

    result = run_page('speedtest.html', driver,
                      probe='[inside, document.activeElement.id]')['probe']

    assert result == ['qt-name', 'btn-quicktest']


@needs_node
@pytest.mark.parametrize('setup, closed', [('', True), ('quickTestRunning = true;', False)])
def test_escape_closes_the_setup_but_never_a_running_test(setup, closed):
    driver = f'openQuickTest(); {setup} press("Escape")'
    probe = 'document.getElementById("quicktest-overlay").style.display'

    assert (run_page('speedtest.html', driver, probe=probe)['probe'] == 'none') is closed


@needs_node
def test_an_accordion_updates_its_state():
    driver = ('var header = document.getElementById("h"); toggleSection(header);'
              'var opened = header.getAttribute("aria-expanded"); toggleSection(header)')

    result = run_page('diagnostic.html', driver,
                      probe='[opened, header.getAttribute("aria-expanded")]')['probe']

    assert result == ['true', 'false']


@needs_node
def test_generated_controls_are_buttons_with_a_name():
    server = {'name': 'Lab', 'host': 'h.test', 'port': 5201, 'favorite': True}
    probe = ('document.getElementById("server-list").children[0].children'
             '.map(c => [c.tag, c.getAttribute("aria-label") || c.innerHTML])')

    controls = run_page('speedtest.html', responses={'/api/servers': [server]},
                        probe=probe)['probe']

    assert [tag for tag, _ in controls] == ['button'] * 3
    assert all('Lab' in name for _, name in controls)


@needs_node
def test_history_disclosures_are_buttons():
    hub = {'hop': 1, 'loss': 0, 'avg': 1, 'best': 1, 'wrst': 1, 'stdev': 1}
    items = [{'test_type': 'mtr', 'hubs': [hub]},
             {'quicktest': True, 'quicktest_id': 'q', 'test_type': 'iperf3', 'protocol': 'tcp'}]

    page = ''.join(run_page('history.html', responses={'/api/history': items})['written'])

    assert page.count('aria-expanded="false"') == 4
    assert not re.search(r'<td[^>]*onclick="(toggle|event)', page.replace(
        '<td class="mtr-toggle-cell" onclick="toggle', ''))


def luminance(colour):
    value = colour.lstrip('#')
    value = ''.join(c * 2 for c in value) if len(value) == 3 else value
    channels = [int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(first, second):
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def sources():
    paths = [*(ROOT / 'templates').glob('*.html'), ROOT / 'static/css/style.css']
    return ''.join(path.read_text() for path in paths)


def test_no_text_colour_is_too_dark_for_the_dark_theme():
    """Every text colour is readable on the card background, except black on bright buttons."""
    colours = set(re.findall(r'(?<![-\w])color:\s*(#[0-9a-fA-F]{3,6})\b', sources()))

    weak = sorted(c for c in colours - {'#000'} if ratio(c, '#131a2b') < 4.5)

    assert weak == []


def test_white_text_is_readable_on_its_buttons():
    weak = []
    for rule in re.findall(r'(?:style="|\{)([^"{}]*)', sources()):
        background = re.search(r'background:\s*(#[0-9a-fA-F]{3,6})\b', rule)
        if background and re.search(r'(?<![-\w])color:\s*#fff(?:fff)?\b', rule):
            if ratio('#fff', background.group(1)) < 4.5:
                weak.append(background.group(1))

    assert weak == []
