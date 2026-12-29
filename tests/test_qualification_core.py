"""Lot 5, step 2: matrix, questionnaire, targets and storage."""
import json
import os

import pytest

from core.validation import ValidationError
from measure.iperf_tools import rate_label
from qualification import context, model, plan, targets
from qualification.store import Store

ANSWERS = {'circuit_ref': 'REF-1', 'subscribed_mbps': 1000, 'production_traffic': 'no',
           'service_type': 'ip', 'symptom': 'permanent', 'distinct_paths': True,
           'second_site': 'yes', 'local_test': 'yes'}


@pytest.fixture
def catalog(tmp_path):
    return targets.load_catalog(str(tmp_path))


def parse(catalog, **changes):
    data = {key: value for key, value in {**ANSWERS, **changes}.items() if value is not ...}
    return context.parse_context(data, catalog)


@pytest.mark.parametrize('subscribed, kbps', [
    (1, [100, 500, 900, 1000]),
    (100, [10_000, 50_000, 90_000, 100_000]),
    (1000, [100_000, 500_000, 900_000, 1_000_000]),
    (2000, [100_000, 500_000, 900_000, 1_000_000]),
])
def test_ramp_steps_are_exact_and_capped(subscribed, kbps):
    steps = plan.ramp_steps(plan.ramp_base(subscribed))

    assert [s.kbps for s in steps] == kbps
    assert [(s.percent, s.duration) for s in steps] == [(10, 30), (50, 30), (90, 60), (100, 60)]


@pytest.mark.parametrize('kbps, label', [(100, '100K'), (900_000, '900M'), (1500, '1500K')])
def test_rate_label(kbps, label):
    assert rate_label(kbps) == label


def test_matrix_groups_lines_by_position():
    by_position = {p: [line.id for line in plan.LINES if line.position == p]
                   for p in plan.POSITIONS}

    assert by_position == {'lan': ['T1'], 'termination': ['T2', 'T3', 'T4', 'T6'],
                           'site_b': ['T5']}
    assert [line.target for line in plan.LINES] == ['C1', 'C1', 'C2', 'C3', 'C1', 'SiteB']


@pytest.mark.parametrize('start_hour, seconds, crosses', [(3, 3600 * 2, True),
                                                          (5, 3600, False),
                                                          (23, 3600 * 6, True)])
def test_daily_reboot_warning(start_hour, seconds, crosses):
    from datetime import datetime

    assert plan.crosses_daily_reboot(datetime(2026, 1, 1, start_hour), seconds) is crosses


def test_default_catalog(catalog):
    assert catalog.defaults == {'C1': 'online', 'C2': 'moji', 'C3': 'ip-projects'}
    assert [(t.host, t.ports.first, t.ports.last) for t in catalog.targets] == [
        ('ping.online.net', 5200, 5209), ('iperf3.moji.fr', 5200, 5240),
        ('speedtest.serverius.net', 5002, 5002), ('speedtest.ip-projects.de', 5201, 5201)]
    assert catalog.targets[2].fallback.host == 'ch.iperf.014.fr'
    assert targets.public_list(catalog)[0]['ports'] == '5200-5209'


def test_config_file_replaces_the_default_catalog(tmp_path):
    entry = {'id': 'lab', 'host': '192.0.2.1', 'ports': '5201', 'udp': True}
    (tmp_path / targets.OVERRIDE_NAME).write_text(json.dumps(
        {'targets': [entry], 'defaults': {'C1': 'lab', 'C2': 'lab', 'C3': 'lab'}}))

    assert [t.id for t in targets.load_catalog(str(tmp_path)).targets] == ['lab']


@pytest.mark.parametrize('content', [
    'garbage', '[]', '{"targets": []}',
    '{"targets": [{"id": "a", "host": "-x", "ports": "1", "udp": true}], "defaults": {}}',
    '{"targets": [{"id": "a", "host": "h", "ports": "9-1", "udp": true}], "defaults": {}}',
])
def test_an_invalid_config_file_is_reported_not_ignored(tmp_path, content):
    (tmp_path / targets.OVERRIDE_NAME).write_text(content)

    with pytest.raises(ValidationError, match='srv.qualif_targets_invalid'):
        targets.load_catalog(str(tmp_path))


def test_complete_context(catalog):
    result = parse(catalog, public_ip='198.51.100.7', router_model='  Box 3  ',
                   site_b_mbps='200', site_b_host='192.0.2.9', site_b_port=5201,
                   product='Fibre', business_description='a\nb', wiring_description='w')

    assert result['subscribed_mbps'] == 1000
    assert result['site_b_mbps'] == 200
    assert result['site_b_server'] == {'host': '192.0.2.9', 'port': 5201}
    assert result['router_model'] == 'Box 3'
    assert result['public_ip'] == '198.51.100.7'
    assert result['public_ip_verified'] is False
    assert result['targets'] == catalog.defaults


def test_optional_values_are_never_invented(catalog):
    result = parse(catalog)

    assert result['public_ip'] == result['router_model'] == ''
    assert result['site_b_server'] is None
    assert (result['site_b_mbps'], result['site_b_mbps_entered']) == (1000, False)


@pytest.mark.parametrize('field, value', [
    ('circuit_ref', ...), ('circuit_ref', '../x'), ('circuit_ref', 'a b'),
    ('subscribed_mbps', ...), ('subscribed_mbps', 0), ('subscribed_mbps', '1.5'),
    ('subscribed_mbps', True), ('production_traffic', ...), ('production_traffic', 'maybe'),
    ('service_type', ''), ('symptom', ['unknown']), ('public_ip', '1.2.3'),
    ('public_ip', '<script>'), ('business_description', 'x' * 2001), ('router_model', 5),
    ('site_b_mbps', -1), ('site_b_host', '-oProxy'), ('site_b_host', '::1'),
    ('distinct_paths', 'yes'), ('targets', {'C1': 'nope', 'C2': 'moji', 'C3': 'serverius'}),
    ('targets', {'C1': 'moji', 'C2': 'moji', 'C3': 'serverius'}), ('targets', 'online'),
])
def test_trapped_values_are_refused(catalog, field, value):
    extra = {'site_b_port': 5201} if field == 'site_b_host' else {}

    with pytest.raises(ValidationError) as error:
        parse(catalog, **{field: value, **extra})

    assert error.value.params == {'field': field}


def test_a_site_b_server_needs_host_and_port(catalog):
    with pytest.raises(ValidationError):
        parse(catalog, site_b_host='192.0.2.9')


def test_a_non_udp_target_is_not_proposable(tmp_path):
    entries = [{'id': i, 'host': f'{i}.example', 'ports': '5201', 'udp': i != 'd'}
               for i in 'abcd']
    (tmp_path / targets.OVERRIDE_NAME).write_text(json.dumps(
        {'targets': entries, 'defaults': {'C1': 'a', 'C2': 'b', 'C3': 'c'}}))
    catalog = targets.load_catalog(str(tmp_path))

    assert [t['id'] for t in targets.public_list(catalog)] == ['a', 'b', 'c']
    with pytest.raises(ValidationError):
        parse(catalog, targets={'C1': 'd', 'C2': 'b', 'C3': 'c'})


def test_confidence_reducers_and_flags(catalog):
    values = parse(catalog, production_traffic='unknown', service_type='unknown',
                   symptom='unknown', distinct_paths=False, subscribed_mbps=2000)

    assert context.confidence_reducers(values) == [
        'production_traffic_unknown', 'service_type_unknown', 'symptom_unknown']
    assert context.initial_flags(values) == ['capped', 'localization_not_established',
                                             'preliminary']


def test_a_new_campaign_lists_the_runnable_lines(catalog):
    without = model.new_campaign(parse(catalog), {'speedbox': '2'}, '2026-01-01T00:00:00')
    with_b = model.new_campaign(parse(catalog, site_b_host='h', site_b_port=1), {}, 'now')

    assert [line['id'] for line in without['lines']] == ['T1', 'T2', 'T3', 'T4', 'T5']
    assert [line['id'] for line in with_b['lines']][-1] == 'T6'
    assert (without['status'], without['schema_version'], without['tcp']) == ('draft', 1, None)


def test_model_updates_never_mutate(catalog):
    campaign = model.new_campaign(parse(catalog), {}, 'now')
    before = json.dumps(campaign)

    updated = model.update_line(campaign, 'T2', status='done')
    updated = model.add_event(updated, 'now', 'fallback', line='T2')

    assert json.dumps(campaign) == before
    assert model.line(updated, 'T2')['status'] == 'done'
    assert updated['events'] == [{'at': 'now', 'code': 'fallback', 'line': 'T2'}]


@pytest.mark.parametrize('statuses, expected', [
    (['done'] * 5, 'done'), (['done', 'failed', 'pending', 'pending', 'pending'], 'interrupted'),
    (['done', 'pending', 'pending', 'pending', 'pending'], 'draft'),
])
def test_campaign_status_follows_its_lines(catalog, statuses, expected):
    campaign = model.new_campaign(parse(catalog), {}, 'now')
    for line, status in zip(campaign['lines'], statuses):
        campaign = model.update_line(campaign, line['id'], status=status)
    campaign = {**campaign, 'tcp': {'line': 'T2', 'tests': [], 'skipped': 'udp_loss'}}

    assert model.final_status(campaign) == expected


@pytest.fixture
def store(tmp_path):
    return Store(lambda: str(tmp_path))


def test_create_load_list_delete(store):
    created = store.create({'status': 'draft', 'context': {'circuit_ref': 'R'}})

    assert store.load(created['id']) == created
    assert [(c['id'], c['circuit_ref']) for c in store.list()] == [(created['id'], 'R')]
    assert store.delete(created['id']) is True
    assert store.load(created['id']) is None
    assert store.delete(created['id']) is False


@pytest.mark.parametrize('campaign_id', ['..', '../x', '20260101T000000Z-zzzz', '', None,
                                         '20260101T000000Z-a3f1/..', '/etc'])
def test_a_trapped_identifier_reaches_no_file(store, campaign_id):
    assert store.load(campaign_id) is None
    assert store.delete(campaign_id) is False


def test_an_interrupted_write_leaves_the_old_file_readable(store, monkeypatch):
    campaign = store.create({'status': 'draft'})

    def power_cut(*args):
        raise OSError('power cut')

    monkeypatch.setattr(os, 'replace', power_cut)
    with pytest.raises(OSError):
        store.save({**campaign, 'status': 'running'})

    assert store.load(campaign['id'])['status'] == 'draft'
    assert sorted(os.listdir(store.directory(campaign['id']))) == ['campaign.json', 'raw']


def test_a_damaged_campaign_file_is_skipped(store):
    campaign = store.create({'status': 'draft'})
    with open(os.path.join(store.directory(campaign['id']), 'campaign.json'), 'w') as f:
        f.write('{')

    assert store.load(campaign['id']) is None
    assert store.list() == []


def test_raw_outputs_are_never_overwritten(store):
    campaign = store.create({'status': 'draft'})

    first = store.write_raw(campaign['id'], 'a.json', 'one')
    second = store.write_raw(campaign['id'], 'a.json', 'two')

    assert (first, second) == ('raw/a.json', 'raw/a-2.json')
    with open(os.path.join(store.directory(campaign['id']), first)) as f:
        assert f.read() == 'one'


@pytest.mark.parametrize('name', ['../a', 'a/b', '.hidden', ''])
def test_an_unsafe_raw_name_is_refused(store, name):
    campaign = store.create({'status': 'draft'})

    with pytest.raises(ValueError):
        store.write_raw(campaign['id'], name, 'x')


def test_recovery_marks_running_work_as_interrupted(store):
    attempt = {'status': 'running'}
    created = store.create({'status': 'running', 'events': [], 'lines': [
        {'id': 'T1', 'status': 'done', 'attempts': [{'status': 'done'}]},
        {'id': 'T2', 'status': 'running', 'attempts': [attempt]}]})
    store.create({'status': 'draft', 'events': [], 'lines': []})

    store.interrupt_running('now')

    recovered = store.load(created['id'])
    assert recovered['status'] == 'interrupted'
    assert [line['status'] for line in recovered['lines']] == ['done', 'interrupted']
    assert recovered['lines'][1]['attempts'] == [{'status': 'interrupted'}]
    assert recovered['events'] == [{'at': 'now', 'code': 'restart_recovery'}]
