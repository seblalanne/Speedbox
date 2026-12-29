"""Docker objects of one campaign: created under a dedicated prefix, removed by exact name."""
import re
import subprocess
import threading
import uuid
from pathlib import Path

PREFIX = 'sbx-netem'
ROOT = Path(__file__).resolve().parents[2]
# Safety net: a container whose campaign was killed removes itself.
CONTAINER_SECONDS = 3600
BUILD_SECONDS = 900


class LabError(Exception):
    """The environment cannot run the campaign: not a failure of the application."""


def docker(*args, timeout=120):
    return subprocess.run(['docker', *args], capture_output=True, text=True, timeout=timeout,
                          check=False)


def _checked(*args, timeout=120):
    done = docker(*args, timeout=timeout)
    if done.returncode != 0:
        raise LabError(f'docker {" ".join(args[:3])}: {done.stderr.strip()[-500:]}')
    return done.stdout


def image(version):
    return f'{PREFIX}:{version}'


def build_images(versions, rebuild=False):
    """Build the missing images; they are a cache and stay after the campaign."""
    for version, (base, _) in versions.items():
        if not rebuild and docker('image', 'inspect', image(version)).returncode == 0:
            continue
        print(f'building {image(version)} from {base}', flush=True)
        _checked('build', '-q', '-t', image(version), '--build-arg', f'BASE={base}',
                 str(Path(__file__).parent), timeout=BUILD_SECONDS)


class Lab:
    """Keeps the name of everything it creates, and removes nothing else."""

    def __init__(self):
        self.token = uuid.uuid4().hex[:8]
        self.network = f'{PREFIX}-{self.token}-net'
        self._containers = set()
        self._has_network = False
        self._is_closed = False
        self._lock = threading.Lock()

    def open(self):
        _checked('network', 'create', '--label', PREFIX, self.network)
        self._has_network = True

    def start(self, role, version):
        name = f'{PREFIX}-{self.token}-{role}'
        with self._lock:
            if self._is_closed:
                raise LabError('the campaign is closing')
            # Recorded before the call: an interrupted `run` may still create it.
            self._containers = self._containers | {name}
        _checked('run', '-d', '--rm', '--name', name, '--label', PREFIX,
                 '--network', self.network, '--cap-add', 'NET_ADMIN',
                 '-v', f'{ROOT}:/repo:ro', image(version), 'sleep', str(CONTAINER_SECONDS))
        return name

    def stop(self, name):
        docker('rm', '-f', name)
        with self._lock:
            self._containers = self._containers - {name}

    def close(self):
        with self._lock:
            self._is_closed = True
            left = sorted(self._containers)
        for name in left:
            self.stop(name)
        if self._has_network:
            docker('network', 'rm', self.network)


def address(name):
    return _checked('inspect', '-f',
                    '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}', name).strip()


def shell(name, command):
    done = docker('exec', name, 'sh', '-c', command)
    if done.returncode != 0:
        raise LabError(f'{name}: {command}: {done.stderr.strip()}')
    return done.stdout


_NETEM = 'tc qdisc {verb} dev eth0 parent 1:{band} handle {band}0: netem {spec} limit 100000'


def shape(name, udp_loss='', delay=''):
    """Delay both protocols; the loss only hits UDP (its own band), so that the drop
    counter of tc counts datagrams of the test."""
    docker('exec', name, 'tc', 'qdisc', 'del', 'dev', 'eth0', 'root')
    base = f'delay {delay or "0ms"}'
    shell(name, ' && '.join((
        'tc qdisc add dev eth0 root handle 1: prio bands 3 priomap ' + ' '.join('0' * 16),
        _NETEM.format(verb='add', band=1, spec=base),
        _NETEM.format(verb='add', band=2, spec=f'{base} {udp_loss}'),
        'tc filter add dev eth0 parent 1: protocol ip u32 match ip protocol 17 0xff flowid 1:2',
    )))


def set_udp_loss(name, percent):
    shell(name, _NETEM.format(verb='change', band=2, spec=f'loss {percent}%'))


def udp_drops(name):
    text = shell(name, 'tc -s qdisc show dev eth0')
    found = re.search(r'qdisc netem 20:.*?\(dropped (\d+)', text, re.DOTALL)
    if not found:
        raise LabError(f'{name}: no netem counter for UDP')
    return int(found[1])
