"""Backup and restore: the outside review of 2026-12-28, finding by finding.

The first part is the reviewer's own test file (ChatGPT, reviewing 3a83c3e),
where 23 of these failed. Two inject their fault at the point the new code
goes through; the rest are as delivered. The second part is what the fixes
themselves need: above all, that a restore cut off at any step can be
undone or finished.
"""
import os
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest

from core import config, encryption_v2 as v2, encryption_v3 as v3, master_rotation
from core.database import Database
from utils import backup as b
from web import restore_gate
from web.app import app, init_all_blueprints
from web.cli import _run_shutdown_backup

PW = "fictional-test-password"
DB = "data/edgecase.db"


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("EDGECASE_DATA", str(tmp_path))
    for module in (config, b):
        for attr, relative in (("DATA_ROOT", "."), ("BACKUPS_DIR", "backups"),
                               ("DATA_DIR", "data"), ("ATTACHMENTS_DIR", "attachments"),
                               ("ASSETS_DIR", "assets")):
            monkeypatch.setattr(module, attr, tmp_path / relative)
    monkeypatch.setattr(b, "MANIFEST_FILE", b.BACKUPS_DIR / "manifest.json")
    monkeypatch.setattr(b, "RESTORE_STAGING_DIR", tmp_path / ".restore_staging")
    monkeypatch.setattr(v2, "KEYINFO_FILE", b.DATA_DIR / ".keyinfo")
    v2._key_cache.clear()
    b.DATA_DIR.mkdir()
    (b.DATA_DIR / ".secret_key").write_bytes(os.urandom(24))
    yield
    v2._key_cache.clear()


@pytest.fixture
def db():
    blob = v3.build_keyinfo(v3.new_master(), PW, v3.generate_recovery_key())
    v3.write_keyinfo(blob)
    database = Database(str(b.DATA_ROOT / DB), password=PW)
    database.set_setting("backup_frequency", "manual")
    database.add_client(dict(file_number="A01", first_name="Test", last_name="One", type_id=1))
    yield database
    database.close()


@pytest.fixture
def client(db, monkeypatch):
    for k, v in dict(TESTING=True, WTF_CSRF_ENABLED=False, db=db, SESSION_EPOCH=None,
                     SESSION_ACTIVITY={}).items():
        monkeypatch.setitem(app.config, k, v)
    monkeypatch.setattr("flask_wtf.csrf.validate_csrf", lambda *a, **k: None)
    init_all_blueprints(db)
    with app.test_client() as c:
        with c.session_transaction() as s:
            s.update(authenticated=True, login_time=time.time(), last_activity=time.time())
        yield c


def put(relative, content):
    p = b.DATA_ROOT / relative
    p.parent.mkdir(exist_ok=True, parents=True)
    p.write_bytes(content)
    return p


def test_pending_write(client, db, tmp_path):
    info = b.create_backup(db=db)
    point = info["chain_id"] + "_full"
    result = client.post("/api/backup/prepare-restore", json={"restore_point": point})
    assert result.get_json()["success"]
    response = client.post("/add_client", data=dict(first_name="Test", last_name="Two",
                                                     type_id=1, file_number="A02"))
    if response.status_code in (409, 423):
        assert not db.file_number_exists("A02")
        return
    assert response.status_code == 302 and db.file_number_exists("A02")
    assert client.get("/logout").status_code == 302
    assert app.config["db"] is None
    db.close()
    b.complete_restore()
    copies = [b.DATA_ROOT / DB]
    for index, archive in enumerate(b.BACKUPS_DIR.glob("*.zip")):
        with zipfile.ZipFile(archive) as z:
            assert DB in z.namelist()
            folder = tmp_path / str(index)
            z.extractall(folder)
            copies.append(folder / DB)
    found = []
    for copy in copies:
        check = Database(str(copy), password=PW)
        assert check.file_number_exists("A01")
        found.append(check.file_number_exists("A02"))
        check.close()
    assert any(found), f"Accepted A02 absent from live DB and all archives: {found}"


def test_restore_io_failure(db, tmp_path):
    b.create_backup(db=db)
    f = put("attachments/note.enc", b"current")
    db.add_client(dict(file_number="A02", first_name="Test", last_name="Two", type_id=1))
    b.prepare_restore(b.get_restore_points()[0]["id"], db=db)
    db.close()
    before = (tmp_path / DB).read_bytes()
    # Force the actual startup exception handler to run in a fresh process.
    code = """
from pathlib import Path
from utils import backup as b
import shutil
original = shutil.copy2
def fail(src, dst, *a, **kw):
    if Path(dst) == b.DATA_DIR / '.keyinfo':
        raise OSError('simulated I/O failure')
    return original(src, dst, *a, **kw)
shutil.copy2 = fail
import web.app
"""
    result = subprocess.run([sys.executable, "-B", "-c", code], cwd=Path(__file__).resolve().parent.parent,
                             capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "simulated I/O failure" in result.stdout
    assert f.exists() and list(b.BACKUPS_DIR.glob("pre_restore*.zip"))
    # Confirm the restored DB is the older one, independent of byte differences.
    check = Database(str(tmp_path / DB), password=PW)
    try:
        assert check.file_number_exists("A01")
        if check.file_number_exists("A02"):
            return
    finally:
        check.close()
    assert (tmp_path / DB).read_bytes() == before or b.check_restore_pending() or b.restore_unverified(), (
        "Changed live DB, discarded staging, no retry marker")


def test_missing_base(db, tmp_path):
    backup_dir = tmp_path / "offsite"
    first = b.create_backup(backup_dir, db=db)
    (backup_dir / first["filename"]).unlink()
    db.set_setting("new_data", "new")
    second = b.create_backup(backup_dir, db=db)
    assert second
    usable = [p["filename"] for p in b.get_restore_points() if not p.get("broken")]
    assert second["filename"] in usable, (second["type"], usable)


def test_pruning_with_broken_newest(db, monkeypatch):
    class OldClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) - timedelta(days=50)
    with monkeypatch.context() as m:
        m.setattr(b, "datetime", OldClock)
        first = b.create_backup(db=db)
    old = b.BACKUPS_DIR / first["filename"]
    second = b.create_backup(db=db)
    assert second["type"] == "full" and first["chain_id"] != second["chain_id"]
    (b.BACKUPS_DIR / second["filename"]).unlink()
    db.set_setting("new_data", "new")
    assert b.create_backup(db=db)
    b.prune_after_backup("1_month")
    assert any(not p.get("broken") for p in b.get_restore_points()), (
        "No usable point left", old.exists())


def test_db_less_safety():
    # A first-run web.app has already created .secret_key, but there is no DB.
    b.create_pre_restore_backup()
    points = b.get_restore_points()
    offered = [p for p in points if not p.get("broken")]
    accepted_for_rotation = master_rotation.recent_verified_backup()
    assert not offered and not accepted_for_rotation, (
        "No database, yet listed and accepted by rotation", len(offered), accepted_for_rotation)


def test_no_database_restore(db):
    # Simulate selecting the safety copy of a fresh installation.
    with tempfile.TemporaryDirectory() as folder:
        arc = Path(folder) / "pre_restore_2026-11-01_120000.zip"
        with zipfile.ZipFile(arc, "w") as z:
            z.writestr("data/.secret_key", os.urandom(24))
        point = dict(id="test", files_needed=[str(arc)], created_at=datetime.now().isoformat())
        if b.verify_restore_point_files(point):
            return
        try:
            b.prepare_restore_from_point(point, db=db)
        except ValueError:
            assert not b.check_restore_pending()
            return
        db.close()
        b.complete_restore()
        assert (b.DATA_ROOT / DB).exists() and v2.KEYINFO_FILE.exists(), (
            "Kept live DB but removed its .keyinfo")


def test_attachment_scan_failure(db, monkeypatch):
    f = put("attachments/1/report.enc", b"fictional")
    b.create_backup(db=db)
    scan = os.scandir
    def fail(path):
        if isinstance(path, (str, Path)) and Path(path) == f.parent:
            raise PermissionError("unreadable attachment folder")
        return scan(path)
    monkeypatch.setattr(os, "scandir", fail)
    try:
        result = b.create_backup(db=db)
    except (OSError, ValueError):
        return
    assert f.exists()
    if result:
        with zipfile.ZipFile(b.BACKUPS_DIR / result["filename"]) as archive:
            if "_backup_metadata.json" in archive.namelist():
                import json
                metadata = json.loads(archive.read("_backup_metadata.json"))
                assert str(f.relative_to(b.DATA_ROOT)) not in metadata["deleted_files"], (
                    "Unreadable file reported deleted", metadata)


def test_restore_empty_collections(db):
    b.create_backup(db=db)
    attachment = put("attachments/1/later.enc", b"later")
    asset = put("assets/" + "a"*32 + ".png", b"later")
    icon = put("assets/app.ico", b"not practice data")
    b.prepare_restore(b.get_restore_points()[0]["id"], db=db)
    db.close()
    b.complete_restore()
    assert icon.exists()
    survivors = [str(p.relative_to(b.DATA_ROOT)) for p in (attachment, asset) if p.exists()]
    assert set(survivors).issubset(b.get_all_backup_files())
    assert not survivors, ("Survive restore and enter future backups", survivors)


def test_foreign_folder(db, tmp_path):
    folder = tmp_path / "other"
    folder.mkdir()
    sidecar = folder / "manifest.json"
    original = '{"app":"mailrepo","backups":[{"filename":"full_2026-11-01_110000.zip"}]}'
    sidecar.write_text(original)
    assert not b.folder_holds_edgecase_backups(folder)
    try:
        b.create_backup(folder, db=db)
    except ValueError:
        pass
    assert sidecar.read_text() == original, "Replaced another application's backup index"


def test_command_daily_retry(db, monkeypatch):
    db.set_setting("backup_frequency", "daily")
    db.set_setting("post_backup_command", "test-command")
    command = Mock(side_effect=["exit code 1", None])
    monkeypatch.setattr(b, "run_post_backup_command", command)
    _run_shutdown_backup(db)
    assert b.post_backup_retry_pending()
    _run_shutdown_backup(db)
    assert command.call_count == 2 and not b.post_backup_retry_pending()


def test_command_manual_no_change(db, client, monkeypatch):
    db.set_setting("post_backup_command", "test-command")
    command = Mock(side_effect=["exit code 1", None])
    monkeypatch.setattr(b, "run_post_backup_command", command)
    assert client.post("/api/backup/now").get_json()["warning"]
    assert b.post_backup_retry_pending()
    assert client.post("/api/backup/now").get_json()["backup"] is None
    assert command.call_count == 2 or b.post_backup_retry_pending(), "Retry erased without running"


def test_read_only_verification(db):
    info = b.create_backup(db=db)
    archive = b.BACKUPS_DIR / info["filename"]
    # A partial copy is still the user's only file. A check must preserve it.
    archive.write_bytes(archive.read_bytes()[:-22])
    original = archive.read_bytes()
    assert master_rotation.recent_verified_backup() is None
    assert archive.exists() and archive.read_bytes() == original, "Inspection deleted existing ZIP"


def test_pending_reset(client, db, tmp_path):
    # Safety guard for this test's simulated reset.
    for m in (config, b):
        for attr in ("DATA_DIR", "BACKUPS_DIR", "ATTACHMENTS_DIR", "ASSETS_DIR"):
            assert getattr(m, attr).resolve().is_relative_to(tmp_path.resolve())
    assert v2.KEYINFO_FILE.resolve().is_relative_to(tmp_path.resolve())
    assert db.db_path.resolve() == (tmp_path / DB).resolve()
    b.create_backup(db=db)
    b.prepare_restore(b.get_restore_points()[0]["id"], db=db)
    response = client.post("/api/reset_database", json=dict(password=PW, confirmation="RESET"))
    if response.status_code == 409:
        return
    assert response.get_json()["success"] and not (tmp_path / DB).exists()
    if b.check_restore_pending():
        b.complete_restore()
    if (tmp_path / DB).exists():
        check = Database(str(tmp_path / DB), password=PW)
        try:
            assert not check.file_number_exists("A01"), "Client returned after successful reset"
        finally:
            check.close()


def test_reconstruction_gap(db, tmp_path):
    folder = tmp_path / "cloud"
    b.create_backup(folder, db=db)
    put("attachments/1/only-in-middle.enc", b"fictional")
    middle = b.create_backup(folder, db=db)
    db.set_setting("more", "data")
    last = b.create_backup(folder, db=db)
    (folder / middle["filename"]).unlink()
    known, _ = b.discover_restore_points_in(folder)
    assert any(p.get("broken") for p in known)
    (folder / "manifest.json").unlink()
    guessed, _ = b.discover_restore_points_in(folder)
    usable = [p for p in guessed if p["filename"] == last["filename"] and not p.get("broken")]
    if not usable or b.verify_restore_point_files(usable[0]):
        return
    b.prepare_restore_from_point(usable[0], db=db)
    assert (b.RESTORE_STAGING_DIR / "attachments/1/only-in-middle.enc").exists(), (
        "Previously broken point staged without the middle attachment")


def test_same_second_different_folders(db, tmp_path, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 1, 10, 0, 0)
    monkeypatch.setattr(b, "datetime", Clock)
    first = b.create_backup(tmp_path / "one", db=db)
    db.set_setting("more", "data")
    second = b.create_backup(tmp_path / "two", db=db)
    assert first["type"] == second["type"] == "full"
    assert len(b.get_restore_points()) == 2, "Two ZIPs on disk but only one point"


def test_post_failure_overlapping_backup(db, monkeypatch):
    # Pause the error writer just after its load. Let the new backup attempt
    # run in a second thread. With proper locking the second writer will wait.
    b.create_backup(db=db)
    db.set_setting("more", "data")
    original = b.load_manifest
    captured, done = threading.Event(), threading.Event()
    result = []
    def load():
        manifest = original()
        if threading.current_thread() is threading.main_thread() and not captured.is_set():
            captured.set()
            done.wait(timeout=2)
        return manifest
    def create():
        try:
            if captured.wait(timeout=3):
                result.append(b.create_backup(db=db))
        finally:
            db.close()
            done.set()
    monkeypatch.setattr(b, "load_manifest", load)
    other = threading.Thread(target=create)
    other.start()
    b.record_post_backup_failure("simulated failure")
    other.join(timeout=10)
    assert len(result) == 1 and result[0] and not other.is_alive()
    assert (b.BACKUPS_DIR / result[0]["filename"]).exists()
    assert result[0] in original()["backups"], "Successful incremental dropped from manifest"


def test_full_baseline_follows_zipped_bytes(db, monkeypatch):
    # Inject a normal committed write and checkpoint immediately after ZIP read.
    original = zipfile.ZipFile.write
    def during_write(self, filename, arcname=None, *args, **kwargs):
        result = original(self, filename, arcname, *args, **kwargs)
        if arcname == DB:
            db.add_client(dict(file_number="B02", first_name="Test", last_name="Two", type_id=1))
            db.checkpoint()
        return result
    with monkeypatch.context() as m:
        m.setattr(zipfile.ZipFile, "write", during_write)
        b.create_backup(db=db)
    assert db.file_number_exists("B02")
    b.create_backup(db=db)
    point = b.get_restore_points()[0]
    b.prepare_restore_from_point(point, db=db)
    copy = Database(str(b.RESTORE_STAGING_DIR / DB), password=PW)
    try:
        assert copy.file_number_exists("B02"), "Next backup skipped a committed change"
    finally:
        copy.close()


def test_both_warnings(db, monkeypatch):
    db.set_setting("backup_frequency", "session")
    db.set_setting("backup_retention", "1_month")
    db.set_setting("post_backup_command", "test-command")
    monkeypatch.setattr(b, "cleanup_old_backups", Mock(side_effect=OSError("prune problem")))
    monkeypatch.setattr(b, "run_post_backup_command", Mock(return_value="copy problem"))
    _run_shutdown_backup(db)
    warning = b.get_backup_error()
    assert "copy problem" in warning and "prune problem" in warning


def test_partial_stage(db, monkeypatch):
    b.create_backup(db=db)
    point = b.get_restore_points()[0]
    original = zipfile.ZipFile.extract
    def fail(self, member, path, *args, **kwargs):
        if member == "data/.keyinfo":
            raise OSError("simulated full disk")
        return original(self, member, path, *args, **kwargs)
    monkeypatch.setattr(zipfile.ZipFile, "extract", fail)
    with pytest.raises(OSError, match="simulated full disk"):
        b.prepare_restore_from_point(point, db=db)
    assert not b.check_restore_pending()
    assert not (b.RESTORE_STAGING_DIR / DB).exists(), "Failed staging left an extracted database"


def test_restore_marker_write_failure(db, monkeypatch):
    b.create_backup(db=db)
    point = b.get_restore_points()[0]
    def interrupted(path, text):
        Path(path).write_text(text[:1])
        raise OSError("simulated interrupted marker write")
    monkeypatch.setattr(b, "_atomic_write_text", interrupted)
    with pytest.raises(OSError, match="simulated interrupted"):
        b.prepare_restore_from_point(point, db=db)
    startup = subprocess.run([sys.executable, "-B", "-c", "import web.app"],
                             cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True)
    assert startup.returncode == 0, startup.stderr[-350:]
    assert b.check_restore_pending() is None


def test_control_intact_chain(db):
    b.create_backup(db=db)
    added = put("attachments/1/intact.enc", b"sample")
    db.add_client(dict(file_number="C01", first_name="Test", last_name="Three", type_id=1))
    new = b.create_backup(db=db)
    point = next(p for p in b.get_restore_points() if p["filename"] == new["filename"])
    assert not b.verify_restore_point_files(point)
    b.prepare_restore_from_point(point, db=db)
    db.close()
    added.unlink()
    b.complete_restore()
    check = Database(str(b.DATA_ROOT / DB), password=PW)
    try:
        assert check.file_number_exists("C01") and added.read_bytes() == b"sample"
    finally:
        check.close()


def test_control_successful_retry(db, monkeypatch):
    db.set_setting("backup_frequency", "session")
    db.set_setting("post_backup_command", "test-command")
    command = Mock(side_effect=["exit code 1", None])
    monkeypatch.setattr(b, "run_post_backup_command", command)
    _run_shutdown_backup(db)
    assert b.post_backup_retry_pending()
    _run_shutdown_backup(db)
    assert command.call_count == 2 and not b.post_backup_retry_pending()


def test_safety_retention_one_chain(db):
    b.create_backup(db=db)
    safety = Path(b.create_pre_restore_backup(db=db))
    m = b.load_manifest()
    m["backups"][-1]["created_at"] = (datetime.now() - timedelta(days=60)).isoformat()
    b.save_manifest(m)
    db.set_setting("more", "data")
    assert b.create_backup(db=db)
    b.prune_after_backup("1_month")
    assert not safety.exists(), "Expired safety ZIP retained despite healthy current chain"


def test_post_backup_reporting_failure(client, db, monkeypatch):
    db.set_setting("post_backup_command", "test-command")
    command = Mock(return_value=None)
    b.record_backup_error("earlier warning")
    monkeypatch.setattr(b, "run_post_backup_command", command)
    original = b.save_manifest
    def fail_clear(manifest):
        if manifest.get("last_backup_error") is None:
            raise OSError("simulated failure while clearing old warning")
        return original(manifest)
    monkeypatch.setattr(b, "save_manifest", fail_clear)
    response = client.post("/api/backup/now")
    assert len(b.get_restore_points()) == 1
    assert response.get_json()["success"] and command.called, (response.status_code, command.called)


def test_offsite_history_after_recovery(db, tmp_path):
    folder = tmp_path / "cloud"
    first = b.create_backup(folder, db=db)
    original_points, source = b.discover_restore_points_in(folder)
    assert len(original_points) == 1 and source == "manifest"
    # The local index was lost. The offsite folder and sidecar survived.
    b.MANIFEST_FILE.unlink()
    b.prepare_restore_from_point(original_points[0], db=db)
    db.close()
    b.complete_restore()
    restored = Database(str(tmp_path / DB), password=PW)
    try:
        second = b.create_backup(folder, db=restored)
    finally:
        restored.close()
    assert first["filename"] != second["filename"]
    assert (folder / first["filename"]).exists()
    points, source = b.discover_restore_points_in(folder)
    visible = {p["filename"] for p in points}
    assert {first["filename"], second["filename"]} <= visible, ("Older ZIP hidden", visible)


# ============================================================================
# The fixes themselves
# ============================================================================

def _tree():
    """What a restore replaces, as {relative path: bytes}."""
    found = {}
    for name in ("data", "attachments", "assets"):
        for p in (b.DATA_ROOT / name).rglob("*"):
            if p.is_file() and p.name != ".restore_unverified":
                found[str(p.relative_to(b.DATA_ROOT))] = p.read_bytes()
    return found


@pytest.fixture
def prepared(monkeypatch):
    """A prepared restore over a practice that has moved on. No real
    database, so the crash test can run it dozens of times."""
    put(DB, b"old db")
    put("data/.keyinfo", b"old key")
    put("attachments/1/a.enc", b"a")
    put("attachments/2/b.enc", b"b")
    put("assets/logo.png", b"old logo")
    b.create_full_backup()
    old = _tree()
    put(DB, b"new db")
    put("data/.salt", b"salt that came later")
    put("data/.keyinfo", b"new key")
    put("attachments/1/a.enc", b"a changed")
    put("attachments/3/c.enc", b"c")
    put("assets/logo.svg", b"new logo")
    b.prepare_restore(next(p["id"] for p in b.get_restore_points() if p["type"] == "full"))
    return old, _tree()


class Crash(BaseException):
    pass


def _crash_at(m, step):
    """Stop dead at the given file operation, with no chance to clean up."""
    count = [0]
    def counted(original):
        def run(*args, **kwargs):
            count[0] += 1
            if count[0] == step:
                raise Crash()
            return original(*args, **kwargs)
        return run
    m.setattr(b.os, "replace", counted(os.replace))
    m.setattr(b.shutil, "copy2", counted(b.shutil.copy2))
    m.setattr(b, "_remove", counted(b._remove))
    def no_cleanup(journal):
        raise Crash()
    m.setattr(b, "_undo_restore", no_cleanup)


@pytest.mark.parametrize("step", range(1, 40))
def test_a_restore_cut_off_at_any_step_is_undone_then_finished(prepared, monkeypatch, step):
    old, new = prepared
    with monkeypatch.context() as m:
        _crash_at(m, step)
        try:
            b.complete_restore()
        except Crash:
            pass
        else:
            assert step > 15, "the restore has more steps than this test reached"
    # Settling the crash gives one whole practice or the other, never a mix
    b.recover_interrupted_restore()
    settled = _tree()
    assert settled in (old, new)
    if settled == new:
        assert b.check_restore_pending(), "undone, but the restore was forgotten"
    b.complete_restore()
    assert _tree() == old
    assert not b._restore_journal().exists() and not b._previous_dir().exists()
    assert not b.check_restore_pending()


@pytest.mark.parametrize("step", range(1, 6))
def test_a_restore_that_fails_changes_nothing_and_stays_prepared(prepared, monkeypatch, step):
    old, new = prepared
    copy, count = b.shutil.copy2, [0]
    def fail(*args, **kwargs):
        count[0] += 1
        if count[0] == step:
            raise OSError("disk full")
        return copy(*args, **kwargs)
    with monkeypatch.context() as m:
        m.setattr(b.shutil, "copy2", fail)
        with pytest.raises(OSError, match="disk full"):
            b.complete_restore()
    assert _tree() == new
    assert b.check_restore_pending() and not b._previous_dir().exists()
    b.complete_restore()
    assert _tree() == old


def test_a_restore_that_cannot_be_undone_says_so_and_keeps_the_files(prepared, monkeypatch):
    _old, new = prepared
    with monkeypatch.context() as m:
        m.setattr(b, "_copy_flushed", Mock(side_effect=OSError("disk full")))
        m.setattr(b, "_undo_restore", Mock(side_effect=OSError("disk gone")))
        with pytest.raises(b.RestoreStuckError):
            b.complete_restore()
    b.recover_interrupted_restore()
    assert _tree() == new


def test_nothing_opens_while_a_restore_is_stuck(monkeypatch):
    monkeypatch.setitem(app.config, "RESTORE_FAILED", {"error": "disk gone", "stuck": True})
    with app.test_client() as c:
        for response in (c.get("/login"), c.post("/login", data={"password": "x" * 20})):
            assert response.status_code == 503
            assert b"have not been deleted" in response.data


def test_the_login_page_reports_a_restore_that_failed(prepared, monkeypatch):
    monkeypatch.setitem(app.config, "RESTORE_FAILED", {"error": "disk full"})
    with app.test_client() as c:
        assert b"disk full" in c.get("/login").data
        b.cancel_restore()
        assert b"disk full" not in c.get("/login").data


def test_a_failed_preparation_keeps_the_restore_prepared_earlier(prepared, monkeypatch):
    before = b.check_restore_pending()
    monkeypatch.setattr(b, "_replay_chain", Mock(side_effect=OSError("disk full")))
    with pytest.raises(OSError):
        b.prepare_restore(before["restore_point_id"])
    assert b.check_restore_pending() == before
    assert not b._building_dir().exists()


def test_an_older_backup_does_not_remove_a_logo_it_never_knew(monkeypatch):
    """Backups by 2.0.4 and earlier left out logos with uploaded names."""
    logo = put("assets/" + "a" * 32 + ".png", b"logo")
    put("attachments/9/later.enc", b"later")
    old_zip = put("backups/full_2026-06-01_100000.zip", b"")
    with zipfile.ZipFile(old_zip, "w") as z:
        z.writestr(DB, "db")
    point = dict(id="x", files_needed=[str(old_zip)], created_at="2026-06-01T10:00:00")
    b.prepare_restore_from_point(point)
    b.complete_restore()
    assert logo.exists()
    assert not (b.ATTACHMENTS_DIR / "9" / "later.enc").exists()


def test_changes_are_refused_until_the_restore_is_cancelled(client, db):
    info = b.create_backup(db=db)
    add = dict(first_name="Test", last_name="Two", type_id=1, file_number="A02")
    client.post("/api/backup/prepare-restore", json={"restore_point": info["chain_id"] + "_full"})

    page = client.post("/add_client", data=add)
    assert page.status_code == 409 and b"That wasn&#39;t saved" in page.data.replace(b"'", b"&#39;")
    note = client.post("/add_client", data={**add, "address": "A long note <b>that took</b> a while"})
    assert b"A long note &lt;b&gt;that took&lt;/b&gt; a while" in note.data
    api = client.post("/api/backup/settings", json={"retention": "1_month"})
    assert api.status_code == 409 and "cancel it on the Backups page" in api.get_json()["error"]
    assert db.get_setting("backup_retention", "forever") == "forever"
    assert b"A restore is waiting" in client.get("/backups").data

    assert client.post("/api/backup/cancel-restore").get_json()["cancelled"]
    assert client.post("/add_client", data=add).status_code == 302
    assert db.file_number_exists("A02")


def test_no_new_practice_can_be_started_over_a_waiting_restore(prepared, monkeypatch):
    monkeypatch.setattr("flask_wtf.csrf.validate_csrf", lambda *a, **k: None)
    (b.DATA_ROOT / DB).unlink()
    with app.test_client() as c:
        response = c.post("/login", data={"password": "x" * 20, "confirm_password": "x" * 20})
    assert response.status_code == 409
    assert not (b.DATA_ROOT / DB).exists()


def test_preparing_waits_for_a_save_already_under_way():
    assert restore_gate.begin_change()
    order = []
    def prepare():
        with restore_gate.no_changes(timeout=5):
            order.append("prepared")
    thread = threading.Thread(target=prepare)
    thread.start()
    time.sleep(0.1)
    refused = not restore_gate.begin_change()
    order.append("saved")
    restore_gate.end_change()
    thread.join(5)
    assert refused and order == ["saved", "prepared"]
    assert restore_gate.begin_change()
    restore_gate.end_change()


def test_deleting_the_newest_backup_starts_a_new_chain(db):
    """The next incremental was compared with the deleted backup, so what
    only that one held was in no backup at all."""
    b.create_backup(db=db)
    note = put("attachments/1/only-there.enc", b"x")
    newest = b.create_backup(db=db)
    b.delete_backup(newest["filename"])
    b.create_backup(db=db)
    b.prepare_restore_from_point(b.get_restore_points()[0], db=db)
    assert (b.RESTORE_STAGING_DIR / note.relative_to(b.DATA_ROOT)).exists()


def test_a_missing_middle_backup_starts_a_new_chain(db):
    b.create_backup(db=db)
    db.set_setting("one", "1")
    middle = b.create_backup(db=db)
    assert middle["type"] == "incremental"
    (b.BACKUPS_DIR / middle["filename"]).unlink()
    db.set_setting("two", "2")
    assert b.create_backup(db=db)["type"] == "full"


def test_retry_under_manual_backups_only(db, monkeypatch):
    """The page promises a retry at logout; it must not depend on a backup
    being due."""
    db.set_setting("post_backup_command", "test-command")
    command = Mock(return_value=None)
    monkeypatch.setattr(b, "run_post_backup_command", command)
    b.record_post_backup_failure("exit code 1")
    _run_shutdown_backup(db)
    assert command.call_count == 1
    assert not b.post_backup_retry_pending() and b.get_backup_error() is None


def test_a_later_warning_does_not_forget_an_owed_command(db):
    b.record_post_backup_failure("exit code 1")
    b.record_backup_error("something else")
    assert b.post_backup_retry_pending()


def test_removing_the_command_settles_it(db):
    b.record_post_backup_failure("exit code 1")
    _run_shutdown_backup(db)
    assert not b.post_backup_retry_pending() and b.get_backup_error() is None


def test_settings_refuse_another_applications_folder(client, tmp_path):
    folder = tmp_path / "mail"
    folder.mkdir()
    (folder / "manifest.json").write_text('{"app": "mailrepo", "backups": []}')
    response = client.post("/api/backup/settings", json={"location": str(folder)})
    assert response.status_code == 400 and "another application" in response.get_json()["error"]


@pytest.mark.parametrize("text", ["", "{", "[]", "null", '{"point_info": 3}'])
def test_a_damaged_marker_does_not_stop_the_next_start(text):
    put(".restore_staging/.restore_marker", text.encode())
    assert b.check_restore_pending() is None
    assert b.complete_restore() is None
