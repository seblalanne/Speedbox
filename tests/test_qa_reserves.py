"""QA reservations: empty history, French accents, tiny loss, export folder, wide pages."""
import ftplib
import re
import stat
from types import SimpleNamespace

import paramiko
import pytest
from pages import ROOT, needs_node, run_page

CSS = (ROOT / 'static/css/style.css').read_text()
REMOTE = {'host': 'files.lan', 'username': 'u', 'password': 'p', 'remote_path': '/out'}


# --- History without a manual iperf3 result ---

@needs_node
@pytest.mark.parametrize('history', [
    [], [{'test_type': 'iperf3', 'quicktest': True, 'quicktest_id': 'a', 'file': 'a.json'}],
])
def test_an_empty_iperf3_tab_says_so(history):
    probe = ('["iperf3-body", "iperf3-cards"]'
             '.map(id => document.getElementById(id).innerHTML)')

    body, cards = run_page('history.html', responses={'/api/history': history},
                           probe=probe)['probe']

    assert 'Aucun test iPerf3' in body and 'colspan="12"' in body
    assert 'Aucun test iPerf3' in cards


# --- French accents ---

UNACCENTED = re.compile(
    r'\b(reseau|debit|resultats?|systeme|redemarr\w+|arreter|arretez|etapes|termine|'
    r'parametres|duree|enregistres?|requete|echoue|deja|rafraichir|reponse|repertoire|'
    r'telecharger|memoriser|creer|personnalise|hote)\b', re.IGNORECASE)


def test_the_french_texts_are_accented():
    french = (ROOT / 'static/js/i18n.js').read_text().split('\n  en: {')[0]
    texts = [m[2] for m in re.finditer(r"""'[\w.]+': (['"])(.*)\1,?$""", french, re.MULTILINE)]
    words = [UNACCENTED.search(re.sub(r'\{\w+\}|[\w.]*/[\w./-]+', '', text)) for text in texts]

    assert len(texts) > 300
    assert [w[0] for w in words if w] == []


@pytest.mark.parametrize('page', sorted(p.name for p in (ROOT / 'templates').glob('*.html')))
def test_the_text_written_in_the_pages_is_accented(page):
    source = re.sub(r'<script>.*?</script>|<style>.*?</style>|\{#.*?#\}|<!--.*?-->', '',
                    (ROOT / 'templates' / page).read_text(), flags=re.DOTALL)
    shown = re.findall(r'>([^<>{}]+)<', source)

    assert [text for text in shown if UNACCENTED.search(text)] == []


# --- A loss too small for one decimal ---

@needs_node
def test_a_tiny_loss_is_not_shown_as_zero():
    probe = ('[qtLossText(0.012, false), qtLossText(0.012, true), qtLossText(0.3, false),'
             ' qtLossText(0, false), lossValueHtml(0.012), lossValueHtml(0)]')

    tiny, partial, usual, none, hop, clean = run_page('history.html', probe=probe)['probe']

    assert (tiny, partial, usual, none) == ('<0.1%', '> 0%', '0.3%', '0%')
    assert '&lt;0.1%' in hop and '0.0%' in clean


@needs_node
def test_the_quicktest_history_writes_the_tiny_loss_safely():
    step = {'test_type': 'iperf3', 'quicktest': True, 'quicktest_id': 'a', 'file': 'a.json',
            'protocol': 'udp', 'lost_percent': 0.012}

    written = ''.join(run_page('history.html', responses={'/api/history': [step]})['written'])

    assert '&lt;0.1%' in written and '>0.0%' not in written


# --- Test of the export folder ---

@pytest.fixture
def browser(app):
    return app.app.test_client()


@pytest.fixture
def server(monkeypatch):
    """A fake SFTP and FTP server with one folder, /out, and a file."""
    state = SimpleNamespace(listing_refused=False, entry_refused=False, closed=[])

    class Sftp:
        def stat(self, path):
            if path == '/out/.':
                if state.entry_refused:
                    raise PermissionError(path)
                path = '/out'
            if path not in ('/out', '/out/file'):
                raise FileNotFoundError(path)
            return SimpleNamespace(st_mode=stat.S_IFDIR if path == '/out' else stat.S_IFREG)

        def listdir(self, path):
            if state.listing_refused:
                raise PermissionError(path)
            return ['a.json']

        def close(self):
            state.closed.append('sftp')

    class Ssh:
        def set_missing_host_key_policy(self, policy):
            pass

        def connect(self, host, **kwargs):
            pass

        def open_sftp(self):
            return Sftp()

        def close(self):
            state.closed.append('ssh')

    class Ftp:
        def connect(self, host, port, timeout=None):
            pass

        def login(self, user, password):
            pass

        def pwd(self):
            return '/home'

        def cwd(self, path):
            if path not in ('/out', '/home'):
                raise ftplib.error_perm('550 no such directory')

        def nlst(self, path):
            if state.listing_refused:
                raise ftplib.error_perm('550 listing refused')
            return ['a.json']

        def quit(self):
            state.closed.append('ftp')

        def close(self):
            state.closed.append('ftp')

    monkeypatch.setattr(paramiko, 'SSHClient', Ssh)
    monkeypatch.setattr(ftplib, 'FTP', Ftp)
    return state


def try_export(browser, protocol, path):
    return browser.post('/api/ftp/test',
                    json={**REMOTE, 'protocol': protocol, 'remote_path': path}).get_json()


@pytest.mark.parametrize('protocol, path', [
    ('sftp', '/missing'), ('sftp', '/out/file'), ('scp', '/missing'), ('ftp', '/missing'),
])
def test_a_missing_remote_folder_is_reported(browser, server, protocol, path):
    answer = try_export(browser, protocol, path)

    assert answer == {'success': False, 'message_key': 'srv.remote_dir_missing', 'path': path}
    assert server.closed


@pytest.mark.parametrize('protocol', ['sftp', 'ftp'])
def test_an_existing_remote_folder_is_listed(browser, server, protocol):
    answer = try_export(browser, protocol, '/out')

    assert answer['success'] and answer['listing'] == ['a.json']
    assert answer['message_key'] == f'srv.{protocol}_ok'


@pytest.mark.parametrize('protocol', ['sftp', 'ftp'])
def test_a_refused_listing_is_told_apart(browser, server, protocol):
    server.listing_refused = True

    answer = try_export(browser, protocol, '/out')

    assert answer['success'] and answer['listing'] == []
    assert answer['message_key'] == 'srv.ok_no_listing'
    assert answer['protocol'] == protocol.upper()


@pytest.mark.parametrize('protocol', ['sftp', 'scp'])
def test_a_folder_that_cannot_be_entered_is_reported(browser, server, protocol):
    server.entry_refused = server.listing_refused = True

    answer = try_export(browser, protocol, '/out')

    assert answer == {'success': False, 'message_key': 'srv.remote_dir_missing', 'path': '/out'}


def test_the_new_answers_are_translated():
    text = (ROOT / 'static/js/i18n.js').read_text()

    for key in ('srv.remote_dir_missing', 'srv.ok_no_listing'):
        assert text.count(f"'{key}':") == 2


# --- The unchecked host key is told ---

@pytest.mark.parametrize('document, words', [
    ('README.md', ("clé d'hôte", 'host key')),
    ('docs/fr/INSTALLATION.md', ("La cle d'hote du serveur SFTP n'est pas verifiee",)),
    ('docs/en/INSTALLATION.md', ('The host key of the SFTP server is not checked',)),
])
def test_the_unchecked_host_key_is_documented(document, words):
    text = (ROOT / document).read_text()

    assert all(word in text for word in words)


# --- Wide screens ---

@pytest.mark.parametrize('url, wide', [
    ('/history', True), ('/diagnostic', True), ('/', False), ('/network', False),
    ('/speedtest', False),
])
def test_only_history_and_diagnostic_are_widened(app, url, wide):
    page = app.app.test_client().get(url).get_data(as_text=True)

    assert ('<main class="container container-wide">' in page) == wide


def test_the_width_only_changes_from_1200_pixels():
    wide_query = CSS.split('@media (min-width: 1200px) {')[1].split('\n}')[0]

    assert '.container-wide' in wide_query and 'max-width: 1600px' in wide_query
    assert CSS.count('.container-wide') == wide_query.count('.container-wide')
