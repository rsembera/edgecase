"""EdgeCase checked against docs/Backup_Rules.md, rule by rule (2026-12-27).

Nine of the twelve rules were already met and are pinned by other test
files (named in the CHANGELOG entry). This file covers the three gaps the
check found:

Rule 3 — deleting backups deletes only backups. Pruning and the delete
    button removed whatever path a manifest entry named. EdgeCase's
    manifest never leaves the machine, so reaching this needed a damaged
    or hand-edited manifest; the rule is that it must not matter.
Rule 7 — a failure after the backup is reported. Back Up Now printed a
    pruning failure to the console and told the page nothing.
Rule 2 — a manifest found in a backup folder never decides. A sidecar
    manifest holding entries that are not entries (damaged, or altered)
    stopped disaster recovery from that folder outright, with the backups
    beside it intact.
"""
import json
import zipfile
from datetime import datetime, timedelta

import pytest

from utils import backup
from web.app import app as flask_app  # noqa: F401  (configures the app)


@pytest.fixture
def install(tmp_path, monkeypatch):
    root = tmp_path / 'install'
    for name in ('data', 'backups', 'cloud'):
        (root / name).mkdir(parents=True)
    (root / 'data' / 'edgecase.db').write_bytes(b'db')
    monkeypatch.setattr(backup, 'DATA_ROOT', root)
    monkeypatch.setattr(backup, 'DATA_DIR', root / 'data')
    monkeypatch.setattr(backup, 'ATTACHMENTS_DIR', root / 'attachments')
    monkeypatch.setattr(backup, 'ASSETS_DIR', root / 'assets')
    monkeypatch.setattr(backup, 'BACKUPS_DIR', root / 'backups')
    monkeypatch.setattr(backup, 'MANIFEST_FILE', root / 'backups' / 'manifest.json')
    monkeypatch.setattr(backup, 'RESTORE_STAGING_DIR', root / '.restore_staging')
    return root


def _entry(folder, kind, days_ago, chain=None, filename=None):
    when = datetime.now() - timedelta(days=days_ago)
    prefix = {'full': 'full', 'incremental': 'incr', 'pre_restore': 'pre_restore'}[kind]
    name = filename or f"{prefix}_{when:%Y-%m-%d_%H%M%S}.zip"
    if filename is None:
        with zipfile.ZipFile(folder / name, 'w') as zf:
            zf.writestr('data/edgecase.db', 'db')
    entry = {'filename': name, 'type': kind, 'created_at': when.isoformat(),
             'backup_dir': str(folder), 'backup_size': 3, 'original_size': 3,
             'file_count': 1, 'deleted_count': 0}
    entry['chain_id'] = chain or ('pre_restore' if kind == 'pre_restore' else name)
    return entry


def _save(entries):
    manifest = backup.load_manifest()
    manifest['backups'] = entries
    backup.save_manifest(manifest)


def _listed():
    return sorted(b['filename'] for b in backup.load_manifest()['backups'])


# -- Rule 3 ------------------------------------------------------------------

def test_pruning_never_deletes_a_file_that_is_not_a_backup(install, tmp_path):
    victim = tmp_path / 'thesis.docx'
    victim.write_text('irreplaceable')
    cloud = install / 'cloud'
    bogus_chain = _entry(tmp_path, 'full', 400, chain='old', filename='thesis.docx')
    bogus_incr = _entry(tmp_path, 'incremental', 399, chain='old', filename='thesis.docx')
    bogus_safety = _entry(tmp_path, 'pre_restore', 400, filename='thesis.docx')
    current = _entry(cloud, 'full', 2, chain='current')
    _save([bogus_chain, bogus_incr, bogus_safety, current])

    backup.cleanup_old_backups('1_month')

    assert victim.exists(), "pruning deleted a file that is not a backup"
    assert _listed() == [current['filename']], "the bogus entries should be dropped"


def test_pruning_still_deletes_real_old_backups(install):
    cloud = install / 'cloud'
    old_full = _entry(cloud, 'full', 400, chain='old')
    old_incr = _entry(cloud, 'incremental', 399, chain='old')
    old_safety = _entry(cloud, 'pre_restore', 400)
    current = _entry(cloud, 'full', 2, chain='current')
    _save([old_full, old_incr, old_safety, current])

    backup.cleanup_old_backups('1_month')

    assert sorted(p.name for p in cloud.glob('*.zip')) == [current['filename']]
    assert _listed() == [current['filename']]


@pytest.mark.parametrize("kind", ['pre_restore', 'full', 'incremental'])
def test_delete_button_never_deletes_a_file_that_is_not_a_backup(install, tmp_path, kind):
    victim = tmp_path / 'thesis.docx'
    victim.write_text('irreplaceable')
    cloud = install / 'cloud'
    bogus = _entry(tmp_path, kind, 10, chain='c1', filename='thesis.docx')
    newer = _entry(cloud, 'full', 2, chain='c2')
    _save([bogus, newer])

    backup.delete_backup('thesis.docx')

    assert victim.exists(), "the delete button deleted a file that is not a backup"
    assert _listed() == [newer['filename']]


def test_delete_button_cascade_never_deletes_a_file_that_is_not_a_backup(install, tmp_path):
    victim = tmp_path / 'thesis.docx'
    victim.write_text('irreplaceable')
    cloud = install / 'cloud'
    full = _entry(cloud, 'full', 10, chain='c1')
    bogus_incr = _entry(tmp_path, 'incremental', 9, chain='c1', filename='thesis.docx')
    newer = _entry(cloud, 'full', 2, chain='c2')
    _save([full, bogus_incr, newer])

    backup.delete_backup(full['filename'])

    assert victim.exists()
    assert not (cloud / full['filename']).exists()


def test_delete_button_still_deletes_a_real_backup(install):
    cloud = install / 'cloud'
    safety = _entry(cloud, 'pre_restore', 10)
    keep = _entry(cloud, 'full', 2, chain='c2')
    _save([safety, keep])

    backup.delete_backup(safety['filename'])

    assert not (cloud / safety['filename']).exists()
    assert _listed() == [keep['filename']]


# -- Rule 7 ------------------------------------------------------------------

def test_back_up_now_reports_a_pruning_failure(client, app_db, install, monkeypatch):
    monkeypatch.setattr(backup, 'create_backup',
                        lambda *a, **k: {'filename': 'incr_new.zip', 'type': 'incremental'})

    def broken(*a, **k):
        raise OSError("Permission denied")

    monkeypatch.setattr(backup, 'cleanup_old_backups', broken)
    app_db.set_setting('backup_retention', '6_months')
    app_db.set_setting('post_backup_command', '')

    data = client.post('/api/backup/now').get_json()

    assert data['success'] is True and data['backup'], "the backup itself still succeeded"
    assert 'old backups could not be removed' in data['warning'].lower()
    assert 'Permission denied' in data['warning']


def test_back_up_now_reports_both_failures_together(client, app_db, install, monkeypatch):
    import sys
    monkeypatch.setattr(backup, 'create_backup',
                        lambda *a, **k: {'filename': 'incr_new.zip', 'type': 'incremental'})
    monkeypatch.setattr(backup, 'cleanup_old_backups',
                        lambda *a, **k: (_ for _ in ()).throw(OSError("disk says no")))
    app_db.set_setting('backup_retention', '6_months')
    app_db.set_setting('post_backup_command', f'{sys.executable} -c "import sys; sys.exit(4)"')

    warning = client.post('/api/backup/now').get_json()['warning']

    assert 'disk says no' in warning and 'exit code 4' in warning


# -- Rule 2 ------------------------------------------------------------------

def _real_full(folder, name='full_2026-08-01_100000.zip'):
    with zipfile.ZipFile(folder / name, 'w') as zf:
        zf.writestr('data/edgecase.db', b'db-bytes')
        zf.writestr('data/.salt', b'salt')
        zf.writestr('data/.secret_key', b'secret')
    return name


@pytest.mark.parametrize("backups", [
    ['not an entry'],
    [None, 42],
    [{'filename': 5}],
    [{'chain_id': 'c1', 'type': 'full'}],                       # no filename, no date
    [{'chain_id': 'c1', 'type': 'full', 'filename': 'full_2026-08-01_100000.zip'}],  # no date
    'not a list',
    {'filename': 'x'},
])
def test_a_folder_manifest_that_makes_no_sense_does_not_stop_recovery(install, backups):
    cloud = install / 'cloud'
    name = _real_full(cloud)
    (cloud / 'manifest.json').write_text(
        json.dumps({'app': backup.APP_ID, 'backups': backups}))

    points, source = backup.discover_restore_points_in(cloud)

    assert source == 'reconstructed'
    assert [p['filename'] for p in points] == [name]
    assert points[0]['files_needed'] == [str(cloud / name)]


# -- Rules 4 and 5: already met, pinned here ---------------------------------

def test_finishing_a_restore_copies_only_the_known_things(install, monkeypatch):
    """Rule 4. Whatever else a backup zip holds goes nowhere."""
    monkeypatch.setattr(backup, 'create_pre_restore_backup', lambda db=None: None)
    monkeypatch.setattr(backup, 'set_restore_unverified', lambda: None)
    cloud = install / 'cloud'
    path = cloud / 'full_2026-12-01_100000.zip'
    with zipfile.ZipFile(path, 'w') as zf:
        zf.writestr('data/edgecase.db', 'restored db')
        zf.writestr('data/.salt', 'salt')
        zf.writestr('data/planted.py', 'x')
        zf.writestr('attachments/1/a.bin', 'a')
        zf.writestr('main.py', 'planted code')
        zf.writestr('web/app.py', 'planted code')
        zf.writestr('assets/run_me.sh', 'planted')
        zf.writestr('../climbs_out.txt', 'planted')
        zf.writestr('/absolute.txt', 'planted')

    backup.prepare_restore_from_point(
        {'id': 'p', 'created_at': datetime.now().isoformat(), 'files_needed': [str(path)]})
    backup.complete_restore()

    assert (install / 'data' / 'edgecase.db').read_text() == 'restored db'
    assert (install / 'attachments' / '1' / 'a.bin').exists()
    landed = sorted(str(p.relative_to(install)) for p in install.rglob('*')
                    if p.is_file() and 'cloud' not in p.parts and 'backups' not in p.parts)
    assert landed == ['attachments/1/a.bin', 'data/.salt', 'data/edgecase.db'], landed
    assert not (install.parent / 'climbs_out.txt').exists()


def test_saving_the_retention_setting_deletes_nothing(client, app_db, install):
    """Rule 5. Old backups go after a new backup, and at no other time."""
    cloud = install / 'cloud'
    old = _entry(cloud, 'full', 400, chain='old')
    current = _entry(cloud, 'full', 2, chain='current')
    _save([old, current])

    resp = client.post('/api/backup/settings', json={'retention': '1_month'})

    assert resp.status_code == 200
    assert (cloud / old['filename']).exists(), "choosing a retention period deleted backups"
