"""Old backups are pruned after every new backup, automatic ones included.

Bug (Nov 2026, production): the retention setting was applied only by
Back Up Now. The automatic backup at logout, timeout and exit — how nearly
every backup is made — never pruned, so with any setting but "Forever" old
backups piled up silently (456 files since March). The pruning itself also
had no tests at all.

The files here are tiny but real zips: since 2026-12-28 pruning opens the
newer chain before it deletes an older one.
"""
import zipfile
from datetime import datetime, timedelta

import pytest

from utils import backup
from web.app import app as flask_app  # noqa: F401  (configures the app)


@pytest.fixture
def install(tmp_path, monkeypatch):
    for name in ('data', 'backups', 'cloud'):
        (tmp_path / name).mkdir()
    (tmp_path / 'data' / 'edgecase.db').write_bytes(b'db')
    monkeypatch.setattr(backup, 'DATA_ROOT', tmp_path)
    monkeypatch.setattr(backup, 'DATA_DIR', tmp_path / 'data')
    monkeypatch.setattr(backup, 'ATTACHMENTS_DIR', tmp_path / 'attachments')
    monkeypatch.setattr(backup, 'ASSETS_DIR', tmp_path / 'assets')
    monkeypatch.setattr(backup, 'BACKUPS_DIR', tmp_path / 'backups')
    monkeypatch.setattr(backup, 'MANIFEST_FILE', tmp_path / 'backups' / 'manifest.json')
    return tmp_path


def _entry(install, kind, days_ago, chain=None, folder='cloud'):
    when = datetime.now() - timedelta(days=days_ago)
    prefix = {'full': 'full', 'incremental': 'incr', 'pre_restore': 'pre_restore'}[kind]
    name = f"{prefix}_{when:%Y-%m-%d_%H%M%S}_{days_ago}.zip"
    with zipfile.ZipFile(install / folder / name, 'w') as zf:
        zf.writestr('data/edgecase.db', 'db')
    entry = {'filename': name, 'type': kind, 'created_at': when.isoformat(),
             'backup_dir': str(install / folder), 'backup_size': 3,
             'original_size': 3, 'file_count': 1, 'deleted_count': 0}
    if chain:
        entry['chain_id'] = chain
    return entry


def _chain(install, name, full_days_ago, incr_days_ago=(), folder='cloud'):
    return [_entry(install, 'full', full_days_ago, name, folder)] + [
        _entry(install, 'incremental', d, name, folder) for d in incr_days_ago]


def _save(entries):
    manifest = backup.load_manifest()
    manifest['backups'] = entries
    backup.save_manifest(manifest)


def _left(install):
    """(filenames in the manifest, zip files on disk)."""
    in_manifest = sorted(b['filename'] for b in backup.load_manifest()['backups'])
    on_disk = sorted(p.name for d in ('cloud', 'backups') for p in (install / d).glob('*.zip'))
    return in_manifest, on_disk


def _names(entries):
    return sorted(e['filename'] for e in entries)


# -- the pruning rules -------------------------------------------------------

def test_chains_wholly_older_than_the_period_are_deleted(install):
    old = _chain(install, 'old', 300, (298, 295))
    older = _chain(install, 'older', 400, (396,))
    recent = _chain(install, 'recent', 30, (28,))
    current = _chain(install, 'current', 5, (3, 1))
    _save(older + old + recent + current)

    backup.cleanup_old_backups('6_months')

    in_manifest, on_disk = _left(install)
    assert in_manifest == on_disk == _names(recent + current)


def test_a_chain_is_kept_whole_while_any_part_is_inside_the_period(install):
    straddling = _chain(install, 'straddling', 185, (182, 178))   # 178 < 180 days
    current = _chain(install, 'current', 5)
    _save(straddling + current)

    backup.cleanup_old_backups('6_months')

    in_manifest, on_disk = _left(install)
    assert in_manifest == on_disk == _names(straddling + current)


def test_the_newest_chain_is_kept_however_old(install):
    ancient = _chain(install, 'ancient', 900, (890,))
    newest = _chain(install, 'newest', 500, (495,))
    _save(ancient + newest)

    backup.cleanup_old_backups('1_month')

    in_manifest, on_disk = _left(install)
    assert in_manifest == on_disk == _names(newest)


def test_a_single_old_chain_is_never_deleted(install):
    only = _chain(install, 'only', 900, (890,))
    _save(only)
    backup.cleanup_old_backups('1_month')
    assert _left(install) == (_names(only), _names(only))


@pytest.mark.parametrize("retention,kept", [
    ('1_month', {'d5'}), ('6_months', {'d5', 'd100'}),
    ('1_year', {'d5', 'd100', 'd300'}), ('forever', {'d5', 'd100', 'd300', 'd500'}),
])
def test_each_retention_period(install, retention, kept):
    chains = {f'd{d}': _chain(install, f'd{d}', d) for d in (500, 300, 100, 5)}
    _save([e for c in chains.values() for e in c])
    backup.cleanup_old_backups(retention)
    expected = _names([e for name, c in chains.items() if name in kept for e in c])
    assert _left(install) == (expected, expected)


def test_backups_are_deleted_from_the_folder_each_was_written_to(install):
    old_cloud = _chain(install, 'old-cloud', 300, (295,), folder='cloud')
    old_local = _chain(install, 'old-local', 250, (245,), folder='backups')
    current = _chain(install, 'current', 5, folder='cloud')
    _save(old_cloud + old_local + current)

    backup.cleanup_old_backups('6_months')

    assert _left(install) == (_names(current), _names(current))


def test_old_safety_backups_go_and_recent_ones_stay(install):
    old_safety = [_entry(install, 'pre_restore', 300, folder='backups')]
    new_safety = [_entry(install, 'pre_restore', 20, folder='backups')]
    chains = _chain(install, 'old', 300) + _chain(install, 'current', 5)
    _save(old_safety + new_safety + chains)

    backup.cleanup_old_backups('6_months')

    expected = _names(new_safety + chains[1:])
    assert _left(install) == (expected, expected)


def test_a_file_outside_the_manifest_is_left_alone(install):
    stray = install / 'cloud' / 'incr_2026-01-12_133454.zip'
    stray.write_bytes(b'zip')
    _save(_chain(install, 'old', 300) + _chain(install, 'current', 5))
    backup.cleanup_old_backups('6_months')
    assert stray.exists()


# -- pruning follows every new backup ---------------------------------------

class _Db:
    def __init__(self, retention, command=''):
        self.settings = {'backup_frequency': 'session', 'backup_retention': retention,
                         'post_backup_command': command}

    def checkpoint(self):
        pass

    def get_setting(self, key, default=None):
        return self.settings.get(key, default)


def _aged_backups(install):
    old = _chain(install, 'old', 300, (295,))
    current = _chain(install, 'current', 5, (3,))
    _save(old + current)
    return old, current


def _new_backup(install, monkeypatch):
    """Stand in for create_backup (it needs a real encrypted database)."""
    made = {'filename': 'incr_new.zip', 'type': 'incremental'}
    monkeypatch.setattr(backup, 'create_backup', lambda *a, **k: made)


def test_automatic_backup_prunes(install, monkeypatch, capsys):
    from web.cli import _run_shutdown_backup
    old, current = _aged_backups(install)
    _new_backup(install, monkeypatch)

    _run_shutdown_backup(_Db('6_months'), label="Logout")

    assert _left(install) == (_names(current), _names(current)), (
        "the automatic backup did not apply the retention setting")
    assert backup.get_backup_error() is None


def test_automatic_backup_with_forever_deletes_nothing(install, monkeypatch):
    from web.cli import _run_shutdown_backup
    old, current = _aged_backups(install)
    _new_backup(install, monkeypatch)
    _run_shutdown_backup(_Db('forever'), label="Logout")
    assert _left(install)[1] == _names(old + current)


def test_nothing_is_pruned_when_no_backup_was_made(install, monkeypatch):
    from web.cli import _run_shutdown_backup
    old, current = _aged_backups(install)
    monkeypatch.setattr(backup, 'create_backup', lambda *a, **k: None)
    _run_shutdown_backup(_Db('6_months'), label="Logout")
    assert _left(install)[1] == _names(old + current)


def test_back_up_now_still_prunes(client, app_db, install, monkeypatch):
    old, current = _aged_backups(install)
    _new_backup(install, monkeypatch)
    app_db.set_setting('backup_retention', '6_months')
    assert client.post('/api/backup/now').get_json()['success'] is True
    assert _left(install) == (_names(current), _names(current))


def test_a_pruning_failure_is_kept_for_the_next_login_and_the_command_still_runs(
        install, monkeypatch, capsys):
    import sys
    from web.cli import _run_shutdown_backup
    _aged_backups(install)
    _new_backup(install, monkeypatch)

    def broken(*a, **k):
        raise OSError("Permission denied")

    monkeypatch.setattr(backup, 'cleanup_old_backups', broken)
    marker = install / 'ran'
    command = f'{sys.executable} -c "open(r\'{marker}\', \'a\').close()"'
    _run_shutdown_backup(_Db('6_months', command), label="Logout")

    assert marker.exists(), "a pruning failure must not stop the off-site copy"
    warning = backup.get_backup_error()
    assert "could not be pruned" in warning and "Permission denied" in warning
