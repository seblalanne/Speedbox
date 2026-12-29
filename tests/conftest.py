"""Shared fixtures: import app.py and drive its handlers without network or system access."""
from gevent import monkey

monkey.patch_all()

import os

# The modules read it when they are imported: the machine running the tests must not decide.
os.environ['ETH_INTERFACE'] = 'eth0'

import builtins
import importlib
import io
import json
import logging
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

import core.settings
import netconfig.wired
import web.servers
from measure import hop_lookup, iperf_stream, link_info
from netconfig import interfaces_file
from storage import public_servers, server_store

FIXTURES = Path(__file__).parent / 'fixtures'
INSTALL_PREFIX = '/opt/speedbox'


def read_fixture(name):
    return (FIXTURES / name).read_text()


def _redirected(function, sandbox):
    def wrapper(path, *args, **kwargs):
        if isinstance(path, str) and path.startswith(INSTALL_PREFIX):
            path = str(sandbox) + path[len(INSTALL_PREFIX):]
        return function(path, *args, **kwargs)
    return wrapper


def _redirected_dir(mkstemp, sandbox):
    place = _redirected(lambda path: path, sandbox)
    return lambda **kwargs: mkstemp(**{**kwargs, 'dir': place(kwargs.get('dir'))})


def _redirected_target(replace, sandbox):
    place = _redirected(lambda path: path, sandbox)
    return lambda source, target: replace(source, place(target))


def _run_as_a_command(command, timeout, check=False):
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=check)


@pytest.fixture(scope='session')
def app_module(tmp_path_factory):
    """Import app.py with its hardcoded /opt/speedbox paths sent to a temporary directory."""
    sandbox = tmp_path_factory.mktemp('speedbox')
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tempfile, 'mkstemp', _redirected_dir(tempfile.mkstemp, sandbox))
        patch.setattr(os, 'replace', _redirected_target(os.replace, sandbox))
        patch.setattr(os, 'makedirs', _redirected(os.makedirs, sandbox))
        patch.setattr(os, 'chmod', _redirected(os.chmod, sandbox))
        patch.setattr(os.path, 'exists', _redirected(os.path.exists, sandbox))
        patch.setattr(builtins, 'open', _redirected(builtins.open, sandbox))
        module = importlib.import_module('app')
    return module


def _forbidden_process(*args, **kwargs):
    raise AssertionError(f'tests must not start a real process: {args}')


@pytest.fixture
def app(app_module, monkeypatch, tmp_path):
    """app.py isolated for one test: temporary data files, no process, no waiting."""
    results = tmp_path / 'results'
    results.mkdir()
    monkeypatch.setattr(core.settings, 'RESULTS_DIR', str(results))
    monkeypatch.setattr(core.settings, 'CONFIG_DIR', str(tmp_path))
    monkeypatch.setattr(web.servers, 'SERVER_FILES', server_store.Paths(
        user=str(tmp_path / 'servers.json'),
        legacy=str(tmp_path / 'legacy_servers.json'),
        default=str(tmp_path / 'default_servers.json')))
    monkeypatch.setattr(public_servers, 'SHIPPED_FILE', str(tmp_path / 'absent'))
    monkeypatch.setattr(core.settings, 'FTP_CONFIG_FILE', str(tmp_path / 'ftp_config.json'))
    monkeypatch.setattr(core.settings, 'PUBLIC_SERVERS_FILE', str(tmp_path / 'public_servers.json'))
    monkeypatch.setattr(core.settings, 'INTERFACES_FILE', str(tmp_path / 'interfaces'))
    monkeypatch.setattr(core.settings, 'RESOLV_CONF', str(tmp_path / 'resolv.conf'))
    # Nor its ifupdown and NetworkManager.
    monkeypatch.setattr(interfaces_file, 'IFUP', sys.executable)
    monkeypatch.setattr(interfaces_file, 'PROC_DIR', str(tmp_path / 'absent'))
    for name in ('MODEL_FILE', 'ROUTE_FILE', 'SYS_NET'):
        # The machine running the tests must not leak its own hardware into the results.
        monkeypatch.setattr(link_info, name, str(tmp_path / 'absent'))
    monkeypatch.setattr(subprocess, 'Popen', _forbidden_process)
    monkeypatch.setattr(subprocess, 'run', _forbidden_process)
    # `ifup` goes through the same fake as the other commands (see jobs.run_in_group).
    monkeypatch.setattr(netconfig.wired, 'run_in_group', _run_as_a_command)
    monkeypatch.setattr(app_module.socketio, 'sleep', lambda seconds=0: None)
    # Nor its resolver: the hops of a fake trace are not looked up on the network.
    monkeypatch.setattr(hop_lookup, 'name_of',
                        lambda address: None)
    # The iperf3 of the machine running the tests must not choose the path under test.
    monkeypatch.setattr(iperf_stream, 'supported', lambda: False)
    return app_module


def raw_of(report):
    """What `mtr --raw` would have printed for the hops of a `mtr -j` report."""
    hubs = json.loads(report)['report']['hubs']
    lines, seq = [], 0
    for cycle in range(max((hub.get('Snt', 5) for hub in hubs), default=0)):
        for position, hub in enumerate(hubs):
            sent = hub.get('Snt', 5)
            if cycle >= sent:
                continue
            seq += 1
            lines.append(f'x {position} {seq}')
            name, _, address = hub.get('host', '???').partition(' (')
            address = address.rstrip(')') or name
            if name == '???' or cycle >= round(sent * (1 - hub.get('Loss%', 0) / 100)):
                continue
            lines += [f'h {position} {address}', f'd {position} {name}',
                      f'p {position} {round(hub.get("Avg", 0) * 1000)} {seq}']
    return '\n'.join([*lines, ''])


class FakeProcess:
    """Finished process returning canned output."""

    def __init__(self, stdout='', stderr='', returncode=0, text=True):
        self.returncode = returncode
        # Bytes are read line by line: the only reader of mtr that does so asks for --raw.
        if not text and '"hubs"' in stdout:
            stdout = raw_of(stdout)
        self._output = (stdout, stderr) if text else (stdout.encode(), stderr.encode())
        stream = io.StringIO if text else io.BytesIO
        self.stdout, self.stderr = (stream(value) for value in self._output)

    def communicate(self, timeout=None):
        return self._output

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        # As for a real process, waiting lasts as long as the output is not complete.
        if not getattr(self, 'is_over', False) and not getattr(self, 'signals', None):
            self.communicate(timeout)
            self.is_over = True
        return self.returncode

    def terminate(self):
        pass

    def kill(self):
        pass


@pytest.fixture
def fake_popen(monkeypatch, app):
    """Install a responder `cmd -> dict(stdout, stderr, returncode)`; returns the commands run."""
    def install(responder):
        commands = []

        def popen(cmd, **kwargs):
            commands.append(list(cmd))
            return FakeProcess(text=kwargs.get('text', False), **responder(cmd))

        monkeypatch.setattr(subprocess, 'Popen', popen)
        return commands

    return install


@pytest.fixture
def send(app):
    """Send one socket.io event and return the events emitted back."""
    def _send(event, payload):
        client = app.socketio.test_client(app.app)
        client.emit(event, payload)
        return [(m['name'], m['args'][0]) for m in client.get_received()]

    return _send


def saved_results(app):
    return {p.name: json.loads(p.read_text()) for p in Path(core.settings.RESULTS_DIR).glob('*.json')}


def pytest_unconfigure(config):
    # Cosmetic: under gevent, logging's weakref callbacks fire during interpreter shutdown and
    # print "greenlet is being finalized". Dropping the weakrefs keeps the test output readable.
    getattr(logging, '_handlerList', []).clear()
