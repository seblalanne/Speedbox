"""On a computer the end of a QuickTest puts the paths beside the throughput."""
import json
import re

from pages import ROOT, needs_node, run_page
from test_quicktest_mtr_views import COMPARISON, udp

DIALOG = "document.getElementById('qt-complete-dialog').classList.contains('qt-done-two')"


def popup(result):
    event = {'step': 2, 'total': 7, 'label': 'UDP', 'attempt': 1, 'status': 'done',
             'server_name': 'Lab', 'protocol': 'udp', 'result': result}
    driver = (f'fire("quicktest_step", {json.dumps(event)});'
              'fire("quicktest_complete", {test_name: "t", total_steps: 7})')
    run = run_page('speedtest.html', driver, probe=DIALOG)
    return [block for block in run['written'] if 'qt-issues' in block][-1], run['probe']


@needs_node
def test_the_paths_get_their_own_column():
    block, is_two_columns = popup(udp(2, 'upload', path_comparison=COMPARISON))

    summary, paths = block.split('qt-done-paths')
    assert 'qt-done-summary' in summary and 'qt-rates' in summary
    assert 'path-title' in paths and 'qt-rates' not in paths
    assert is_two_columns is True


@needs_node
def test_without_a_path_the_dialog_stays_narrow():
    block, is_two_columns = popup(udp(2, 'upload'))

    assert 'qt-done-paths' not in block and 'qt-rates' in block
    assert is_two_columns is False


def test_two_columns_are_reserved_to_wide_screens():
    css = (ROOT / 'static/css/style.css').read_text()

    wide = re.findall(r'@media \(min-width: 1000px\) \{(.*?)\n\}', css, re.DOTALL)
    assert any('.qt-done-two' in block and 'grid-template-columns' in block for block in wide)
    assert '.qt-done-two' not in re.sub(r'@media \(min-width: 1000px\) \{.*?\n\}', '', css,
                                        flags=re.DOTALL)
