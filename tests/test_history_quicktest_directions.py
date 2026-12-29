"""The QuickTest history keeps upload and download apart, and lists the steps in order."""
import re

from pages import run_page


def step(number, direction, mbps, label):
    key = 'download_mbps' if direction == 'download' else 'upload_mbps'
    return {'quicktest': True, 'quicktest_id': 'q', 'type': 'iperf3', 'test_type': 'iperf3',
            'protocol': 'tcp', 'step': number, 'total_steps': 4, 'server_name': 'Lab',
            'direction': direction, key: mbps, 'label': label,
            'timestamp': f'2026-01-01T00:0{number}:00+00:00'}


# As the API lists them: newest first
ITEMS = [step(4, 'download', 30.0, 'STEP-D'), step(3, 'download', 20.0, 'STEP-C'),
         step(2, 'upload', 90.0, 'STEP-B'), step(1, 'upload', 80.0, 'STEP-A')]


def as_seen(html):
    """Without the markup that only names the arrows for screen readers."""
    html = re.sub(r'<span class="sr-only">[^<]*</span>', '', html)
    return re.sub(r'<span aria-hidden="true">([↑↓])</span>', r'\1', html)


def page():
    written = run_page('history.html', responses={'/api/history': ITEMS})['written']
    return as_seen(''.join(written))


def test_the_extremes_are_given_per_direction():
    html = page()

    assert '↑ 90.0 · ↓ 30.0' in html and '↑ 80.0 · ↓ 20.0' in html


def test_the_details_list_the_steps_in_order():
    labels = re.findall(r'STEP-[A-D]', page())

    assert labels[:4] == ['STEP-A', 'STEP-B', 'STEP-C', 'STEP-D']
    assert labels[4:8] == labels[:4]


def test_a_missing_direction_is_not_a_zero():
    items = [step(1, 'upload', 80.0, 'STEP-A')]

    written = run_page('history.html', responses={'/api/history': items})['written']
    html = as_seen(''.join(written))

    assert '↑ 80.0' in html and '↓ -' not in html and '↓ 0' not in html
