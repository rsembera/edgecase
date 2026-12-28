"""
EdgeCase Equalizer - Backup System
Handles full and incremental backups with encryption support.

User-facing simplification:
- Single "Backup Now" button (system auto-decides full vs incremental)
- All backups are valid restore points
- No exposed complexity about backup chains
"""

import os
import json
import hashlib
import re
import secrets
import stat
import tempfile
import zipfile
import shutil
import threading
import time
from datetime import datetime, timedelta
from contextlib import contextmanager, nullcontext
from functools import wraps
from pathlib import Path

# Use config for all paths so EDGECASE_DATA override works
from core.config import DATA_ROOT, DATA_DIR, ATTACHMENTS_DIR, ASSETS_DIR, BACKUPS_DIR
from core.config import is_practice_asset

# Backups and every other manifest read-modify-write run one at a time.
# A manual "Back up now" can still be running when logout, the session
# timeout or atexit starts its own backup on another thread; unserialized,
# both loaded the manifest and whichever saved last dropped the other's
# entry (an orphan zip no restore list shows) along with its hash
# baseline. Reentrant because create_backup calls create_full/incremental.
_backup_lock = threading.RLock()


def _serialized(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        with _backup_lock:
            return fn(*args, **kwargs)
    return wrapper


# Application identity, stamped into every manifest EdgeCase writes.
# EdgeCase and MailRepo backups are byte-for-byte the same shape — same
# filename convention, same `data/.salt` and `data/.secret_key` paths —
# and the only structural difference is the database name inside a full
# zip. Restoring one app's backups into the other would overwrite key
# material while finding no database to go with it, so each app marks
# what is its own rather than inferring it later. MailRepo already
# refuses EdgeCase folders on this basis; the stamp and the checks below
# are the mirror image.
APP_ID = 'edgecase'

# Backup filenames as claimed by reserve_backup_path:
#   full_2026-08-15_143000.zip / incr_.../ pre_restore_...
# The optional trailing group tolerates a future collision suffix.
_BACKUP_FILENAME_RE = re.compile(
    r'^(full|incr|pre_restore)_(\d{4}-\d{2}-\d{2})_(\d{6})(?:_(\d+))?\.zip$')

_TYPE_FROM_PREFIX = {
    'full': 'full',
    'incr': 'incremental',
    'pre_restore': 'pre_restore',
}

RESTORE_STAGING_DIR = DATA_ROOT / '.restore_staging'

DB_ARCNAME = 'data/edgecase.db'
METADATA_ARCNAME = '_backup_metadata.json'

# Written into every zip from 2026-12-28 (METADATA_ARCNAME). Format 2 says
# two things older zips cannot: which backup this one follows, so a missing
# link shows even when the manifest is gone, and that the zip's list of
# practice assets is complete, so a restore may remove assets it lacks.
BACKUP_FORMAT = 2
MANIFEST_FILE = BACKUPS_DIR / 'manifest.json'


def ensure_backup_dir():
    """Create backups directory if it doesn't exist."""
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)


def get_file_hash(filepath):
    """Calculate SHA-256 hash of a file."""
    sha256 = hashlib.sha256()
    with open(filepath, 'rb') as f:
        for chunk in iter(lambda: f.read(8192), b''):
            sha256.update(chunk)
    return sha256.hexdigest()


def resolve_backup_dir(backup):
    """Resolve the directory a manifest backup entry lives in.

    Single source of truth for the fallback: entries without a recorded
    'backup_dir' (legacy manifests) always resolve to BACKUPS_DIR — the
    default location those entries were written to. Never fall back to a
    *current* custom location: looking legacy entries up in the wrong
    folder removes them from the manifest while orphaning the real zip
    (with PHI) on disk (CODE_REVIEW L3).
    """
    return Path(backup.get('backup_dir') or BACKUPS_DIR)


def _checkpoint_db(db):
    """Best-effort WAL checkpoint before zipping the database.

    backup.py cannot open the SQLCipher-encrypted database itself (it has
    no password), so callers pass their live Database handle and we call
    its checkpoint(). When no handle is provided we proceed without a
    checkpoint; any leftover edgecase.db-wal is then included in the
    backup instead (see get_all_backup_files), so committed data is not
    silently lost.
    """
    if db is None:
        return
    try:
        db.checkpoint()
    except Exception as e:
        print(f"Warning: WAL checkpoint before backup failed: {e}")


def _walk_files(folder):
    """Every file under folder, or an OSError if any part cannot be read.

    Path.rglob skips a directory it may not open. The incremental backup
    read that silence as "these files were deleted" and recorded it, so a
    later restore removed good attachments. A folder that is not there is
    simply empty; a folder that cannot be read stops the backup.
    """
    folder = Path(folder)

    def refuse(error):
        if (isinstance(error, FileNotFoundError)
                and Path(error.filename or '') == folder):
            return
        raise error

    found = []
    for directory, _subdirs, names in os.walk(folder, onerror=refuse):
        for name in names:
            path = Path(directory) / name
            try:
                mode = path.stat().st_mode
            except FileNotFoundError:
                continue  # a link to nothing, or removed as we looked
            if stat.S_ISREG(mode):
                found.append(path)
    return sorted(found)


def _practice_assets():
    """The uploaded logo and signature files in assets/."""
    try:
        entries = sorted(ASSETS_DIR.iterdir())
    except FileNotFoundError:
        return []
    return [p for p in entries if is_practice_asset(p) and p.is_file()]


def get_all_backup_files():
    """
    Get list of all files that should be backed up.
    Returns dict: {relative_path: absolute_path}
    """
    files = {}
    
    # Database
    db_path = DATA_DIR / 'edgecase.db'
    if db_path.exists():
        files['data/edgecase.db'] = db_path

    # WAL sidecar: after a checkpoint this normally doesn't exist, but if
    # it does (no db handle available, checkpoint failed or returned busy)
    # it holds committed data not yet merged into edgecase.db — back it up
    # so the restored database isn't missing recent writes (CODE_REVIEW H7).
    wal_path = DATA_DIR / 'edgecase.db-wal'
    if wal_path.exists() and wal_path.stat().st_size:
        files['data/edgecase.db-wal'] = wal_path

    # Security files (salt and secret key - essential for decryption)
    salt_path = DATA_DIR / '.salt'
    if salt_path.exists():
        files['data/.salt'] = salt_path
    
    secret_key_path = DATA_DIR / '.secret_key'
    if secret_key_path.exists():
        files['data/.secret_key'] = secret_key_path

    # Key-info file (Argon2id salt + verification token): essential to derive
    # the v2 raw key. Without it a restored v2 install cannot be opened, just
    # as .salt is essential for v1. Absent on un-migrated (v1) installs.
    keyinfo_path = DATA_DIR / '.keyinfo'
    if keyinfo_path.exists():
        files['data/.keyinfo'] = keyinfo_path

    # Recovery-key acknowledgement flag: contains no secrets, only the fact
    # that a recovery key was issued and never typed back (see
    # migrate_crypto, which likewise treats it as part of key state in its
    # rollback file set). Backed up so a restore reinstates the
    # acknowledgement nag alongside the keyinfo it refers to.
    rk_pending_path = DATA_DIR / '.rk_pending'
    if rk_pending_path.exists():
        files['data/.rk_pending'] = rk_pending_path
    
    # Attachments (all subdirectories)
    for filepath in _walk_files(ATTACHMENTS_DIR):
        if not filepath.name.startswith('.'):
            files[str(filepath.relative_to(DATA_ROOT))] = filepath

    # Assets (logo and signature only — see core.config.is_practice_asset)
    for filepath in _practice_assets():
        files[str(filepath.relative_to(DATA_ROOT))] = filepath
    
    return files


@contextmanager
def _snapshot(db=None):
    """One consistent state of the practice, as {archive name: file to read}.

    The database and key files are copied aside while no other writer can
    commit, and the list of attachments is taken in the same moment. The
    zip and the hashes are both made from what this returns. Before
    2026-12-28 the live database was zipped and then read a second time
    for its hash: a client saved between the two was missing from the zip
    but counted as backed up, so the next backup skipped it as well.

    Attachments are not copied. They are never rewritten in place, and
    each is hashed as it goes into the zip.
    """
    _checkpoint_db(db)
    holding = getattr(db, 'writes_held', None)
    folder = Path(tempfile.mkdtemp(prefix='edgecase_backup_'))
    try:
        with holding() if holding else nullcontext():
            files = get_all_backup_files()
            for arcname, path in list(files.items()):
                if arcname.startswith('data/'):
                    copy = folder / Path(arcname).name
                    shutil.copy2(path, copy)
                    files[arcname] = copy
        yield files
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _zip_and_hash(zf, path, arcname):
    """Add one file to an open zip; return (sha256, size) of what went in."""
    if arcname.startswith('data/'):
        zf.write(path, arcname)      # a private copy: it cannot change
        return get_file_hash(path), Path(path).stat().st_size
    info = zipfile.ZipInfo.from_file(path, arcname, strict_timestamps=False)
    info.compress_type = zf.compression
    digest = hashlib.sha256()
    size = 0
    with open(path, 'rb') as source, zf.open(info, 'w') as target:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
            size += len(chunk)
            target.write(chunk)
    return digest.hexdigest(), size


def _zip_metadata(backup_type, chain_id, sequence=0, previous=None, deleted=()):
    return json.dumps({
        'app': APP_ID, 'format': BACKUP_FORMAT, 'type': backup_type,
        'chain_id': chain_id, 'sequence': sequence, 'previous': previous,
        'deleted_files': list(deleted)})


def read_backup_metadata(path):
    """What a backup zip says about itself, or {} for an older or damaged
    one. Only ever compared with other names; never used as a path."""
    try:
        with zipfile.ZipFile(path) as zf:
            if METADATA_ARCNAME not in zf.namelist():
                return {}
            data = json.loads(zf.read(METADATA_ARCNAME))
    except Exception:
        return {}
    if not isinstance(data, dict) or not isinstance(data.get('format'), int):
        return {}
    return data


def _zip_holds_database(path):
    """True if the zip has a database in it, False if not, None if it
    cannot be read."""
    try:
        with zipfile.ZipFile(path) as zf:
            return any(i.filename == DB_ARCNAME and i.file_size
                       for i in zf.infolist())
    except Exception:
        return None


def get_file_hashes():
    """
    Calculate hashes for all backup files.
    Returns dict: {relative_path: hash}
    """
    files = get_all_backup_files()
    hashes = {}
    for rel_path, abs_path in files.items():
        hashes[rel_path] = get_file_hash(abs_path)
    return hashes


def load_manifest():
    """Load backup manifest from disk."""
    if MANIFEST_FILE.exists():
        try:
            with open(MANIFEST_FILE, 'r') as f:
                return json.load(f)
        except (json.JSONDecodeError, ValueError) as e:
            # Manifest corrupted - backup the bad file and start fresh
            corrupted_path = MANIFEST_FILE.with_suffix('.json.corrupted')
            shutil.copy(MANIFEST_FILE, corrupted_path)
            print(f"Warning: manifest.json was corrupted, backed up to {corrupted_path.name}")
            # Return fresh manifest - existing backup files still exist,
            # they just won't appear in the UI until next full backup
    return {
        'backups': [],
        'last_full_hashes': {},
        'current_chain_id': None,
        'last_backup_check': None
    }


def _atomic_write_text(path, text):
    """Write text to path via temp-file + os.replace (crash-safe)."""
    path = Path(path)
    tmp_path = f'{path}.tmp'
    try:
        with open(tmp_path, 'w') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise


def save_manifest(manifest):
    """Save backup manifest to disk (atomic, crash-safe write).

    Also drops a copy into every directory the manifest's backups live
    in. The canonical manifest sits under DATA_ROOT, so a loss that
    takes the data root takes the index with it — leaving the zips
    intact in iCloud and undiscoverable, because nothing remaining on
    disk knows which zip belongs to which chain. A sidecar makes each
    backup destination a self-describing unit: the folder plus its
    manifest is everything needed to rebuild. Written here rather than
    at each call site so anything mutating the manifest — new backup,
    retention pruning — keeps the copies current without remembering to.

    The manifest is stamped with this application's identity before it
    is written anywhere, so every folder EdgeCase touches says whose it
    is (see APP_ID).

    Sidecar and location-record failures are logged, never raised. A
    backup that succeeded must not be reported as failed because a cloud
    folder was briefly unwritable; the canonical manifest is already
    safely written by then.
    """
    ensure_backup_dir()

    manifest = dict(manifest)
    manifest['app'] = APP_ID

    payload = json.dumps(manifest, indent=2)
    _atomic_write_text(MANIFEST_FILE, payload)
    record_backup_location(BACKUPS_DIR)

    for destination in manifest_destinations(manifest):
        # A destination that no longer exists has lost its zips too;
        # re-creating it would only resurrect an empty folder holding a
        # manifest with nothing to describe (an old install path that
        # still appears in the manifest history, for instance).
        if not destination.is_dir():
            continue
        try:
            kept = _entries_only_this_folder_knows(destination, manifest)
            sidecar = payload if not kept else json.dumps(
                {**manifest, 'backups': kept + list(manifest['backups'])}, indent=2)
            _atomic_write_text(destination / 'manifest.json', sidecar)
            record_backup_location(destination)
        except Exception as e:
            print(f"Warning: could not write manifest sidecar to {destination}: {e}")


def _entries_only_this_folder_knows(folder, manifest):
    """Backups in a folder that our own manifest does not list.

    After the local manifest is lost, the first new backup used to replace
    the folder's catalogue with one naming only itself, and recovery, which
    trusts the catalogue, then showed none of the older backups lying
    beside it. They are carried forward instead, in the folder's copy only:
    our manifest does not adopt them, so pruning never touches them.
    """
    ours = {Path(str(e.get('filename'))).name for e in manifest['backups']}
    try:
        present = {p.name for p in folder.iterdir()
                   if _BACKUP_FILENAME_RE.match(p.name)}
    except OSError:
        return []
    if not present - ours:
        return []
    try:
        with open(folder / 'manifest.json') as f:
            listed = json.load(f)['backups']
        entries = [dict(e) for e in listed
                   if isinstance(e, dict) and isinstance(e.get('filename'), str)
                   and isinstance(e.get('created_at'), str)
                   and isinstance(e.get('chain_id'), str)
                   and e.get('type') in _TYPE_FROM_PREFIX.values()]
    except Exception:
        entries = reconstruct_manifest_entries(folder)
    kept = []
    for entry in entries:
        # A bare name in this folder, whatever the catalogue said (rule 2).
        name = Path(entry['filename']).name
        if name in present and name not in ours:
            ours.add(name)
            kept.append({**entry, 'filename': name, 'backup_dir': str(folder)})
    return kept


def manifest_destinations(manifest):
    """Every distinct directory this manifest's backups actually live in.

    Excludes the canonical location, which save_manifest writes anyway.
    """
    canonical = BACKUPS_DIR.resolve()
    destinations = {}

    for entry in manifest.get('backups', []):
        raw = entry.get('backup_dir')
        if not raw:
            continue
        try:
            resolved = Path(raw).resolve()
        except Exception:
            continue
        if resolved == canonical:
            continue
        destinations[resolved] = True

    return list(destinations)


def _backup_locations_file():
    """Path to the backup-locations record (kept outside DATA_ROOT)."""
    from core.config import get_backup_locations_file
    return get_backup_locations_file()


def get_known_locations():
    """Folders EdgeCase has recorded sending backups to.

    Read on disaster recovery BEFORE any filesystem guesswork. Entries
    whose folder no longer exists are dropped from the result but left
    in the file — an external drive that is merely unplugged should not
    be forgotten.
    """
    path = _backup_locations_file()
    if not path.exists():
        return []

    try:
        with open(path, 'r') as f:
            data = json.load(f)
    except (json.JSONDecodeError, ValueError, OSError) as e:
        print(f"Warning: could not read backup locations file: {e}")
        return []

    locations = []
    for entry in data.get('locations', []):
        raw = entry.get('path')
        if not raw:
            continue
        try:
            if Path(raw).is_dir():
                locations.append(entry)
        except OSError:
            continue

    locations.sort(key=lambda e: e.get('last_written', ''), reverse=True)
    return locations


def record_backup_location(folder):
    """Remember that backups were written here.

    Stored outside DATA_ROOT (see core.config.get_state_dir), because
    the data root is gone in the situation this exists for. This is the
    difference between EdgeCase knowing where its backups are and
    scanning the disk hoping to recognise them.
    """
    folder = Path(folder)
    path = _backup_locations_file()

    try:
        existing = {}
        if path.exists():
            with open(path, 'r') as f:
                data = json.load(f)
            for entry in data.get('locations', []):
                if entry.get('path'):
                    existing[entry['path']] = entry

        existing[str(folder)] = {
            'path': str(folder),
            'last_written': datetime.now().isoformat(),
            'app': APP_ID,
        }

        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(
            path,
            json.dumps({'app': APP_ID, 'locations': list(existing.values())},
                       indent=2))
    except Exception as e:
        # Never fail a backup over bookkeeping.
        print(f"Warning: could not record backup location {folder}: {e}")


_RESERVE_ATTEMPTS = 5


def reserve_backup_path(backup_dir, prefix):
    """Claim a unique backup filename by creating it, and return (path, stamp).

    Names are stamped to the second (`full_2026-09-23_153600.zip`), so two
    backups of the same type in one second used to get the same name, and
    the second zip silently replaced the first while the manifest still
    listed both. The name is now claimed atomically with O_CREAT|O_EXCL; on
    a clash we sleep to the next second and try again, so the name format
    — which restore, retention and manifest reconstruction all parse and
    sort — is unchanged.

    The caller writes its zip over the empty reservation and, on any
    failure, removes it with _discard_reservation. Because the file was
    created here, cleanup can only ever delete the caller's own file —
    never the zip it would have collided with (plain mode 'x' would not
    give that guarantee: FileExistsError is an OSError, and the creation
    paths' OSError cleanup would unlink the existing backup).

    `stamp` is the datetime the name was built from; a full backup derives
    its chain_id from it so the two can never disagree.
    """
    backup_dir = Path(backup_dir)
    for _ in range(_RESERVE_ATTEMPTS):
        stamp = datetime.now()
        path = backup_dir / f"{prefix}_{stamp.strftime('%Y-%m-%d_%H%M%S')}.zip"
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            time.sleep(1.0 - stamp.microsecond / 1_000_000 + 0.001)
            continue
        os.close(fd)
        return path, stamp
    raise ValueError(f"Could not reserve a unique {prefix} backup name in {backup_dir}")


def _discard_reservation(path):
    """Remove a reserved (possibly partially written) backup after a failure."""
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def belongs_to_another_app(folder):
    """True if a folder's catalogue is stamped by another application, whose
    index a backup written here would replace."""
    folder = Path(folder)
    if _same_dir(folder, BACKUPS_DIR):
        return False
    stamp = read_folder_stamp(folder)
    return stamp is not None and stamp.get('app') != APP_ID


def validate_backup_location(backup_dir):
    """
    Validate that backup location is accessible and writable.
    Returns (success, error_message) tuple.
    """
    backup_dir = Path(backup_dir)

    if belongs_to_another_app(backup_dir):
        return False, ("That folder holds another application's backups. "
                       "Choose a different folder for EdgeCase.")

    # Check if it's a cloud folder
    cloud_indicators = ['iCloud', 'CloudDocs', 'Dropbox', 'Google Drive', 'OneDrive', 'CloudStorage']
    is_cloud = any(indicator in str(backup_dir) for indicator in cloud_indicators)
    
    try:
        # Try to create directory
        backup_dir.mkdir(parents=True, exist_ok=True)
        
        # Try to write a test file
        test_file = backup_dir / '.write_test'
        try:
            test_file.write_text('test')
            test_file.unlink()
        except PermissionError:
            if is_cloud:
                return False, "Cannot write to cloud folder. Please check that the cloud service is running and you're signed in."
            return False, "Permission denied. Cannot write to this location."
        except OSError as e:
            if is_cloud:
                return False, f"Cloud folder not accessible. Please check your internet connection and that {backup_dir.parts[-2] if len(backup_dir.parts) > 1 else 'the cloud service'} is online."
            return False, f"Cannot write to backup location: {e}"
        
        return True, None
        
    except PermissionError:
        if is_cloud:
            return False, "Cannot access cloud folder. Please check that the cloud service is running and you're signed in."
        return False, "Permission denied. Cannot access this location."
    except OSError as e:
        if is_cloud:
            return False, "Cloud folder not accessible. Please check your internet connection."
        return False, f"Cannot access backup location: {e}"


def _chain_entries(manifest, chain_id):
    """A chain's manifest entries in order, or [] if it has no full backup."""
    entries = [b for b in manifest['backups']
               if chain_id and b.get('chain_id') == chain_id]
    fulls = [b for b in entries if b['type'] == 'full']
    if not fulls:
        return []
    return fulls[-1:] + sorted((b for b in entries if b['type'] == 'incremental'),
                               key=lambda b: b['created_at'])


def _chain_problems(entries, thorough=False):
    """What stops a chain from being restored to its end; [] if nothing.

    Opening each zip reads only its index, which is enough before adding
    to a chain. `thorough` reads every byte, and is used before deleting
    older backups that this chain is meant to replace.
    """
    if not entries:
        return ['no full backup']
    paths = [resolve_backup_dir(b) / b['filename'] for b in entries]
    if thorough:
        problems = verify_restore_point_files({'files_needed': paths})
    else:
        problems = []
        for path in paths:
            try:
                with zipfile.ZipFile(path) as zf:
                    zf.namelist()
            except Exception as e:
                problems.append(f'{path.name}: {type(e).__name__}')
    if not problems and _zip_holds_database(paths[0]) is False:
        problems.append(f'{paths[0].name}: no database in it')
    return problems


def _needs_full(manifest, target_dir):
    """Must the next backup start a new chain?

    Yes when there is no chain to add to, when the current one is a week
    old or lives in another folder (an incremental there could not be
    restored on its own), or when any file it depends on is missing or
    unreadable. The last was not checked until 2026-12-28: with the full
    backup's file gone, EdgeCase went on adding incrementals that nothing
    could restore, and pruning then took them for the newest good chain.
    """
    if not manifest.get('last_full_hashes'):
        return True
    chain = _chain_entries(manifest, manifest.get('current_chain_id'))
    if not chain:
        return True
    full = chain[0]
    # Calendar days, not hours
    started = datetime.fromisoformat(full['created_at']).date()
    if (datetime.now().date() - started).days >= 7:
        return True
    if _same_dir(target_dir, resolve_backup_dir(full)) is False:
        return True
    problems = _chain_problems(chain)
    if problems:
        print(f"Backup: starting a new full backup, the current chain is "
              f"not complete ({'; '.join(problems)})")
        return True
    return False


@_serialized
def create_backup(backup_dir=None, db=None):
    """
    Create a backup, automatically deciding between full and incremental
    (see _needs_full).

    Args:
        backup_dir: Optional custom backup directory (for cloud folders)
        db: Optional live Database handle, used to checkpoint the WAL
            before zipping and to integrity-check the zipped database

    Returns:
        dict with backup info, or None if no changes (for incremental)
    """
    if _needs_full(load_manifest(), Path(backup_dir) if backup_dir else BACKUPS_DIR):
        return create_full_backup(backup_dir, db=db)
    return create_incremental_backup(backup_dir, db=db)


def _same_dir(a, b):
    """True/False if both paths resolve and can be compared; None if not."""
    try:
        return Path(a).expanduser().resolve() == Path(b).expanduser().resolve()
    except OSError:
        return None


def _checked_location(backup_dir):
    backup_dir = Path(backup_dir) if backup_dir else BACKUPS_DIR
    valid, error = validate_backup_location(backup_dir)
    if not valid:
        raise ValueError(error)
    return backup_dir


def _write_zip(backup_path, files, metadata, db):
    """Fill a reserved zip and check it. Returns ({name: hash}, total size).
    Any failure removes the reservation, which is only ever our own file."""
    hashes = {}
    total_size = 0
    try:
        with zipfile.ZipFile(backup_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            for arcname, path in files.items():
                hashes[arcname], size = _zip_and_hash(zf, path, arcname)
                total_size += size
            zf.writestr(METADATA_ARCNAME, metadata)
    except OSError as e:
        _discard_reservation(backup_path)
        raise ValueError(f"Failed to create backup: {e}")
    except BaseException:
        _discard_reservation(backup_path)
        raise
    # Zip CRCs + DB integrity_check when db provided
    verify_backup(backup_path, db=db)
    return hashes, total_size


@_serialized
def create_full_backup(backup_dir=None, db=None):
    """
    Create a full backup of all data.

    Args:
        backup_dir: Optional custom backup directory (for cloud folders)
        db: Optional live Database handle (WAL checkpoint + DB verification)

    Returns:
        dict with backup info or raises exception
    """
    backup_dir = _checked_location(backup_dir)

    with _snapshot(db) as files:
        if not files:
            raise ValueError("No files to backup")
        backup_path, stamp = reserve_backup_path(backup_dir, 'full')
        # Unique by itself. The name is only reserved within one folder, so
        # two folders backed up in one second shared a chain id, and only
        # one of the two showed as a restore point.
        chain_id = f"{stamp.strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(3)}"
        hashes, total_size = _write_zip(
            backup_path, files, _zip_metadata('full', chain_id), db)

    manifest = load_manifest()
    backup_info = {
        'filename': backup_path.name,
        'type': 'full',
        'chain_id': chain_id,
        'created_at': datetime.now().isoformat(),
        'file_count': len(files),
        'original_size': total_size,
        'backup_size': backup_path.stat().st_size,
        'backup_dir': str(backup_dir)
    }
    manifest['backups'].append(backup_info)
    manifest['last_full_hashes'] = hashes
    manifest['current_chain_id'] = chain_id
    save_manifest(manifest)
    return backup_info


@_serialized
def create_incremental_backup(backup_dir=None, db=None):
    """
    Create an incremental backup (only changed files since last backup).

    Args:
        backup_dir: Optional custom backup directory
        db: Optional live Database handle (WAL checkpoint + DB verification)

    Returns:
        dict with backup info, or None if no changes
    """
    manifest = load_manifest()
    if _needs_full(manifest, Path(backup_dir) if backup_dir else BACKUPS_DIR):
        return create_full_backup(backup_dir, db=db)

    backup_dir = _checked_location(backup_dir)
    previous_hashes = manifest['last_full_hashes']
    chain = _chain_entries(manifest, manifest['current_chain_id'])

    with _snapshot(db) as files:
        current_hashes = {name: get_file_hash(path) for name, path in files.items()}
        changed_files = {name: path for name, path in files.items()
                         if previous_hashes.get(name) != current_hashes[name]}
        deleted_files = [p for p in previous_hashes if p not in current_hashes]

        if DB_ARCNAME in deleted_files:
            raise ValueError("The database file is missing. No backup was made.")
        if not changed_files and not deleted_files:
            return None

        backup_path, _stamp = reserve_backup_path(backup_dir, 'incr')
        metadata = _zip_metadata('incremental', manifest['current_chain_id'],
                                 len(chain), chain[-1]['filename'], deleted_files)
        written, total_size = _write_zip(backup_path, changed_files, metadata, db)

    backup_info = {
        'filename': backup_path.name,
        'type': 'incremental',
        'chain_id': manifest['current_chain_id'],
        'previous': chain[-1]['filename'],
        'created_at': datetime.now().isoformat(),
        'file_count': len(changed_files),
        'deleted_count': len(deleted_files),
        'original_size': total_size,
        'backup_size': backup_path.stat().st_size,
        'backup_dir': str(backup_dir)
    }
    manifest['backups'].append(backup_info)
    # What the zip holds, not what was on disk a moment before it
    manifest['last_full_hashes'] = {**current_hashes, **written}
    save_manifest(manifest)
    return backup_info


def check_backup_file(backup_path, db=None):
    """Raise ValueError if a backup zip is damaged. Never changes it.

    Always checks zip CRCs. When a live Database handle is provided, also
    extracts the zipped edgecase.db to a temp dir and runs SQLCipher's
    PRAGMA integrity_check on it using db.password — zip CRCs only prove
    the zip matches what was written, not that the database copy is sane;
    a torn copy of a live DB passes CRC but fails only at restore time
    (CODE_REVIEW H7). Without a db handle we cannot decrypt the copy, so
    CRC checking is the fallback.
    """
    try:
        with zipfile.ZipFile(backup_path, 'r') as zf:
            bad_file = zf.testzip()
    except zipfile.BadZipFile:
        raise ValueError("Backup file is corrupted")
    if bad_file:
        raise ValueError(f"Backup verification failed: {bad_file} is corrupted")
    if db is not None:
        _verify_zipped_database(backup_path, db)


def verify_backup(backup_path, db=None):
    """Check a backup just written, and discard it if it is no good.

    Only for the code that made the file. Anything looking at an existing
    backup uses check_backup_file: the check before a key rotation used
    this one, and so deleted a damaged backup it had only meant to look at.
    """
    try:
        check_backup_file(backup_path, db)
    except ValueError as e:
        _discard_reservation(Path(backup_path))
        if 'integrity check' in str(e):
            raise ValueError(f"{e} The backup was discarded — please try again.") from e
        raise


def _verify_zipped_database(backup_path, db):
    """Run PRAGMA integrity_check on the database copy inside a backup zip.

    Raises ValueError if the copy is unreadable or fails the integrity
    check. No-op if the zip contains no database
    (e.g. an incremental with only attachment changes).
    """
    db_arcname = 'data/edgecase.db'
    wal_arcname = 'data/edgecase.db-wal'

    with zipfile.ZipFile(backup_path, 'r') as zf:
        names = zf.namelist()
        if db_arcname not in names:
            return  # No database in this backup; nothing to check

        tmp_dir = tempfile.mkdtemp(prefix='edgecase_backup_verify_')
        try:
            extracted_db = zf.extract(db_arcname, tmp_dir)
            if wal_arcname in names:
                # Extract the WAL alongside so SQLite verifies the
                # database with its pending frames replayed
                zf.extract(wal_arcname, tmp_dir)

            result = None
            error = None
            try:
                import sqlcipher3
                conn = sqlcipher3.connect(str(extracted_db), timeout=10.0)
                try:
                    if db.password:
                        # A migrated (v2) install keys SQLCipher with the raw
                        # Argon2id-derived key, exactly as core.database does;
                        # a v1 install keys with the passphrase.
                        from core import encryption_v2
                        if encryption_v2.keyinfo_exists():
                            db_key_hex, _ = encryption_v2.get_keys(db.password)
                            conn.execute(f"PRAGMA key = \"x'{db_key_hex}'\"")
                        else:
                            # Same escaping as core.database.Database.connect
                            escaped = db.password.replace("'", "''")
                            conn.execute(f"PRAGMA key = '{escaped}'")
                    row = conn.execute('PRAGMA integrity_check').fetchone()
                    result = row[0] if row else None
                finally:
                    conn.close()
            except Exception as e:
                error = str(e)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    if error is not None or result is None or str(result).lower() != 'ok':
        # Torn/corrupt database copy — fail loudly
        detail = error if error is not None else (result or 'no result')
        raise ValueError(
            f"Backup verification failed: backed-up database failed "
            f"integrity check ({detail})."
        )


def list_backups():
    """
    List all available backups with details.
    Returns list sorted by date (newest first).
    """
    manifest = load_manifest()
    backups = []
    
    for backup in manifest['backups']:
        # Check if file still exists
        backup_path = resolve_backup_dir(backup) / backup['filename']
        
        if backup_path.exists():
            backups.append({
                'filename': backup['filename'],
                'type': backup['type'],
                'chain_id': backup['chain_id'],
                'created_at': backup['created_at'],
                'file_count': backup['file_count'],
                'backup_size': backup['backup_size'],
                'backup_size_mb': round(backup['backup_size'] / (1024 * 1024), 2),
                'path': str(backup_path)
            })
    
    # Sort by date, newest first
    backups.sort(key=lambda x: x['created_at'], reverse=True)
    return backups


def get_restore_points():
    """
    Get available restore points.
    
    ALL backups are valid restore points:
    - Full backups restore directly
    - Incremental backups restore by applying chain (full + incrementals)
    - Pre-restore backups are also valid restore points
    
    Returns list of restore points with display info.
    """
    manifest = load_manifest()
    return build_restore_points(manifest['backups'])


def build_restore_points(backups, override_dir=None):
    """Build restore points from a list of manifest entries.

    Split out of get_restore_points so the disaster-recovery path can
    reuse it against a manifest found IN a backup folder rather than the
    local one. `override_dir` resolves every entry's file against that
    folder instead of its recorded backup_dir — a recovered folder is
    rarely at the path it was written from (different machine, different
    home directory, iCloud mounted elsewhere).
    """
    def resolve(entry):
        if override_dir is not None:
            # The manifest came from the folder being recovered, so its
            # filenames are that folder's word, not ours: keep only the
            # name, never a path that leads somewhere else.
            return Path(override_dir) / Path(str(entry['filename'])).name
        return resolve_backup_dir(entry) / entry['filename']

    # Group by chain
    chains = {}
    for backup in backups:
        # A manifest entry missing chain_id is malformed (hand-edited, or
        # a foreign/damaged sidecar). Skip it rather than raising — a
        # KeyError here would take down the whole restore screen.
        chain_id = backup.get('chain_id')
        if not chain_id:
            print(f"Warning: skipping manifest entry without chain_id: "
                  f"{backup.get('filename', '?')}")
            continue
        if chain_id not in chains:
            chains[chain_id] = {'full': None, 'incrementals': [], 'pre_restore': []}

        if backup['type'] == 'full':
            chains[chain_id]['full'] = backup
        elif backup['type'] == 'pre_restore':
            # Collect ALL safety backups — they share chain_id
            # 'pre_restore', and a single slot would hide every safety
            # backup but the last one (CODE_REVIEW L2)
            chains[chain_id]['pre_restore'].append(backup)
        else:
            chains[chain_id]['incrementals'].append(backup)

    # Build restore points
    restore_points = []

    for chain_id, chain in chains.items():
        # Handle pre_restore backups (standalone, not part of a chain).
        # Each safety backup is its own restore point; give each a unique
        # chain_id so the UI's chain grouping renders every one of them.
        if chain_id == 'pre_restore':
            for backup in chain['pre_restore']:
                backup_path = resolve(backup)
                # A safety copy without a database (made before there was
                # a practice) keeps files, but there is nothing to restore.
                if backup_path.exists() and _zip_holds_database(backup_path) is not False:
                    # Format date with time
                    created = datetime.fromisoformat(backup['created_at'])
                    display_time = created.strftime('%b %d, %Y at %I:%M %p').replace(' 0', ' ')

                    restore_points.append({
                        'id': f"pre_restore_{backup['filename']}",
                        'filename': backup['filename'],
                        'display_name': f"{display_time} (Safety backup)",
                        'created_at': backup['created_at'],
                        'type': 'pre_restore',
                        'is_safety': True,
                        'chain_id': f"pre_restore_{backup['filename']}",
                        'dependent_count': 0,
                        'files_needed': [str(backup_path)]
                    })
            continue

        if not chain['full']:
            continue  # Skip orphaned incrementals

        # Sort incrementals by date
        chain['incrementals'].sort(key=lambda x: x['created_at'])

        # Count dependents for this chain's full backup
        dependent_count = len(chain['incrementals'])

        # Full backup as restore point
        full_backup = chain['full']
        backup_path = resolve(full_backup)

        # Track the first gap in the chain. A missing zip anywhere in the
        # chain breaks every LATER restore point: prepare_restore would
        # silently apply an incomplete sequence and any file whose only
        # copy lived in the missing zip gets restored from an older
        # version (CODE_REVIEW H4). Points after the gap are flagged
        # 'broken' instead of being offered as restorable.
        missing_file = None if backup_path.exists() else full_backup['filename']

        if backup_path.exists():
            # Format date with time
            created = datetime.fromisoformat(full_backup['created_at'])
            display_time = created.strftime('%b %d, %Y at %I:%M %p').replace(' 0', ' ')

            restore_points.append({
                'id': f"{chain_id}_full",
                'filename': full_backup['filename'],
                'display_name': display_time,
                'created_at': full_backup['created_at'],
                'type': 'full',
                'is_safety': False,
                'chain_id': chain_id,
                'dependent_count': dependent_count,
                'files_needed': [str(backup_path)]
            })

        # Each incremental in the chain is also a restore point
        files_needed = [str(backup_path)]
        last_name = full_backup['filename']
        for i, incr in enumerate(chain['incrementals']):
            incr_path = resolve(incr)

            # Newer backups name the one they follow, so a link missing
            # from the list itself is seen too.
            if incr.get('previous') and incr['previous'] != last_name:
                missing_file = missing_file or str(incr['previous'])
            last_name = incr['filename']

            if not incr_path.exists():
                # Gap in the chain: this zip is gone, so it can't be a
                # restore point itself, and everything after it is broken
                if missing_file is None:
                    missing_file = incr['filename']
                continue

            # Format date with time
            created = datetime.fromisoformat(incr['created_at'])
            display_time = created.strftime('%b %d, %Y at %I:%M %p').replace(' 0', ' ')

            point = {
                'id': f"{chain_id}_incr_{i}",
                'filename': incr['filename'],
                'display_name': display_time,
                'created_at': incr['created_at'],
                'type': 'incremental',
                'is_safety': False,
                'chain_id': chain_id,
                'dependent_count': 0,
            }

            if missing_file is not None:
                # On a broken chain: surface it so the UI can explain why
                # it's unavailable, but expose no files to restore from
                point['broken'] = True
                point['missing_file'] = missing_file
                point['files_needed'] = []
            else:
                files_needed = files_needed + [str(incr_path)]
                point['files_needed'] = files_needed.copy()

            restore_points.append(point)
    
    # Sort by date, newest first
    restore_points.sort(key=lambda x: x['created_at'], reverse=True)

    # Annotate which credentials each point would need (Daybook's fix).
    # The live key-info is read ONCE here rather than per point.
    try:
        from core import encryption_v2
        keyinfo_path = Path(encryption_v2.KEYINFO_FILE)
        current_blob = (keyinfo_path.read_bytes()
                        if keyinfo_path.exists() else None)
    except Exception:
        current_blob = None

    for point in restore_points:
        creds = describe_restore_point_credentials(
            point.get('files_needed', []), current_blob)
        point['credential_status'] = creds['status']
        point['credential_note'] = creds['note']

    return restore_points


@_serialized
def prepare_restore(restore_point_id, db=None):
    """
    Prepare for restore by extracting to staging folder.
    Does NOT replace production files yet.

    Args:
        restore_point_id: ID of the restore point to prepare
        db: Optional live Database handle, passed to the safety backup

    Returns path to staging folder.
    """
    restore_points = get_restore_points()
    point = next((p for p in restore_points if p['id'] == restore_point_id), None)

    if not point:
        raise ValueError(f"Restore point not found: {restore_point_id}")

    if point.get('broken'):
        # Defense in depth: the UI shouldn't offer broken points, but
        # never restore from a chain with a missing link (CODE_REVIEW H4)
        raise ValueError(
            f"Cannot restore this backup: its chain is missing "
            f"'{point.get('missing_file', 'a backup file')}'. "
            f"Choose an earlier restore point."
        )

    return prepare_restore_from_point(point, db=db)


class UnsafeBackupError(ValueError):
    """A backup's own contents name a path outside the restore."""


def _checked_deleted_files(backup_path, zf, names, staging=None):
    """The 'deleted since the previous backup' list of one backup zip, as
    paths inside the staging folder.

    Backups carry no integrity protection, so this list is only as
    trustworthy as everyone who can write to the backup folder. Until
    2026-12-27 each entry was joined to the staging folder and deleted
    unchecked: an absolute path, or one climbing out with "..", deleted a
    file anywhere on the machine (reproduced against the live database
    and a file outside the install). MailRepo's safe_backup_relpath and
    Hermanubis's staging check already guarded this; EdgeCase did not.

    Anything but a list of non-empty relative paths that stay inside the
    staging folder refuses the whole backup: such a list is never written
    by EdgeCase, so the file is damaged or has been altered, and nothing
    else in it deserves trust either.
    """
    if '_backup_metadata.json' not in names:
        return []

    def refuse(why):
        return UnsafeBackupError(
            f"The backup file {Path(backup_path).name} is damaged or has been "
            f"altered ({why}). Nothing was restored. Choose a different "
            f"restore point.")

    try:
        metadata = json.loads(zf.read('_backup_metadata.json'))
    except (ValueError, UnicodeDecodeError) as e:
        raise refuse("its file list cannot be read") from e
    if not isinstance(metadata, dict):
        raise refuse("its file list is not in the expected form")
    listed = metadata.get('deleted_files', [])
    if not isinstance(listed, list):
        raise refuse("its file list is not in the expected form")

    staging = staging or RESTORE_STAGING_DIR
    root = staging.resolve()
    checked = []
    for rel_path in listed:
        if not isinstance(rel_path, str) or not rel_path or '\x00' in rel_path:
            raise refuse("its file list holds something that is not a file path")
        parts = Path(rel_path).parts
        if Path(rel_path).is_absolute() or '..' in parts:
            raise refuse("its file list names a file outside the backup")
        staged_path = (staging / rel_path).resolve()
        if root not in staged_path.parents:
            raise refuse("its file list names a file outside the backup")
        checked.append(staged_path)
    return checked


@_serialized
def prepare_restore_from_point(point, db=None):
    """Stage a restore from an already-resolved restore point.

    Same work as prepare_restore, minus the manifest lookup. The
    disaster-recovery path has its point in hand from a folder scan and
    cannot look it up by id, because the local manifest that ids refer
    to is exactly what is missing.
    """
    # Read every backup's deleted-files list BEFORE touching anything, so
    # a backup that is refused (UnsafeBackupError) stages nothing, clears
    # no earlier staging and makes no safety backup.
    files_needed = [Path(p) for p in point['files_needed']]
    has_database = False
    for index, backup_path in enumerate(files_needed):
        with zipfile.ZipFile(backup_path, 'r') as zf:
            _checked_deleted_files(backup_path, zf, zf.namelist())
        has_database = has_database or bool(_zip_holds_database(backup_path))
        previous = read_backup_metadata(backup_path).get('previous')
        if previous and (index == 0 or files_needed[index - 1].name != previous):
            raise ValueError(
                f"Cannot restore this backup: '{previous}', which it builds "
                f"on, is missing. Choose an earlier restore point.")
    if not has_database:
        raise ValueError("Cannot restore this backup: there is no practice "
                         "database in it. Choose a different restore point.")

    # Create pre-restore backup first (safety net)
    create_pre_restore_backup(db=db)

    # Everything is built beside the staging folder and moved into place
    # only when it is complete, marker included. A failure (a full disk, a
    # crash) leaves any earlier prepared restore as it was, and never half
    # of this one.
    building = _building_dir()
    if building.exists():
        shutil.rmtree(building)
    building.mkdir(parents=True)
    try:
        _replay_chain(files_needed, building)
        staged_db = building / DB_ARCNAME
        if not staged_db.is_file() or not staged_db.stat().st_size:
            raise ValueError("Cannot restore this backup: the practice "
                             "database is missing from it.")
        _atomic_write_text(building / '.restore_marker', json.dumps({
            'restore_point_id': point['id'],
            'prepared_at': datetime.now().isoformat(),
            'point_info': point,
            'complete_inventory': bool(read_backup_metadata(files_needed[-1])),
        }))
        if RESTORE_STAGING_DIR.exists():
            shutil.rmtree(RESTORE_STAGING_DIR)
        os.replace(building, RESTORE_STAGING_DIR)
    except BaseException:
        shutil.rmtree(building, ignore_errors=True)
        raise

    return str(RESTORE_STAGING_DIR)


def _building_dir():
    return RESTORE_STAGING_DIR.with_name(RESTORE_STAGING_DIR.name + '_building')


def _replay_chain(files_needed, staging):
    """Extract a chain in order into a staging folder.

    Deletions are applied PER ZIP, straight after that zip's own extraction
    — not accumulated and applied at the end. Accumulating them loses
    delete-then-recreate: a file deleted in incremental N and recreated in
    N+1 gets extracted correctly by N+1 and then removed by N's stale
    tombstone, so the restore reports success while reconstructing a state
    that never existed. Real for EdgeCase: delete the practice logo, later
    upload a new one at the same `assets/logo.png` path, and the old
    sequence restored a practice with no logo at all. Per-zip ordering is
    unambiguous because a path cannot be both changed and deleted within a
    single backup.
    """
    for backup_path in files_needed:
        with zipfile.ZipFile(backup_path, 'r') as zf:
            names = zf.namelist()
            for name in names:
                if name != METADATA_ARCNAME:
                    zf.extract(name, staging)
            for staged_path in _checked_deleted_files(backup_path, zf, names, staging):
                if staged_path.is_file():
                    staged_path.unlink()


@_serialized
def create_pre_restore_backup(db=None):
    """Create a backup of current state before restore (safety net).

    Returns None when there is no practice to protect. A new installation
    already has its own secret key file; a zip of only that was offered as
    a restore point, and restoring it broke the practice it was used on.

    Args:
        db: Optional live Database handle (WAL checkpoint + DB verification)
    """
    ensure_backup_dir()

    with _snapshot(db) as files:
        if not set(files) - {'data/.secret_key'}:
            return None  # Nothing to back up
        # Reserve only now, after the early return, so we never leave an
        # empty reserved file behind.
        backup_path, _stamp = reserve_backup_path(BACKUPS_DIR, 'pre_restore')
        _write_zip(backup_path, files, _zip_metadata('pre_restore', 'pre_restore'), db)

    # Add to manifest
    manifest = load_manifest()
    manifest['backups'].append({
        'filename': backup_path.name,
        'type': 'pre_restore',
        'chain_id': 'pre_restore',
        'created_at': datetime.now().isoformat(),
        'file_count': len(files),
        'backup_size': backup_path.stat().st_size,
        'backup_dir': str(BACKUPS_DIR)
    })
    save_manifest(manifest)

    return str(backup_path)


def check_restore_pending():
    """The marker of a prepared restore, or None. A marker that cannot be
    read is not a prepared restore, and must not stop EdgeCase starting."""
    marker_path = RESTORE_STAGING_DIR / '.restore_marker'
    try:
        marker = json.loads(marker_path.read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        print(f"Warning: ignoring an unreadable restore marker: {e}")
        return None
    if not isinstance(marker, dict) or not isinstance(marker.get('point_info'), dict):
        print("Warning: ignoring a restore marker that makes no sense")
        return None
    return marker


class RestoreStuckError(RuntimeError):
    """A failed restore could not be undone. The files are safe, but not in
    place, so nothing may open the practice until this is sorted out."""


# Key state is MIRRORED, not merged: a key file absent from the backup is
# removed, so restoring a pre-migration (v1) backup does not leave a stale
# .keyinfo behind that would misroute key derivation at login, and an old
# database never sits under the current key files, which cannot open it.
# .rk_pending is mirrored too: it describes the keyinfo being restored.
# The -wal and -shm sidecars go with the database they belong to: left
# behind, SQLite may replay old frames into the restored file.
_RESTORED_DATA_FILES = ('edgecase.db', 'edgecase.db-wal', 'edgecase.db-shm',
                        '.salt', '.secret_key', '.keyinfo', '.rk_pending')


def _restore_journal():
    return RESTORE_STAGING_DIR.with_name('.restore_journal')


def _previous_dir():
    """Where the live files wait while a restore replaces them."""
    return RESTORE_STAGING_DIR.with_name('.restore_previous')


def _live_items():
    """Everything a restore replaces, as {name: live path}, if present."""
    items = {f'data/{name}': DATA_DIR / name for name in _RESTORED_DATA_FILES}
    items['attachments'] = ATTACHMENTS_DIR
    items.update({f'assets/{p.name}': p for p in _practice_assets()})
    return {name: path for name, path in items.items() if os.path.lexists(path)}


def _live_path(name):
    folder, _, rest = name.partition('/')
    if folder == 'attachments':
        return ATTACHMENTS_DIR
    return (DATA_DIR if folder == 'data' else ASSETS_DIR) / rest


def _remove(path):
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    elif os.path.lexists(path):
        os.unlink(path)


def _flush_to_disk(path):
    """Have the disk hold a copied file before we rely on it."""
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _copy_flushed(source, target):
    shutil.copy2(source, target)
    _flush_to_disk(target)


def _undo_restore(journal):
    """Put the live files back as they were. Safe to repeat: each step
    either has happened or has not."""
    previous = _previous_dir()
    for name in journal['replaces']:
        live, saved = _live_path(name), previous / name
        if os.path.lexists(saved):
            _remove(live)
            live.parent.mkdir(parents=True, exist_ok=True)
            os.replace(saved, live)
        elif name not in journal['had']:
            _remove(live)       # the restore brought it
        # else: it had not been moved yet, so it is where it belongs


def recover_interrupted_restore():
    """Settle a restore that was cut off by a crash or power failure.

    The journal says how far it got. Before the commit the old files go
    back and the restore stays prepared, so startup tries it again; after
    the commit only the tidying is left. Returns True if it did anything.
    """
    journal_path = _restore_journal()
    if not journal_path.exists():
        # Nothing was replaced. A folder left by the very last step, or by
        # a stop before the first, holds nothing that is not also live.
        return False
    try:
        journal = json.loads(journal_path.read_text())
        if journal['state'] == 'committed':
            _tidy_after_restore()
        else:
            _undo_restore(journal)
            journal_path.unlink()
            _remove(_previous_dir())
    except Exception as e:
        raise RestoreStuckError(
            f"An interrupted restore could not be undone: {e}") from e
    return True


def _tidy_after_restore():
    """After the commit. The journal goes last, so a stop here resumes here."""
    _remove(RESTORE_STAGING_DIR)
    _remove(_previous_dir())
    _restore_journal().unlink()


@_serialized
def complete_restore():
    """
    Complete a pending restore by replacing production files.
    Should be called at startup before database is opened.

    All or nothing. The live files are moved aside, not deleted, until
    every restored file is in place; a journal on disk records it, so a
    failure is undone here and a crash is undone at the next start. Either
    way the restore stays prepared. Until 2026-12-28 a copy that failed
    halfway left the old database among newer files and forgot that a
    restore had been under way.

    Consequence for the user: after restoring, log in with the password
    that was in effect WHEN THE BACKUP WAS TAKEN.

    Returns dict with restore info or None if no restore pending.
    """
    recover_interrupted_restore()

    marker = check_restore_pending()
    if not marker:
        return None

    staged_data = RESTORE_STAGING_DIR / 'data'
    if not (staged_data / 'edgecase.db').is_file():
        raise ValueError("The prepared restore has no database in it. "
                         "Cancel it and choose a different restore point.")

    incoming = {f'data/{name}': staged_data / name for name in _RESTORED_DATA_FILES
                if (staged_data / name).is_file()}
    staged_assets = RESTORE_STAGING_DIR / 'assets'
    if staged_assets.is_dir():
        incoming.update({f'assets/{p.name}': p for p in staged_assets.iterdir()
                         if p.is_file() and is_practice_asset(p)})

    live = _live_items()
    if not marker.get('complete_inventory'):
        # Backups made before 2026-12-28 may be missing a logo or signature
        # they should have held (they did miss some, until 2.0.5). Those
        # still here are kept, except where the backup brings its own.
        stems = {Path(n).stem for n in incoming if n.startswith('assets/')}
        live = {n: p for n, p in live.items()
                if not n.startswith('assets/') or n in incoming
                or (Path(n).stem in ('logo', 'signature') and Path(n).stem in stems)}

    previous = _previous_dir()
    _remove(previous)
    journal = {'state': 'replacing', 'had': sorted(live),
               'replaces': sorted({*live, *incoming, 'attachments'})}
    _atomic_write_text(_restore_journal(), json.dumps(journal))
    try:
        for name, path in live.items():
            saved = previous / name
            saved.parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, saved)

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        for name, source in incoming.items():
            target = _live_path(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            _copy_flushed(source, target)

        # Attachments are mirrored, an empty set included: a backup made
        # before the first attachment has no such folder in it.
        staged_attachments = RESTORE_STAGING_DIR / 'attachments'
        if staged_attachments.is_dir():
            shutil.copytree(staged_attachments, ATTACHMENTS_DIR,
                            copy_function=_copy_flushed)
        elif 'attachments' in live:
            ATTACHMENTS_DIR.mkdir(parents=True)

        # Mark the restore UNVERIFIED until someone proves they can open it.
        # From this moment the data on disk is data nobody has vouched for:
        # if the backup's password turns out to be lost, the login screen is
        # a wall and — without this marker — the recovery routes are dead
        # too, because a database now exists. The marker keeps the recovery
        # door open (see auth's _recovery_gate_json) so the user can go back
        # and restore a DIFFERENT backup, including the pre-restore safety
        # backup. The first successful login deletes it, which is also what
        # closes the door — so a running practice, which by definition has
        # logged in since its last restore, is never exposed by it.
        set_restore_unverified()

        _atomic_write_text(_restore_journal(),
                           json.dumps({**journal, 'state': 'committed'}))
    except BaseException as failure:
        try:
            _undo_restore(journal)
            _restore_journal().unlink()
            _remove(previous)
        except Exception as e:
            raise RestoreStuckError(
                f"The restore failed ({failure}) and could not be undone: {e}") from e
        raise

    try:
        _tidy_after_restore()
    except OSError as e:
        print(f"Warning: restore finished, but tidying up did not: {e}")

    return {
        'restored_at': datetime.now().isoformat(),
        'restore_point': marker.get('restore_point_id'),
        'original_date': marker['point_info'].get('created_at') or '',
        # Carried from the point the user chose (Daybook's fix): the
        # login screen after the restart is the one place that can say
        # which password the restored practice wants — without it, a
        # perfectly correct restore is indistinguishable from a rejected
        # password. .get() because markers staged by older builds carry
        # no note.
        'credential_note': marker['point_info'].get('credential_note', ''),
    }


def _restore_unverified_marker():
    """Path of the unverified-restore marker. In DATA_DIR beside the key
    files it describes; NOT in get_all_backup_files, so it never rides
    into a backup."""
    return DATA_DIR / '.restore_unverified'


def set_restore_unverified():
    """Record that the data on disk came from a restore no one has
    opened yet. Failure is logged, never raised — refusing to finish a
    restore over a bookkeeping file would be worse than the gap."""
    try:
        marker = _restore_unverified_marker()
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps({
            'restored_at': datetime.now().isoformat(),
        }))
    except Exception as e:
        print(f"Warning: could not write restore-unverified marker: {e}")


def restore_unverified():
    """True if the last restore has not yet been opened successfully."""
    try:
        return _restore_unverified_marker().exists()
    except OSError:
        return False


def clear_restore_unverified():
    """A successful login vouches for the restored data; the recovery
    door closes behind it."""
    try:
        _restore_unverified_marker().unlink(missing_ok=True)
    except OSError as e:
        print(f"Warning: could not clear restore-unverified marker: {e}")


@_serialized
def cancel_restore():
    """Cancel a pending restore (remove staging folder)."""
    _remove(_building_dir())
    if RESTORE_STAGING_DIR.exists():
        # The marker first: with it gone nothing is pending, even if the
        # rest cannot be removed.
        (RESTORE_STAGING_DIR / '.restore_marker').unlink(missing_ok=True)
        shutil.rmtree(RESTORE_STAGING_DIR)
        return True
    return False


def _remove_backup_file(path):
    """Delete a backup zip, and only a backup zip. True if a file was removed.

    Pruning and the delete button act on paths a manifest entry names. An
    entry is a claim, not evidence: a damaged or altered manifest must not
    be able to point either of them at some other file, so nothing is
    deleted unless it is named like an EdgeCase backup
    (docs/Backup_Rules.md, rule 3).
    """
    path = Path(path)
    if not _BACKUP_FILENAME_RE.match(path.name):
        print(f"Warning: not deleting {path.name!r}: not a backup file name")
        return False
    if path.exists():
        path.unlink()
        return True
    return False


@_serialized
def delete_backup(backup_filename):
    """
    Delete a specific backup.
    
    Protection rules:
    - Full backups: Can delete if a newer full backup exists (cascades to its incrementals)
    - Full backups: Cannot delete if it's the only/newest full backup with incrementals
    - Incrementals: Cannot delete if later incrementals in the same chain depend on it
    
    Args:
        backup_filename: The filename of the backup to delete
    
    Returns:
        dict with success status and any warnings
    
    Raises:
        ValueError: If backup not found or deletion would break restore chain
    """
    manifest = load_manifest()
    
    # Find the backup
    backup = next((b for b in manifest['backups'] if b['filename'] == backup_filename), None)
    if not backup:
        raise ValueError("Backup not found")
    
    backup_path = resolve_backup_dir(backup) / backup_filename
    
    warnings = []
    
    # Check if it's a safety backup
    if backup['type'] == 'pre_restore':
        warnings.append("This is a safety backup created before a restore operation.")
    
    # Check if deleting a full backup
    if backup['type'] == 'full':
        chain_id = backup['chain_id']
        backup_date = backup['created_at']
        
        # Find incrementals in this chain
        incrementals_in_chain = [b for b in manifest['backups'] 
                                  if b['chain_id'] == chain_id and b['type'] == 'incremental']
        
        if incrementals_in_chain:
            # Check if there's a newer full backup
            newer_full_exists = any(
                b for b in manifest['backups'] 
                if b['type'] == 'full' and b['created_at'] > backup_date
            )
            
            if not newer_full_exists:
                raise ValueError(f"Cannot delete: {len(incrementals_in_chain)} backup(s) depend on this, and no newer full backup exists.")
            
            # Newer full exists - cascade delete the incrementals
            for incr in incrementals_in_chain:
                incr_path = resolve_backup_dir(incr) / incr['filename']
                _remove_backup_file(incr_path)
                manifest['backups'].remove(incr)
            warnings.append(f"Also deleted {len(incrementals_in_chain)} dependent incremental backup(s).")
    
    # Check if deleting an incremental would break later incrementals
    if backup['type'] == 'incremental':
        chain_id = backup['chain_id']
        backup_date = backup['created_at']
        
        # Find incrementals in the same chain that are newer
        later_incrementals = [b for b in manifest['backups'] 
                              if b['chain_id'] == chain_id 
                              and b['type'] == 'incremental'
                              and b['created_at'] > backup_date]
        
        if later_incrementals:
            raise ValueError(f"Cannot delete: {len(later_incrementals)} later backup(s) depend on this. Delete them first.")
    
    # Delete the file
    _remove_backup_file(backup_path)
    
    # Remove from manifest
    manifest['backups'].remove(backup)
    if backup['chain_id'] == manifest.get('current_chain_id'):
        # The hashes describe the state this backup held. Compared with
        # them, the next incremental would leave out what only it had.
        manifest['last_full_hashes'] = {}
    save_manifest(manifest)
    
    return {
        'success': True,
        'warnings': warnings
    }


@_serialized
def cleanup_old_backups(retention, custom_location=None):
    """
    Delete backups older than the retention period.
    
    Retention periods:
    - '1_month': 30 days
    - '6_months': 180 days  
    - '1_year': 365 days
    - 'forever': no deletion
    
    Rules:
    - Always keep at least one valid restore point
    - Delete entire chains when their newest incremental exceeds retention
    - Only delete if a newer chain exists
    
    Args:
        retention: The retention period setting
        custom_location: Unused (kept for call-site compatibility). Each
            backup's directory comes from its own manifest entry via
            resolve_backup_dir(); falling back to a custom location for
            legacy entries deleted manifest records while orphaning the
            actual zips in BACKUPS_DIR (CODE_REVIEW L3).
    """
    if retention == 'forever':
        return
    
    # Convert retention to days
    retention_days = {
        '1_month': 30,
        '6_months': 180,
        '1_year': 365
    }.get(retention)
    
    if not retention_days:
        return
    
    manifest = load_manifest()

    cutoff_date = (datetime.now() - timedelta(days=retention_days)).isoformat()
    
    # Group backups by chain
    chains = {}
    safety_backups = []  # Track safety backups separately
    for backup in manifest['backups']:
        if backup['type'] == 'pre_restore':
            safety_backups.append(backup)  # Collect for separate cleanup
            continue
        chain_id = backup.get('chain_id')
        if chain_id:
            if chain_id not in chains:
                chains[chain_id] = {'full': None, 'incrementals': []}
            if backup['type'] == 'full':
                chains[chain_id]['full'] = backup
            else:
                chains[chain_id]['incrementals'].append(backup)
    
    listed = len(manifest['backups'])
    try:
        _prune_chains(manifest, chains, cutoff_date)
        _prune_safety_backups(manifest, chains, safety_backups, cutoff_date)
    finally:
        # Even if a file could not be removed, the ones that were are gone
        if len(manifest['backups']) != listed:
            save_manifest(manifest)


def _newest_usable_chain(chains):
    """The id of the newest chain that restores to its end, or None. Every
    byte is read: this decides what may be deleted."""
    for chain_id in sorted((c for c in chains if chains[c]['full']),
                           key=lambda c: chains[c]['full']['created_at'], reverse=True):
        chain = chains[chain_id]
        if not _chain_problems([chain['full'], *chain['incrementals']], thorough=True):
            return chain_id
    return None


def _forget(manifest, backup):
    _remove_backup_file(resolve_backup_dir(backup) / backup['filename'])
    if backup in manifest['backups']:
        manifest['backups'].remove(backup)


def _prune_safety_backups(manifest, chains, safety_backups, cutoff_date):
    expired = [b for b in safety_backups if b['created_at'] < cutoff_date]
    # A safety backup is the way back from a restore, so none goes while a
    # restore is waiting or has not been opened yet, nor unless there is an
    # ordinary backup that works.
    if (not expired or check_restore_pending() or restore_unverified()
            or _newest_usable_chain(chains) is None):
        return
    for backup in expired:
        _forget(manifest, backup)
    print(f"Retention cleanup: Deleted {len(expired)} old safety backup(s)")


def _prune_chains(manifest, chains, cutoff_date):
    # Sort chains by the full backup date (oldest first)
    sorted_chain_ids = sorted(chains.keys(), 
                              key=lambda cid: chains[cid]['full']['created_at'] if chains[cid]['full'] else '')
    
    expired = []
    for chain_id in sorted_chain_ids[:-1]:
        chain = chains[chain_id]
        if not chain['full']:
            continue
        # A chain goes only when the newest backup in it is past retention
        if max(b['created_at'] for b in [chain['full'], *chain['incrementals']]) < cutoff_date:
            expired.append(chain_id)
    if not expired:
        return

    # ... and only when a newer chain is known to work. "Newest" alone was
    # not enough: a newest chain whose full backup had gone missing let the
    # last good one be deleted.
    keep_from = _newest_usable_chain(chains)
    if keep_from is None:
        print("Retention cleanup: no newer backup could be verified, "
              "so nothing was deleted")
        return
    kept_at = sorted_chain_ids.index(keep_from)
    expired = [c for c in expired if sorted_chain_ids.index(c) < kept_at]

    for chain_id in expired:
        for backup in [*chains[chain_id]['incrementals'], chains[chain_id]['full']]:
            _forget(manifest, backup)
    if expired:
        print(f"Retention cleanup: Deleted {len(expired)} old backup chain(s)")


def prune_after_backup(retention, location=None):
    """Apply the retention setting after a new backup; return None, or what
    went wrong.

    Every path that makes a backup calls this. Until 2026-11-29 only Back
    Up Now pruned: the automatic backup at logout, timeout and exit never
    did, so old backups were kept indefinitely whatever the setting said.
    Never raises: the backup it follows has already succeeded, and the
    post-backup command still has to run.
    """
    if not retention or retention == 'forever':
        return None
    try:
        cleanup_old_backups(retention, location)
    except Exception as e:
        print(f"Retention cleanup failed: {e}")
        return str(e)
    return None


def check_backup_needed(frequency='daily'):
    """
    Check if an automatic backup should run.
    
    Uses CALENDAR DATE comparison against last check date, not hours:
    - 'daily': check if last check was on a different calendar date
    - 'weekly': check if last check was 7+ calendar days ago
    
    This prevents repeated backup attempts when there are no changes -
    we track when we last checked, not when we last created a backup.
    
    Args:
        frequency: 'startup', 'daily', 'weekly', or 'manual'
    
    Returns:
        True if backup should run, False otherwise
    """
    if frequency == 'manual':
        return False
    
    manifest = load_manifest()
    backups = manifest['backups']
    
    if not backups:
        return True  # No backups exist
    
    # Find most recent backup
    all_backups = [b for b in backups if b['type'] in ('full', 'incremental')]
    
    if not all_backups:
        return True
    
    if frequency in ('startup', 'session'):
        # Always backup on logout ('startup' is the legacy value for 'session')
        return True

    now = datetime.now()
    today = now.date()
    
    # Use last_backup_check if available, otherwise fall back to last backup date
    last_check = manifest.get('last_backup_check')
    if last_check:
        last_date = datetime.fromisoformat(last_check).date()
    else:
        # Legacy: no check recorded, use last backup date
        last_any = max(all_backups, key=lambda x: x['created_at'])
        last_date = datetime.fromisoformat(last_any['created_at']).date()
    
    # Use calendar date comparison
    if frequency == 'daily' and today > last_date:
        return True
    elif frequency == 'weekly' and (today - last_date).days >= 7:
        return True
    
    return False


@_serialized
def record_backup_check():
    """
    Record that we checked for backup today.
    Called after backup attempt (whether successful or no changes).
    """
    manifest = load_manifest()
    manifest['last_backup_check'] = datetime.now().isoformat()
    save_manifest(manifest)


@_serialized
def record_backup_error(message):
    """Remember that an automatic backup failed.

    The automatic backup runs as the session ends (logout, timeout, window
    close), so there is no page left to show a failure on, and until
    2026-11-11 the only trace was a line on a console the desktop app does
    not have. The failure is kept in the manifest and shown at the next
    login; a successful backup clears it.
    """
    manifest = load_manifest()
    manifest['last_backup_error'] = {
        'message': str(message), 'at': datetime.now().isoformat()}
    save_manifest(manifest)


def run_post_backup_command(command, timeout=300):
    """Run the post-backup command; return None, or what went wrong.

    Until 2026-11-28 the command's exit status was never looked at: an
    rsync that died with "error (code 255)" was followed by "Post-backup
    command completed". The result is a short phrase for a message, e.g.
    "exit code 255".
    """
    import shlex
    import subprocess
    try:
        completed = subprocess.run(shlex.split(command), timeout=timeout)
    except subprocess.TimeoutExpired:
        minutes = timeout / 60
        return f"did not finish within {minutes:g} minute{'' if minutes == 1 else 's'}"
    except Exception as e:
        return f"could not be run: {e}"
    if completed.returncode < 0:
        return f"stopped by signal {-completed.returncode}"
    if completed.returncode != 0:
        return f"exit code {completed.returncode}"
    return None


def _command_failure_message(failure):
    return (f"The backup was made, but the post-backup command failed "
            f"({failure}). It will be tried again at the end of your "
            f"next session")


@_serialized
def record_post_backup_failure(failure):
    """Remember that the backup was made but the post-backup command failed.

    Shown at the next login like a failed automatic backup, and marked so
    the command is run again at the next session end even when there is
    nothing new to back up: whatever it does (usually an off-site copy) is
    still owed.
    """
    manifest = load_manifest()
    manifest['post_backup_pending'] = True
    manifest['last_backup_error'] = {
        'message': _command_failure_message(failure),
        'at': datetime.now().isoformat(),
        'post_command': True}
    save_manifest(manifest)


@_serialized
def set_post_backup_pending(pending):
    """Note that the post-backup command is owed, or no longer is. Kept
    apart from the warning text, which other failures replace."""
    manifest = load_manifest()
    if bool(manifest.get('post_backup_pending')) != pending:
        manifest['post_backup_pending'] = pending
        save_manifest(manifest)


def follow_up_backup(result, retention='forever', command='', location=None,
                     checked=True):
    """Everything that comes after a backup, the same for Back Up Now and
    the automatic backup (docs/Backup_Rules.md, section B).

    `result` is what create_backup returned: None when there was nothing
    new, in which case only a command still owed from last time is run.
    `checked` is False when no backup was due, so an earlier warning about
    one still stands.
    Never raises, and no step stops the next. Returns the problems as
    {'prune': text or None, 'command': text or None, 'command_ran': bool};
    they are also kept for the next login.
    """
    def guarded(what, step, *args):
        try:
            return step(*args)
        except Exception as e:
            print(f"Warning: {what}: {e}")
            return None

    pruning = prune_after_backup(retention, location) if result else None

    owed = post_backup_retry_pending()
    failure = None
    ran = bool(command and (result or owed))
    if ran:
        # Owed until it has succeeded, so quitting halfway is not forgotten
        guarded('could not note the post-backup command', set_post_backup_pending, True)
        failure = guarded('post-backup command', run_post_backup_command, command)
        if not failure:
            guarded('could not clear the post-backup note', set_post_backup_pending, False)
    elif owed and not command:
        guarded('could not clear the post-backup note', set_post_backup_pending, False)

    messages = []
    if pruning:
        messages.append(f"The backup was made, but old backups could not be "
                        f"pruned: {pruning}")
    if failure:
        messages.append(_command_failure_message(failure))
    guarded('could not record what happened after the backup',
            _record_follow_up, checked, messages, bool(failure))
    return {'prune': pruning, 'command': failure, 'command_ran': ran}


@_serialized
def _record_follow_up(checked, messages, command_failed):
    manifest = load_manifest()
    error = manifest.get('last_backup_error')
    if messages:
        manifest['last_backup_error'] = {
            'message': '. '.join(messages), 'at': datetime.now().isoformat(),
            'post_command': command_failed, 'after_backup': True}
    elif not error:
        return
    elif checked or error.get('post_command'):
        manifest['last_backup_error'] = None
    else:
        return
    save_manifest(manifest)


def post_backup_retry_pending():
    """True when the last post-backup command failed and has not since succeeded."""
    try:
        manifest = load_manifest()
    except Exception:
        return False
    if 'post_backup_pending' in manifest:
        return bool(manifest['post_backup_pending'])
    # Written by 2.0.5 and earlier builds of main
    error = manifest.get('last_backup_error')
    return bool(error and error.get('post_command'))


@_serialized
def clear_backup_error():
    manifest = load_manifest()
    if manifest.get('last_backup_error'):
        manifest['last_backup_error'] = None
        save_manifest(manifest)


def get_backup_error():
    """The pending automatic-backup failure as a sentence, or None."""
    try:
        error = load_manifest().get('last_backup_error')
    except Exception:
        return None
    if not error:
        return None
    when = (error.get('at') or '')[:16].replace('T', ' at ')
    if error.get('post_command') or error.get('after_backup'):
        return f"{error.get('message')} ({when})"
    return f"{error.get('message')} (automatic backup of {when})"


def get_backup_status():
    """
    Get current backup status for display.
    Uses CALENDAR DATE for "Today" comparison, not hours.
    
    Returns dict with status info.
    """
    manifest = load_manifest()
    backups = [b for b in manifest['backups'] if b['type'] in ('full', 'incremental')]
    
    if not backups:
        return {
            'has_backups': False,
            'last_backup': None,
            'last_backup_display': 'Never',
            'backup_count': 0
        }
    
    last = max(backups, key=lambda x: x['created_at'])
    last_datetime = datetime.fromisoformat(last['created_at'])
    last_date = last_datetime.date()
    
    # Format for display using CALENDAR DATE comparison
    now = datetime.now()
    today = now.date()
    yesterday = today - timedelta(days=1)
    
    time_str = last_datetime.strftime('%I:%M %p').lstrip('0')
    
    if last_date == today:
        # Actually today
        diff_seconds = (now - last_datetime).total_seconds()
        if diff_seconds < 60:
            display = "Just now"
        elif diff_seconds < 3600:
            minutes = int(diff_seconds // 60)
            display = f"{minutes} minute{'s' if minutes != 1 else ''} ago"
        else:
            display = f"Today at {time_str}"
    elif last_date == yesterday:
        display = f"Yesterday at {time_str}"
    else:
        days_ago = (today - last_date).days
        if days_ago < 7:
            display = f"{days_ago} days ago"
        else:
            display = last_datetime.strftime('%B %d, %Y')
    
    return {
        'has_backups': True,
        'last_backup': last['created_at'],
        'last_backup_display': display,
        'last_backup_type': last['type'],
        'backup_count': len(backups)
    }


def detect_cloud_folders():
    """
    Detect available cloud sync folders.
    Returns list of {name, path} dicts.
    """
    home = Path.home()
    cloud_folders = []
    
    # iCloud Drive
    icloud = home / 'Library' / 'Mobile Documents' / 'com~apple~CloudDocs'
    if icloud.exists():
        cloud_folders.append({
            'name': 'iCloud Drive',
            'path': str(icloud / 'EdgeCase Backups')
        })
    
    # Dropbox
    dropbox = home / 'Dropbox'
    if dropbox.exists():
        cloud_folders.append({
            'name': 'Dropbox',
            'path': str(dropbox / 'Apps' / 'EdgeCase Backups')
        })
    
    # Google Drive (new location)
    google_drive_new = home / 'Library' / 'CloudStorage'
    if google_drive_new.exists():
        for folder in google_drive_new.iterdir():
            if folder.name.startswith('GoogleDrive'):
                cloud_folders.append({
                    'name': 'Google Drive',
                    'path': str(folder / 'My Drive' / 'EdgeCase Backups')
                })
                break
    
    # Google Drive (old location)
    google_drive_old = home / 'Google Drive'
    if google_drive_old.exists() and not any(c['name'] == 'Google Drive' for c in cloud_folders):
        cloud_folders.append({
            'name': 'Google Drive',
            'path': str(google_drive_old / 'EdgeCase Backups')
        })
    
    # OneDrive
    onedrive = home / 'OneDrive'
    if onedrive.exists():
        cloud_folders.append({
            'name': 'OneDrive',
            'path': str(onedrive / 'EdgeCase Backups')
        })
    
    return cloud_folders


# ============================================================================
# DISASTER RECOVERY
#
# Everything below exists for one situation: the database (and possibly
# the whole data root) is gone, so the local manifest, the settings, and
# the login itself are gone with it. These functions find backups from
# nothing but a folder on disk — the record of known locations first,
# EdgeCase's own default folder second, a user-chosen folder last —
# and stage a restore that complete_restore() finishes at next startup.
# ============================================================================


def read_folder_stamp(folder):
    """Read the application stamp from a backup folder's sidecar, or None."""
    sidecar = Path(folder) / 'manifest.json'
    if not sidecar.exists():
        return None
    try:
        with open(sidecar, 'r') as f:
            manifest = json.load(f)
    except (json.JSONDecodeError, ValueError, OSError):
        return None

    if not isinstance(manifest, dict) or 'app' not in manifest:
        return None
    return manifest


def _looks_like_backup_folder(names):
    """True if this directory's file names look like a backup set
    (EdgeCase's or a sibling application's — the two are identical by
    name)."""
    if 'manifest.json' in names:
        return True
    return any(_BACKUP_FILENAME_RE.match(name) for name in names)


def folder_holds_edgecase_backups(folder):
    """Confirm a folder holds THIS application's backups.

    Checked in order of authority:

    1. The stamp in the sidecar manifest. save_manifest marks every
       folder EdgeCase writes to, so its own backups identify
       themselves.
    2. Failing that, the contents of a full backup. Folders written
       before stamping existed carry no marker, and refusing those
       would make recovery useless to the person who has been backing
       up diligently all along — exactly the person it is for.

    The fallback stays narrow: the database filename inside a full zip
    is the only thing that separates an EdgeCase backup from a MailRepo
    one (see APP_ID). Restoring a MailRepo backup here would overwrite
    key material while providing no database.
    """
    folder = Path(folder)

    stamp = read_folder_stamp(folder)
    if stamp is not None:
        return stamp.get('app') == APP_ID

    try:
        candidates = sorted(
            (p for p in folder.iterdir()
             if p.is_file() and p.name.startswith('full_')),
            reverse=True,
        )
    except OSError:
        return False

    for candidate in candidates[:3]:
        try:
            with zipfile.ZipFile(candidate, 'r') as zf:
                names = zf.namelist()
        except Exception:
            continue

        if any(name.endswith('data/edgecase.db') or name == 'edgecase.db'
               for name in names):
            return True

        # A readable full backup that is definitively something else.
        # Stop rather than hoping an older one disagrees.
        return False

    return False


def reconstruct_manifest_entries(folder):
    """Rebuild manifest entries from the zips in a folder, by filename.

    The last resort, for when a backup folder survived but its manifest
    did not. Backup filenames carry type and a sortable timestamp, and
    the writer only ever appends to the newest chain, so the structure
    is recoverable: each `full_` opens a chain, every `incr_` after it
    joins that chain, and `pre_restore_` files stand alone.

    This is inference, not a record. It is wrong if two machines wrote
    to one folder, since their chains would interleave by time and get
    stitched into one. Entries are marked `reconstructed` so the caller
    can say so plainly rather than presenting a guess as a fact.
    """
    folder = Path(folder)
    entries = []
    full_chains = {}

    try:
        names = [p.name for p in folder.iterdir() if p.is_file()]
    except OSError as e:
        print(f"Warning: could not read backup folder {folder}: {e}")
        return entries

    # Parse first, then sort CHRONOLOGICALLY. Sorting the filenames
    # directly does not work: the type prefix leads, so every "full_"
    # sorts ahead of every "incr_" regardless of date, and a folder
    # holding two chains gets stitched into one with all the fulls at
    # the front. Timestamp order is the whole basis for inferring which
    # full an incremental belongs to.
    parsed = []
    for name in names:
        match = _BACKUP_FILENAME_RE.match(name)
        if not match:
            continue

        prefix, date_part, time_part, suffix = match.groups()
        try:
            created = datetime.strptime(
                f"{date_part} {time_part}", '%Y-%m-%d %H%M%S')
        except ValueError:
            continue

        parsed.append((created, suffix or '', name, _TYPE_FROM_PREFIX[prefix]))

    parsed.sort(key=lambda item: (item[0], item[1], item[2]))

    current_chain = None

    for created, _suffix, name, backup_type in parsed:
        # Backups from 2026-12-28 on say which chain they belong to and
        # which backup they follow; for older ones the dates are all there is.
        said = read_backup_metadata(folder / name) if backup_type != 'pre_restore' else {}
        previous = said.get('previous')

        if backup_type == 'pre_restore':
            # EdgeCase's own manifests give every safety backup the
            # literal chain_id 'pre_restore' (see create_pre_restore_backup),
            # and build_restore_points keys its standalone handling on
            # exactly that value. Reconstruction must match the writer.
            chain_id = 'pre_restore'
        elif backup_type == 'full':
            current_chain = str(said.get('chain_id')
                                or created.strftime('%Y%m%d_%H%M%S'))
            chain_id = current_chain
            full_chains[current_chain] = name
        elif said.get('chain_id'):
            chain_id = str(said['chain_id'])
            if chain_id not in full_chains:
                continue  # its full backup is not here
        else:
            if current_chain is None:
                # Incremental with no preceding full: an orphan. Kept out
                # rather than invented a chain for — build_restore_points
                # drops orphaned incrementals anyway.
                continue
            chain_id = current_chain

        size = 0
        try:
            size = (folder / name).stat().st_size
        except OSError:
            pass

        entries.append({
            'filename': name,
            'type': backup_type,
            'chain_id': chain_id,
            'created_at': created.isoformat(),
            'backup_size': size,
            'backup_dir': str(folder),
            'reconstructed': True,
        })
        if isinstance(previous, str):
            entries[-1]['previous'] = previous

    return entries


def discover_restore_points_in(folder):
    """Find restore points in a folder that is not the local backups dir.

    The recovery entry point: the user knows where their backups are,
    and nothing on this machine does. Prefers the manifest sidecar
    written alongside the zips; falls back to filename reconstruction
    when there isn't one.

    Returns (points, source) where source is "manifest", "reconstructed",
    or "empty" — the caller needs to tell the user which, because a
    reconstructed chain deserves a second look at the dates before
    anyone overwrites anything with it.
    """
    folder = Path(folder)

    if not folder.is_dir():
        raise ValueError(f"Not a folder: {folder}")

    # Refuse another application's backups outright. MailRepo's are
    # byte-for-byte plausible here — same filenames, same key-file paths
    # — and restoring one would overwrite this install's key files while
    # finding no database to go with them. Checked on the manual path as
    # well as the search path, or the folder picker becomes the hole the
    # search was careful to close.
    if not folder_holds_edgecase_backups(folder):
        try:
            names = {p.name for p in folder.iterdir() if p.is_file()}
        except OSError:
            names = set()
        if _looks_like_backup_folder(names):
            raise ValueError(
                "That folder holds backups from a different application, "
                "not EdgeCase.")
        return [], 'empty'

    sidecar = folder / 'manifest.json'
    if sidecar.exists():
        try:
            with open(sidecar, 'r') as f:
                manifest = json.load(f)
            points = build_restore_points(
                manifest.get('backups', []), override_dir=folder)
            if points:
                return points, 'manifest'
            # A sidecar listing nothing that is actually present is worse
            # than no sidecar — fall through and look at real files.
            print(f"Warning: manifest in {folder} matched no files on disk; "
                  f"reconstructing")
        except Exception as e:
            # Deliberately broad. The sidecar is the folder's word, not
            # ours (docs/Backup_Rules.md, rule 2): whatever is wrong with
            # it — unreadable, the wrong shape, entries that are not
            # entries — the zips beside it are still there, and recovery
            # must not be stopped by the one file nothing depends on.
            print(f"Warning: could not use manifest in {folder}: "
                  f"{type(e).__name__}: {e}")

    entries = reconstruct_manifest_entries(folder)
    if not entries:
        return [], 'empty'

    points = build_restore_points(entries, override_dir=folder)
    for point in points:
        point['reconstructed'] = True

    return points, ('reconstructed' if points else 'empty')


def verify_restore_point_files(restore_point):
    """Verify every file a restore point depends on is actually usable.

    A manifest entry is a claim, not evidence. This opens each file in
    the chain, which is what proves the claim:

      - exists() catches a deleted or moved backup
      - a zero size catches a truncated write
      - opening the zip forces cloud-storage materialization, so an
        iCloud-evicted placeholder fails here instead of at restore time
      - testzip() catches silent corruption

    Returns a list of human-readable problems. Empty list means the
    whole chain is verified good.
    """
    problems = []

    for path_str in restore_point.get('files_needed', []):
        path = Path(path_str)
        name = path.name

        if not path.exists():
            problems.append(f"{name}: missing from disk")
            continue

        try:
            size = path.stat().st_size
        except OSError as e:
            problems.append(f"{name}: cannot stat ({e})")
            continue

        if size == 0:
            problems.append(f"{name}: zero bytes")
            continue

        try:
            with zipfile.ZipFile(path, 'r') as zf:
                bad_file = zf.testzip()
        except zipfile.BadZipFile:
            problems.append(f"{name}: not a readable zip (corrupt or truncated)")
            continue
        except OSError as e:
            # Cloud-evicted files and permission failures land here.
            problems.append(f"{name}: unreadable ({e})")
            continue

        if bad_file:
            problems.append(f"{name}: fails integrity check ({bad_file})")

    return problems


# ----------------------------------------------------------------------------
# Which credentials will open a restore point (Daybook's fix, ported)
#
# A backup carries its key material as it stood, so a restored practice
# opens with the master password (and recovery key) of the moment the
# backup was TAKEN — not whatever is in use today. Restoring a backup
# whose credentials you no longer hold locks you out of your own data,
# and the login screen cannot tell that apart from a typo. Daybook's
# ruling: say which credentials a backup needs BEFORE anyone clicks
# Restore, beside the specific backup it is true of, and again on the
# login screen after the restore lands.
#
# The fingerprint works without trying a single password. The ECC3
# key-info file is two independent halves — (salt_pw + wrapped_pw) and
# (salt_rk + wrapped_rk) — and every rewrap mints a fresh salt and
# touches exactly one half (see core.encryption_v3.rewrap_password /
# rewrap_recovery_key). So hashing the halves separately says which
# credential has changed since the backup, byte-comparison only.
# ----------------------------------------------------------------------------


def keyinfo_fingerprint(blob):
    """Identify which credentials a key-info file belongs to, without
    using them. Returns {version, password_id, recovery_id} or None for
    a blob that is not a recognisable key-info file."""
    if not blob or len(blob) < 4:
        return None

    magic = blob[:4]

    if magic == b'ECC2':
        # v2: password wrap only, no recovery key, no split to hash.
        return {'version': 2, 'password_id': None, 'recovery_id': None}

    if magic != b'ECC3':
        return None

    # Offsets rebuilt from core.encryption_v3's public constants rather
    # than importing its private _OFF_* names. Imported lazily so
    # utils.backup keeps no module-scope crypto dependency — backup code
    # runs in contexts where the archive is locked.
    from core.encryption_v3 import (
        KEYINFO_MAGIC_V3, KEYINFO_LEN_V3, SALT_LEN_V3, WRAPPED_LEN)

    if len(blob) != KEYINFO_LEN_V3:
        return None

    off_pw = len(KEYINFO_MAGIC_V3)
    off_rk = off_pw + SALT_LEN_V3 + WRAPPED_LEN

    return {
        'version': 3,
        'password_id': hashlib.sha256(blob[off_pw:off_rk]).hexdigest()[:16],
        'recovery_id': hashlib.sha256(blob[off_rk:]).hexdigest()[:16],
    }


def read_restore_point_key_material(files_needed):
    """The key material a restore point would actually land on disk.

    Incrementals only carry files that changed, so most contain no key
    files at all. The effective key-info is the one from the LAST backup
    in the chain that has it — that is what extraction leaves behind.

    Returns (keyinfo_blob_or_None, saw_salt). `saw_salt` distinguishes a
    v1-era backup (salt and secret key, but no key-info file existed
    yet) from a chain carrying no key material at all.
    """
    keyinfo = None
    saw_salt = False

    for path_str in files_needed:
        try:
            with zipfile.ZipFile(path_str, 'r') as zf:
                names = zf.namelist()
                if 'data/.keyinfo' in names:
                    keyinfo = zf.read('data/.keyinfo')
                if 'data/.salt' in names:
                    saw_salt = True
        except Exception:
            continue

    return keyinfo, saw_salt


def describe_restore_point_credentials(files_needed, current_blob=None):
    """What credentials would open this restore point, versus today's.

    Returns {'status': ..., 'note': ...}; the note is written for
    someone about to click Restore. Never raises — a restore screen that
    will not render because a fingerprint failed is worse than one that
    says nothing, so every unknown collapses to a quiet empty note.
    """
    unknown = {'status': 'unknown', 'note': ''}

    try:
        if current_blob is None:
            # The live key-info path is owned by core.encryption_v2 (v3
            # defers to it); read at call time so test overrides hold.
            from core import encryption_v2
            keyinfo_path = Path(encryption_v2.KEYINFO_FILE)
            current_blob = (keyinfo_path.read_bytes()
                            if keyinfo_path.exists() else None)

        current = keyinfo_fingerprint(current_blob)
        backup_blob, saw_salt = read_restore_point_key_material(files_needed)
        backed_up = keyinfo_fingerprint(backup_blob)

        if backed_up is None:
            if saw_salt:
                # v1 vintage: key material but no key-info file. Still
                # restorable — login auto-upgrades the encryption — but
                # only the password of the day opens it.
                return {
                    'status': 'predates_recovery_keys',
                    'note': 'Password only — predates recovery keys.',
                }
            return unknown

        if backed_up['version'] == 2:
            return {
                'status': 'predates_recovery_keys',
                'note': 'Password only — predates recovery keys.',
            }

        if current is None:
            # No key-info on this machine at all — the disaster case,
            # and the one place this matters most. Nothing to compare
            # against, but silence is the wrong answer: the user is
            # about to type a password and needs to know which one.
            return {
                'status': 'no_current_key',
                'note': "Uses this backup's password and recovery key.",
            }

        if current['version'] != 3:
            return unknown

        password_changed = backed_up['password_id'] != current['password_id']
        recovery_rotated = backed_up['recovery_id'] != current['recovery_id']

        if password_changed and recovery_rotated:
            return {
                'status': 'both_changed',
                'note': ('Password and recovery key both differ from '
                         'current.'),
            }
        if password_changed:
            return {
                'status': 'password_changed',
                'note': ('Different password. Current recovery key '
                         'still works.'),
            }
        if recovery_rotated:
            return {
                'status': 'recovery_key_rotated',
                'note': ('Different recovery key. Current password '
                         'still works.'),
            }

        return {'status': 'current', 'note': ''}
    except Exception as e:
        print(f"Warning: could not fingerprint restore point credentials: {e}")
        return unknown


def find_backup_locations():
    """Where this install's backups are, without guessing.

    Two checks, both certain:

    1. The record. EdgeCase notes every folder it writes backups to, in
       a file outside the data root (see record_backup_location), so it
       survives the loss that makes it necessary.
    2. EdgeCase's own default backups folder — the one place backups go
       when the user never chose a location, and the one place worth
       checking when the record itself is gone.

    There is deliberately no filesystem search beyond these. Guessing at
    cloud-provider paths surfaces MailRepo's byte-identical backup
    folders and breaks when providers move their mount points. A user
    who put backups somewhere of their own choosing knows where — the
    folder picker on the recovery screen covers that case without a
    single assumption.

    Results carry `known=True` when they came from the record.
    """
    results = []
    seen = set()

    for entry in get_known_locations():
        directory = Path(entry['path'])
        try:
            resolved = directory.resolve()
        except OSError:
            continue
        if resolved in seen:
            continue

        if not folder_holds_edgecase_backups(directory):
            continue

        try:
            points, source = discover_restore_points_in(directory)
        except Exception as e:
            print(f"Warning: recorded location {directory} could not be read: {e}")
            continue

        if not points:
            continue

        seen.add(resolved)
        results.append({
            'path': str(directory),
            'label': _describe_location(directory),
            'source': source,
            'known': True,
            'last_written': entry.get('last_written'),
            'restore_point_count': len(points),
            'newest': points[0]['created_at'],
            'newest_display': points[0]['display_name'],
            'restore_points': points,
        })

    if results:
        return results

    # No usable record. Check the one folder EdgeCase itself owns before
    # giving up — an install that predates the location record, or a
    # default setup whose backups folder survived, lands here.
    try:
        if BACKUPS_DIR.is_dir() and folder_holds_edgecase_backups(BACKUPS_DIR):
            points, source = discover_restore_points_in(BACKUPS_DIR)
            if points:
                results.append({
                    'path': str(BACKUPS_DIR),
                    'label': _describe_location(BACKUPS_DIR),
                    'source': source,
                    'known': False,
                    'restore_point_count': len(points),
                    'newest': points[0]['created_at'],
                    'newest_display': points[0]['display_name'],
                    'restore_points': points,
                })
    except Exception as e:
        print(f"Warning: default backups folder could not be read: {e}")

    return results


def _describe_location(path):
    """A human label for where a backup folder lives."""
    path = Path(path)
    text = str(path)
    home = str(Path.home())

    if 'com~apple~CloudDocs' in text:
        return f"iCloud Drive — {path.name}"
    if '/Dropbox/' in text or text.endswith('/Dropbox'):
        return f"Dropbox — {path.name}"
    if '/OneDrive' in text:
        return f"OneDrive — {path.name}"
    if 'Google Drive' in text or 'GoogleDrive' in text:
        return f"Google Drive — {path.name}"
    if text.startswith('/Volumes/') or text.startswith('/media/') or text.startswith('/mnt/'):
        return f"External drive — {path.name}"
    if text.startswith(home):
        return f"This computer — {path.name}"
    return str(path)


def picker_shortcuts(home=None, volumes_root=None, media_roots=None):
    """Places a backup plausibly lives, for the recovery folder picker.

    The picker's empty-state text tells the user their backups may be on
    "an external disk" — so the picker must be able to REACH one without
    the user knowing that /Volumes exists or that '..' climbs a level.
    Overridable roots keep this testable without a real mounted drive.

    Returns a list of {'name', 'path'} dicts; every path exists.
    """
    home = Path(home) if home else Path.home()
    shortcuts = []

    def add(name, path):
        try:
            if path.is_dir():
                shortcuts.append({'name': name, 'path': str(path)})
        except OSError:
            pass

    add('Home', home)
    add('Desktop', home / 'Desktop')
    add('Documents', home / 'Documents')
    add('iCloud Drive',
        home / 'Library' / 'Mobile Documents' / 'com~apple~CloudDocs')

    # External drives. macOS mounts under /Volumes (the boot volume appears
    # there too, as a link back to / — skip it; "Macintosh HD" is not where
    # anyone's backup drive lives). Linux mounts under /media/<user> and
    # /run/media/<user>.
    roots = []
    if volumes_root is not None:
        roots.append(Path(volumes_root))
    elif os.path.isdir('/Volumes'):
        roots.append(Path('/Volumes'))
    if media_roots is not None:
        roots.extend(Path(r) for r in media_roots)
    else:
        user = os.environ.get('USER', '')
        for base in (f'/media/{user}', f'/run/media/{user}'):
            if os.path.isdir(base):
                roots.append(Path(base))

    seen = {s['path'] for s in shortcuts}
    for root in roots:
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for entry in entries:
            try:
                if not entry.is_dir():
                    continue
                if entry.resolve() == Path('/').resolve():
                    continue  # the boot volume's link back to /
            except OSError:
                continue
            if str(entry) not in seen:
                add(entry.name, entry)
                seen.add(str(entry))

    return shortcuts
