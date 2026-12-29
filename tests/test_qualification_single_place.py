"""A campaign run from where the box already is; the move to the LAN is an option."""
import pytest
from pages import needs_node, run_page
from qualification_fakes import ANSWERS, Box
from test_qualification_page import CID, attempt, campaign, line, posted, responses
from test_qualification_page_review import fill

from core.validation import ValidationError
from qualification import sheet

PAGE = 'qualification.html'
API = '/api/qualification'
ONE_PLACE = [line('T2', 'termination'), line('T3', 'termination'), line('T4', 'termination')]


def created(box, **changes):
    answers = {name: value for name, value in ANSWERS.items() if name != 'local_test'}
    return box.runner.create({**answers, 'second_site': 'no', **changes})


def test_by_default_every_line_is_run_from_where_the_box_is(tmp_path, monkeypatch):
    found = created(Box(tmp_path, monkeypatch))

    assert [(item['id'], item['position']) for item in found['lines']] == [
        ('T2', 'termination'), ('T3', 'termination'), ('T4', 'termination')]
    assert [gap['line'] for gap in sheet.gap_items(found)] == ['T2', 'T3', 'T4']


def test_the_local_network_line_is_added_on_request(tmp_path, monkeypatch):
    found = created(Box(tmp_path, monkeypatch), local_test='yes')

    assert [item['id'] for item in found['lines']] == ['T1', 'T2', 'T3', 'T4']


def test_an_older_campaign_without_the_answer_still_expects_its_local_line(tmp_path, monkeypatch):
    found = created(Box(tmp_path, monkeypatch), local_test='yes')
    older = {**found, 'context': {k: v for k, v in found['context'].items() if k != 'local_test'}}

    assert next(gap['line'] for gap in sheet.gap_items(older)) == 'T1'


def test_a_strange_answer_is_refused(tmp_path, monkeypatch):
    with pytest.raises(ValidationError):
        created(Box(tmp_path, monkeypatch), local_test='maybe')


@needs_node
@pytest.mark.parametrize('ticked, sent', [(False, 'no'), (True, 'yes')])
def test_the_questionnaire_sends_the_option(ticked, sent):
    driver = f'newCampaign(); {fill(local_test=ticked)} showStep(3); submitForm()'
    result = run_page(PAGE, driver, responses=responses(), probe='requests')

    assert posted(result, API)[0]['local_test'] == sent


@needs_node
def test_one_place_has_no_position_to_number_nor_to_move_to():
    done = [line('T2', 'termination', 'done', [attempt()]), *ONE_PLACE[1:]]
    result = run_page(PAGE, f'openCampaign("{CID}")', responses=responses(campaign(lines=done)))
    written = ''.join(result['written'])

    assert 'Lancer les mesures' in written and 'Emplacement de la SpeedBox' in written
    assert 'Position' not in written and 'Déplacer' not in written


@needs_node
def test_one_place_is_confirmed_without_naming_a_socket():
    probe = ('[document.getElementById("q-confirm-title").textContent,'
             'document.getElementById("q-confirm-label").textContent,'
             'document.getElementById("q-launch").textContent]')
    driver = f'openCampaign("{CID}").then(() => prepare("termination"))'
    result = run_page(PAGE, driver, responses=responses(campaign(lines=ONE_PLACE)), probe=probe)

    assert result['probe'] == ['Branchement de la SpeedBox',
                               'La SpeedBox est branchée sur le circuit à tester.',
                               'Lancer les mesures']


@needs_node
def test_positions_are_numbered_among_those_of_the_campaign():
    lines = [ONE_PLACE[0], line('T5', 'site_b')]
    result = run_page(PAGE, f'openCampaign("{CID}")', responses=responses(campaign(lines=lines)))
    written = ''.join(result['written'])

    assert 'Position 1 :' in written and 'Position 2 :' in written
    assert 'Position 3 :' not in written


def test_the_sheet_of_an_older_campaign_says_it_measured_from_the_lan(tmp_path, monkeypatch):
    found = created(Box(tmp_path, monkeypatch), local_test='yes')
    older = {**found, 'context': {k: v for k, v in found['context'].items() if k != 'local_test'}}

    assert 'Measured from the LAN: yes' in sheet.render(older, '2026-12-28T20:00:00+00:00')


@needs_node
@pytest.mark.parametrize('ticked, said', [(True, 'Oui'), (False, 'Non')])
def test_the_summary_says_whether_the_box_will_move(ticked, said):
    driver = f'newCampaign(); {fill(local_test=ticked)} showStep(3);'
    probe = 'document.getElementById("q-summary").innerHTML'
    result = run_page(PAGE, driver, responses=responses(), probe=probe)

    assert f'Mesure depuis le réseau local</strong> : {said}' in result['probe']
