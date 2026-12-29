"""Importing app.py generates key files: they must never land in the repository."""
from pathlib import Path

CONFIG = Path(__file__).parent.parent / 'config'


def test_app_import_writes_no_key_in_the_repository(app):
    for key_file in ('.secret_key', '.fernet_key'):
        assert not (CONFIG / key_file).exists()


def test_campaigns_holding_customer_data_stay_out_of_git_and_the_image():
    for name in ('.gitignore', '.dockerignore'):
        assert 'results/campaigns/' in (CONFIG.parent / name).read_text().splitlines(), name
