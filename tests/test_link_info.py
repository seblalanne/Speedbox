"""Lot 4: when the 1 Gbit/s alert applies. Reads only files, pointed at a temporary tree."""
import pytest

from measure import link_info

HEADER = 'Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\tMTU\tWindow\tIRTT\n'


def route(interface, destination='00000000', flags='0003', metric=0, mask='00000000'):
    return f'{interface}\t{destination}\t0100A8C0\t{flags}\t0\t0\t{metric}\t{mask}\t0\t0\t0\n'


@pytest.fixture
def box(monkeypatch, tmp_path):
    """Describe a machine: model, routes and the speed file of its interfaces."""
    monkeypatch.setattr(link_info, 'MODEL_FILE', str(tmp_path / 'model'))
    monkeypatch.setattr(link_info, 'ROUTE_FILE', str(tmp_path / 'route'))
    monkeypatch.setattr(link_info, 'SYS_NET', str(tmp_path / 'net'))

    def describe(model=None, routes=(), speeds=None):
        if model is not None:
            (tmp_path / 'model').write_bytes(model.encode() + b'\x00')
        (tmp_path / 'route').write_text(HEADER + ''.join(routes))
        for name, speed in (speeds or {}).items():
            (tmp_path / 'net' / name).mkdir(parents=True)
            (tmp_path / 'net' / name / 'speed').write_text(f'{speed}\n')

    return describe


@pytest.mark.parametrize('speed', [1000, 100, 10])
def test_alerts_on_a_port_of_one_gigabit_or_less(box, speed):
    box(routes=[route('enp3s0')], speeds={'enp3s0': speed})

    assert link_info.detect_alert() == {
        'raspberry_pi': False, 'interface': 'enp3s0', 'speed_mbps': speed}


@pytest.mark.parametrize('speed', [2500, 10000])
def test_no_alert_on_a_faster_port(box, speed):
    box(model='Some PC', routes=[route('enp3s0')], speeds={'enp3s0': speed})

    assert link_info.detect_alert() is None


@pytest.mark.parametrize('speed', [-1, 0, 4294967295, 'garbage'])
def test_an_unknown_speed_asserts_nothing(box, speed):
    box(routes=[route('tun0')], speeds={'tun0': speed})

    assert link_info.detect_alert() is None


def test_a_raspberry_pi_is_alerted_whatever_its_speed(box):
    box(model='Raspberry Pi 5 Model B Rev 1.0', routes=[route('eth0')], speeds={'eth0': -1})

    assert link_info.detect_alert() == {
        'raspberry_pi': True, 'interface': 'eth0', 'speed_mbps': None}


def test_uses_the_default_route_with_the_lowest_metric_not_eth0(box):
    box(routes=[route('eth0', destination='0000A8C0', mask='00FFFFFF'),
                route('wlan0', metric=600), route('down0', flags='0000'),
                route('usb0', metric=100)],
        speeds={'eth0': 10000, 'usb0': 100})

    assert link_info.detect_alert()['interface'] == 'usb0'


def test_nothing_readable_means_no_alert(box):
    assert link_info.detect_alert() is None


def test_the_api_returns_the_alert(app, monkeypatch):
    alert = {'raspberry_pi': True, 'interface': 'eth0', 'speed_mbps': 1000}
    monkeypatch.setattr(link_info, 'detect_alert', lambda: alert)

    response = app.app.test_client().get('/api/link-alert')

    assert response.get_json() == {'alert': alert}
