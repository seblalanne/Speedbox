"""Lot 5 reviews: whatever the campaign files hold, the service starts."""
import json

import pytest
from qualification_fakes import Box


@pytest.fixture
def box(tmp_path, monkeypatch, app):
    return Box(tmp_path, monkeypatch)


# Start-up -----------------------------------------------------------------------------------

def stored(box, **changes):
    campaign = box.create()
    box.store.save({**campaign, 'status': 'running', **changes})
    return campaign['id']


def write_state(box, identifier, data):
    path = f'{box.store.directory(identifier)}/campaign.json'
    with open(path, 'w') as handle:
        json.dump(data, handle)


@pytest.mark.parametrize('damage', [
    lambda c: {'status': 'running'}, lambda c: {**c, 'lines': [1]},
    lambda c: {**c, 'lines': None}, lambda c: {**c, 'id': 'x'},
    lambda c: {key: value for key, value in c.items() if key != 'events'},
])
def test_a_damaged_campaign_never_stops_the_start(box, damage, caplog):
    broken = stored(box)
    healthy = stored(box)
    write_state(box, broken, damage(box.store.load(broken)))

    box.runner.recover()

    assert box.store.load(healthy)['status'] == 'interrupted'
    assert 'could not be recovered' in caplog.text
    assert box.store.list()


def test_a_full_disk_never_stops_the_start(box, monkeypatch, caplog):
    stored(box)

    def full(campaign):
        raise OSError(28, 'No space left on device')

    monkeypatch.setattr(box.store, 'save', full)

    box.runner.recover()

    assert 'could not be recovered' in caplog.text
