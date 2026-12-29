"""The QuickTest uses a large screen in three columns, without moving anything in the page."""
import json
import re
from html.parser import HTMLParser

import pytest
from pages import ROOT, expanded, run_page

CSS = (ROOT / 'static/css/style.css').read_text()
WIDE = '@media (min-width: 1200px) and (min-height: 600px)'
WIDE_CLASS = 'document.getElementById("qt-dialog").classList.contains("qt-wide")'
STARTED = {'total_steps': 7, 'test_name': 'wide', 'pause_seconds': 10,
           'plan': [{'server_index': 0, 'server_name': 'Lab', 'kind': 'mtr', 'name': 'MTR',
                     'duration': 60, 'streams': 1}]}
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'wbr'}


class Markup(HTMLParser):
    """Attributes, ancestors and order of the elements of a template."""

    def __init__(self, source):
        super().__init__()
        self.stack, self.nodes = [], []
        self.feed(re.sub(r'<script>.*?</script>', '', source, flags=re.DOTALL))

    def handle_starttag(self, tag, attrs):
        node = {'attrs': dict(attrs), 'parents': tuple(self.stack)}
        self.nodes.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        if tag not in VOID:
            self.stack.pop()

    def node(self, key):
        return next(n for n in self.nodes if n['attrs'].get('id') == key)

    def classes_above(self, key):
        return [n['attrs'].get('class') for n in self.node(key)['parents']]

    def order(self, *ids):
        return [n['attrs']['id'] for n in self.nodes if n['attrs'].get('id') in ids]


MARKUP = Markup(expanded('_quicktest.html'))


def wide_rules():
    """Body of the large screen media query."""
    start = CSS.index(WIDE)
    depth = 0
    for position in range(CSS.index('{', start), len(CSS)):
        depth += {'{': 1, '}': -1}.get(CSS[position], 0)
        if depth == 0:
            return CSS[CSS.index('{', start) + 1:position]
    raise AssertionError('unclosed media query')


@pytest.mark.parametrize('key,wrapper', [
    ('qt-step-counter', 'qt-run'), ('qt-btn-stop', 'qt-run'),
    ('qt-step-label', 'qt-status'), ('qt-port-info', 'qt-status'),
    ('qt-progressbar', 'qt-status'), ('qt-time-bar', 'qt-status'),
    ('qt-live', 'qt-panels'), ('qt-mtr-alert', 'qt-panels'),
    ('qt-mtr', 'qt-panels'), ('qt-results-list', 'qt-panels')])
def test_the_progress_is_grouped_for_the_layout(key, wrapper):
    assert wrapper in MARKUP.classes_above(key)


@pytest.mark.parametrize('rule', [
    # Hidden arrows are absolute: each column contains its own, or the view scrolls into nothing.
    '.qt-wide #qt-results-list, .qt-wide #qt-live, .qt-wide #qt-mtr { position: relative; }',
    # The global `table { overflow: hidden }` keeps headers from sticking.
    '.qt-wide .qt-mtr-table table { overflow: visible; }'])
def test_the_columns_contain_their_content_and_keep_their_headers(rule):
    assert rule in wide_rules()


@pytest.mark.parametrize('template,panel', [('_quicktest_live.html', 'qt-live'),
                                            ('_quicktest_mtr_live.html', 'qt-mtr')])
def test_a_panel_that_goes_away_hands_its_focus_back(template, panel):
    assert f"qtKeepFocus('{panel}'" in (ROOT / 'templates' / template).read_text()


def test_the_status_is_split_in_text_and_time():
    def half(key):
        parents = MARKUP.node(key)['parents']
        status = next(i for i, n in enumerate(parents) if n['attrs'].get('class') == 'qt-status')
        return parents[status + 1]

    text = [half(k) for k in ('qt-step-label', 'qt-explain', 'qt-attempt-info', 'qt-port-info')]
    time = [half(k) for k in ('qt-progressbar', 'qt-countdown', 'qt-time-bar')]

    assert all(n is text[0] for n in text) and all(n is time[0] for n in time)
    assert text[0] is not time[0]


def test_nothing_moves_in_the_reading_order():
    ids = ('qt-step-counter', 'qt-btn-stop', 'qt-step-label', 'qt-progressbar',
           'qt-countdown', 'qt-live', 'qt-mtr', 'qt-results-list')

    assert MARKUP.order(*ids) == list(ids)


@pytest.mark.parametrize('key,label', [('qt-live', 'qt-live-label'), ('qt-mtr', 'qt-mtr-title')])
def test_a_scrolling_column_is_reachable_and_named(key, label):
    attrs = MARKUP.node(key)['attrs']

    assert (attrs['tabindex'], attrs['role'], attrs['aria-labelledby']) == ('0', 'region', label)


@pytest.mark.parametrize('driver,wide', [
    ('qtShowView(true)', True),
    ('qtShowView(true); qtShowView(false)', False),
    (f'fire("quicktest_started", {json.dumps(STARTED)})', True),
    ((f'fire("quicktest_started", {json.dumps(STARTED)}); quickTestRunning = false;'
      ' openQuickTest()'), False)])
def test_the_window_widens_only_while_a_test_is_followed(driver, wide):
    assert run_page('speedtest.html', driver, probe=WIDE_CLASS)['probe'] is wide


def test_the_dialog_is_the_element_that_widens():
    assert MARKUP.node('qt-dialog')['attrs']['class'] == 'qt-dialog'


def test_every_wide_rule_only_applies_to_a_followed_test():
    selectors = re.findall(r'([^{}]+)\{', re.sub(r'/\*.*?\*/', '', wide_rules(), flags=re.DOTALL))

    assert selectors
    for group in selectors:
        assert all('.qt-wide' in selector for selector in group.split(','))


@pytest.mark.parametrize('rule', [
    r'\.qt-dialog\.qt-wide \{[^}]*width: 96vw; max-width: 1600px; height: 94vh',
    r'\.qt-wide \.qt-panels \{[^}]*display: flex',
    r'\.qt-wide #qt-results-list \{ flex: 0 0 360px',
    r'\.qt-mtr-table tbody \.path-host \{ display: inline',
    r'thead th \{ position: sticky'])
def test_the_large_screen_has_three_columns(rule):
    assert re.search(rule, wide_rules())


def test_the_focus_is_visible_on_every_screen():
    outside = CSS.replace(wide_rules(), '')

    for selector in ('.qt-run button', '#qt-live', '#qt-mtr', '#qt-results-list'):
        assert f'{selector}:focus-visible' in outside
