"""A backup's own file list must not be able to delete files outside the
restore.

Bug (Dec 2026, found by comparing EdgeCase's backup code with MailRepo's
and Hermanubis's): each incremental backup carries a list of files deleted
since the previous one, and staging a restore deleted every listed path
from the staging folder — joined to it with no check. A list entry that is
an absolute path, or climbs out with "..", named a file anywhere on the
machine, and restoring from such a backup deleted it. Backups carry no
integrity protection, so the list is only as trustworthy as everyone who
can write to the backup folder (a cloud account, for one). MailRepo closed
this in its September 2026 security review and Hermanubis checks it;
EdgeCase never got the fix.

A backup whose list is not a plain list of paths inside the backup is now
refused before anything is staged.
"""
import json
import zipfile
from datetime import datetime

import pytest

from utils import backup
from web.app import app as flask_app  # noqa: F401  (configures the app)


@pytest.fixture
def install(tmp_path, monkeypatch):
    root = tmp_path / 'install'
    for name in ('data', 'backups', 'cloud'):
        (root / name).mkdir(parents=True)
    monkeypatch.setattr(backup, 'DATA_ROOT', root)
    monkeypatch.setattr(backup, 'DATA_DIR', root / 'data')
    monkeypatch.setattr(backup, 'ATTACHMENTS_DIR', root / 'attachments')
    monkeypatch.setattr(backup, 'ASSETS_DIR', root / 'assets')
    monkeypatch.setattr(backup, 'BACKUPS_DIR', root / 'backups')
    monkeypatch.setattr(backup, 'MANIFEST_FILE', root / 'backups' / 'manifest.json')
    monkeypatch.setattr(backup, 'RESTORE_STAGING_DIR', root / '.restore_staging')
    # The safety backup needs a real encrypted database; not under test.
    monkeypatch.setattr(backup, 'create_pre_restore_backup', lambda db=None: None)
    return root


def _zip(install, name, files, deleted=None):
    path = install / 'cloud' / name
    with zipfile.ZipFile(path, 'w') as zf:
        for arcname, content in files.items():
            zf.writestr(arcname, content)
        if deleted is not None:
            zf.writestr('_backup_metadata.json', json.dumps({'deleted_files': deleted}))
    return str(path)


def _point(*zips):
    return {'id': 'chain_full', 'created_at': datetime.now().isoformat(),
            'files_needed': list(zips)}


def _staged(install):
    staging = install / '.restore_staging'
    if not staging.exists():
        return None
    return sorted(str(p.relative_to(staging)) for p in staging.rglob('*') if p.is_file())


# -- the bug -----------------------------------------------------------------

def test_absolute_path_in_the_deleted_list_deletes_nothing(install, tmp_path):
    victim = tmp_path / 'tax_return.pdf'
    victim.write_text('irreplaceable')
    full = _zip(install, 'full_2026-12-01_100000.zip', {'data/edgecase.db': 'db'})
    incr = _zip(install, 'incr_2026-12-02_100000.zip', {'data/edgecase.db': 'db2'},
                deleted=[str(victim)])

    with pytest.raises(backup.UnsafeBackupError):
        backup.prepare_restore_from_point(_point(full, incr))

    assert victim.exists(), "restoring a backup deleted a file outside the restore"


def test_climbing_path_in_the_deleted_list_deletes_nothing(install):
    victim = install / 'data' / 'edgecase.db'      # the live database itself
    victim.write_text('live practice data')
    full = _zip(install, 'full_2026-12-01_100000.zip', {'data/edgecase.db': 'db'})
    incr = _zip(install, 'incr_2026-12-02_100000.zip', {'data/edgecase.db': 'db2'},
                deleted=['../data/edgecase.db'])

    with pytest.raises(backup.UnsafeBackupError):
        backup.prepare_restore_from_point(_point(full, incr))

    assert victim.read_text() == 'live practice data'


# -- a refused backup stages nothing ----------------------------------------

def test_a_refused_backup_leaves_no_restore_pending(install, tmp_path):
    victim = tmp_path / 'x'
    victim.write_text('x')
    full = _zip(install, 'full_2026-12-01_100000.zip', {'data/edgecase.db': 'db'})
    incr = _zip(install, 'incr_2026-12-02_100000.zip', {}, deleted=[str(victim)])

    with pytest.raises(backup.UnsafeBackupError):
        backup.prepare_restore_from_point(_point(full, incr))

    assert not backup.check_restore_pending()
    assert not _staged(install), "files were staged from a backup that was refused"


def test_the_refusal_says_what_is_wrong_in_plain_words(install, tmp_path):
    full = _zip(install, 'full_2026-12-01_100000.zip', {'data/edgecase.db': 'db'},
                deleted=['/etc/hosts'])
    with pytest.raises(backup.UnsafeBackupError) as err:
        backup.prepare_restore_from_point(_point(full))
    message = str(err.value)
    assert 'full_2026-12-01_100000.zip' in message
    assert 'damaged or has been altered' in message
    assert 'Nothing was restored' in message


@pytest.mark.parametrize("deleted", [
    'attachments/1/a.bin',            # a string, not a list
    [42],                             # not a path
    [''],                             # empty
    [None],
    {'attachments/1/a.bin': True},    # not a list
    ['attachments/1/../../../x'],     # climbs out part-way through
])
def test_a_malformed_deleted_list_is_refused(install, deleted):
    full = _zip(install, 'full_2026-12-01_100000.zip', {'data/edgecase.db': 'db'},
                deleted=deleted)
    with pytest.raises(backup.UnsafeBackupError):
        backup.prepare_restore_from_point(_point(full))


# -- honest backups restore as before ---------------------------------------

def test_a_deleted_file_is_still_removed_from_the_restore(install):
    full = _zip(install, 'full_2026-12-01_100000.zip',
                {'data/edgecase.db': 'db', 'attachments/1/a.bin': 'a',
                 'attachments/1/b.bin': 'b'})
    incr = _zip(install, 'incr_2026-12-02_100000.zip', {'data/edgecase.db': 'db2'},
                deleted=['attachments/1/a.bin'])

    backup.prepare_restore_from_point(_point(full, incr))

    assert _staged(install) == ['.restore_marker', 'attachments/1/b.bin',
                                'data/edgecase.db']
    assert backup.check_restore_pending()


def test_deleted_then_recreated_survives(install):
    full = _zip(install, 'full_2026-12-01_100000.zip',
                {'data/edgecase.db': 'db', 'assets/logo.png': 'old'})
    gone = _zip(install, 'incr_2026-12-02_100000.zip', {}, deleted=['assets/logo.png'])
    back = _zip(install, 'incr_2026-12-03_100000.zip', {'assets/logo.png': 'new'})

    backup.prepare_restore_from_point(_point(full, gone, back))

    assert (install / '.restore_staging' / 'assets' / 'logo.png').read_text() == 'new'


def test_a_listed_file_the_restore_never_held_is_ignored(install):
    full = _zip(install, 'full_2026-12-01_100000.zip', {'data/edgecase.db': 'db'},
                deleted=['attachments/9/never_backed_up.bin'])
    backup.prepare_restore_from_point(_point(full))
    assert _staged(install) == ['.restore_marker', 'data/edgecase.db']


# -- a folder's own manifest cannot point outside the folder ---------------

def test_a_folder_manifest_cannot_name_a_file_outside_the_folder(install, tmp_path):
    folder = install / 'cloud'
    outside = tmp_path / 'elsewhere'
    outside.mkdir()
    with zipfile.ZipFile(outside / 'full_2026-12-01_100000.zip', 'w') as zf:
        zf.writestr('data/edgecase.db', 'planted')
    when = datetime(2026, 12, 1, 10).isoformat()
    for filename in (str(outside / 'full_2026-12-01_100000.zip'),
                     '../../elsewhere/full_2026-12-01_100000.zip'):
        points = backup.build_restore_points(
            [{'filename': filename, 'type': 'full', 'chain_id': 'c1',
              'created_at': when, 'backup_size': 1}],
            override_dir=folder)
        for point in points:
            for needed in point['files_needed']:
                assert folder.resolve() in type(folder)(needed).resolve().parents, (
                    f"restore point reads {needed}, outside the chosen folder")
