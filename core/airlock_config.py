"""AirLock form configuration: the consent text, and the bundle pushed to
the server.

notes/Intake_Service_Plan.md, "Customization". The intake form is not
configurable: it is the client-facing part of the Client Profile, fixed on
both sides (core/airlock_import.INTAKE_FIELDS here, airlock/validation.FIELDS
on the server). What the practitioner sets is the consent text. Branding is
the Practice Information EdgeCase already holds for statements.

Stored in settings as `airlock_form_config` (JSON; earlier versions also held
field and question settings, which are now ignored). The bundle built from it
carries two versions, both short content hashes:
    consent_version  changes only when the consent text changes
    config_version   changes when anything in the bundle changes
Both travel in every submission's associated data, so a record always says
exactly which form and which consent wording the client saw.
"""
import base64
import hashlib
import json
from io import BytesIO
from pathlib import Path

MAX_CONSENT = 50_000
# The client's browser sends the wording back with the signature, and the
# server takes 64 KB of encrypted text. This is what fits, counted as it
# travels: an accented letter is two bytes, a line break is two.
MAX_CONSENT_BYTES = 45_000
MAX_LOGO_BYTES = 300 * 1024
LOGO_BOX = (600, 300)

SETTING_KEY = "airlock_form_config"
# Versions of every consent text this EdgeCase has sent to the server, oldest
# first. Import only accepts a signed consent whose version is in this list
# (or is the current text's): the text a client signs comes back from the
# server inside their submission, and this is EdgeCase's own record of what
# it could legitimately be.
CONSENT_VERSIONS_KEY = "airlock_consent_versions"
MAX_CONSENT_VERSIONS = 500


def default_config():
    return {"consent_text": ""}


def load_config(db):
    cfg = default_config()
    raw = db.get_setting(SETTING_KEY, "")
    if not raw:
        return cfg
    try:
        stored = json.loads(raw)
    except ValueError:
        return cfg
    if isinstance(stored, dict) and isinstance(stored.get("consent_text"), str):
        cfg["consent_text"] = stored["consent_text"]
    return cfg


def validate_config(data):
    """Form input -> clean config. Raises ValueError on a problem."""
    consent = str(data.get("consent_text") or "").replace("\r\n", "\n").strip()
    size = len(json.dumps(consent, ensure_ascii=False).encode("utf-8"))
    if len(consent) > MAX_CONSENT or size > MAX_CONSENT_BYTES:
        raise ValueError("The consent text is too long to send. Shorten it to about "
                         f"{len(consent) * MAX_CONSENT_BYTES // size:,} characters "
                         f"(it is {len(consent):,}).")
    return {"consent_text": consent}


def save_config(db, cfg):
    db.set_setting(SETTING_KEY, json.dumps(cfg, sort_keys=True))


# ---------------------------------------------------------------------------
# bundle
# ---------------------------------------------------------------------------

def _hash(obj) -> str:
    blob = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


def consent_version_of(text: str) -> str:
    """The version of a consent text: a short hash of the text itself, so the
    same wording always has the same version, here and on the server."""
    return _hash({"consent_text": text}) if text else ""


def _sent_consent_versions(db) -> list:
    try:
        stored = json.loads(db.get_setting(CONSENT_VERSIONS_KEY, "") or "[]")
    except ValueError:
        return []
    return [v for v in stored if isinstance(v, str)] if isinstance(stored, list) else []


def remember_consent_version(db, version: str):
    """Record a consent version as sent to the server. Called just before
    every push, so the record can only run ahead of the server, never behind."""
    if not version:
        return
    sent = _sent_consent_versions(db)
    if version in sent:
        return
    db.set_setting(CONSENT_VERSIONS_KEY,
                   json.dumps((sent + [version])[-MAX_CONSENT_VERSIONS:]))


def known_consent_versions(db) -> set:
    """Every consent version a client could legitimately have signed: the
    ones sent to the server, plus the current text's."""
    known = set(_sent_consent_versions(db))
    current = consent_version_of(load_config(db)["consent_text"])
    if current:
        known.add(current)
    return known


def reencode_logo(raw: bytes):
    """Any image Pillow can read -> a fresh, size-capped PNG, or None.
    The practitioner's original file is never what the server serves."""
    try:
        from PIL import Image
        with Image.open(BytesIO(raw)) as img:
            img.load()
            img = img.convert("RGBA")
            img.thumbnail(LOGO_BOX)
            out = BytesIO()
            img.save(out, format="PNG", optimize=True)
    except Exception:
        return None
    data = out.getvalue()
    return data if len(data) <= MAX_LOGO_BYTES else None


def _logo_png(db, assets_path):
    name = db.get_setting("logo_filename", "")
    if not name:
        return None
    path = Path(assets_path) / name
    if not path.is_file() or path.parent.resolve() != Path(assets_path).resolve():
        return None
    try:
        if db.password:
            from core.encryption import decrypt_file_to_bytes
            raw = decrypt_file_to_bytes(str(path), db.password)
        else:
            raw = path.read_bytes()
    except Exception:
        return None
    return reencode_logo(raw)


def build_bundle(db, cfg, assets_path):
    practice = {k: db.get_setting(k, "") for k in (
        "practice_name", "therapist_name", "credentials", "registration_info",
        "address", "phone", "website", "email")}
    logo = _logo_png(db, assets_path)
    consent_version = consent_version_of(cfg["consent_text"])
    bundle = {
        "practice": practice,
        "logo_png": base64.b64encode(logo).decode("ascii") if logo else None,
        "consent_text": cfg["consent_text"],
        "consent_version": consent_version,
    }
    bundle["config_version"] = _hash(bundle)
    return bundle
