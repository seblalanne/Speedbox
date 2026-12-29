"""What is run: iperf3 versions, network impairments and the two modes."""
from dataclasses import dataclass, replace

# Image tag -> (base image, iperf3 version that base ships).
VERSIONS = {
    'v312': ('debian:bookworm-slim', '3.12'),
    'v316': ('ubuntu:24.04', '3.16'),
    'v318': ('debian:trixie-slim', '3.18'),
}

SECONDS = 8
RATE_BPS = 10_000_000
PAYLOAD_BYTES = 1200
STREAMS = 4
LOSS = 'loss 1%'
# (start, stop) of a total cut, in seconds after the client is launched.
CUT_MID = (3.0, 5.5)
CUT_END = (5.5, 10.5)


@dataclass(frozen=True)
class Scenario:
    name: str
    streams: int = 1
    bidir: bool = False
    delay: str = ''
    loss: str = ''
    cut: tuple = ()
    server_json: bool = False
    reordered: bool = False

    @property
    def impaired(self):
        """Whether tc must have dropped something for the run to mean anything."""
        return bool(self.loss or self.cut)

    @property
    def directions(self):
        return ('bidir',) if self.bidir else ('upload', 'download')


_BASES = (
    Scenario('clean'),
    Scenario('loss', loss=LOSS),
    Scenario('cut_mid', cut=CUT_MID),
    Scenario('cut_end', cut=CUT_END),
    Scenario('delay', delay='300ms'),
    Scenario('reorder', delay='20ms 10ms', reordered=True),
)


def _multi(scenario):
    return replace(scenario, name=f'P4_{scenario.name}', streams=STREAMS)


def _two_way(scenario):
    return replace(scenario, name=f'bidir_{scenario.name}', bidir=True)


def _all_scenarios():
    by_name = {s.name: s for s in _BASES}
    two_way = [_two_way(by_name[n]) for n in ('clean', 'loss', 'delay', 'cut_end')]
    multi = [_multi(s) for s in _BASES]
    return (*_BASES, *multi, *two_way, *map(_multi, two_way),
            replace(_multi(by_name['loss']), name='P4_json_loss', server_json=True))


SCENARIOS = {s.name: s for s in _all_scenarios()}

FULL_PAIRS = tuple((client, server) for client in VERSIONS for server in VERSIONS)
# The oldest against the newest both ways, where the reports differ most, and each alone.
QUICK_PAIRS = (('v318', 'v312'), ('v312', 'v318'), ('v316', 'v316'), ('v318', 'v318'))
QUICK_SCENARIOS = ('clean', 'loss', 'cut_mid', 'cut_end', 'delay', 'reorder', 'P4_loss',
                   'bidir_loss')

# Lost opening, played through the qualification step of the application.
OPENING_PAIR = ('v318', 'v312')
# (kind, direction): `recovered` lifts the block after the first attempt, `blocked` never.
QUICK_OPENINGS = (('recovered', 'upload'),)
FULL_OPENINGS = tuple((kind, direction) for kind in ('recovered', 'blocked')
                      for direction in ('upload', 'download'))
