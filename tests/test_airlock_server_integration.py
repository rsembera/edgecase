"""EdgeCase against the real AirLock server, over real HTTP.

Runs only when the AirLock repository is checked out next to this one
(../edgecase-airlock); skipped otherwise, so the EdgeCase suite never depends
on it.

Nothing is stubbed. EdgeCase issues the invitation through its own screen,
which pushes the public key, the form bundle and the invitation to the admin
listener. This test then plays the client's browser against the public
listener (unlock with link and PIN, encrypt, submit), and EdgeCase checks,
reviews and imports through its own screens. It proves the two code bases
agree on the admin API, the bundle format and version hashes, the envelope
shape and the associated data.
"""
import base64
import html
import json
import re
import shutil
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import pytest
from reportlab.lib.styles import ParagraphStyle
from werkzeug.serving import make_server

from core import airlock_client, airlock_config
from core import airlock_import as ai
from core import airlock_crypto as ac
from tests import test_airlock_import as fx

AIRLOCK_REPO = Path(__file__).resolve().parents[1].parent / "edgecase-airlock"
pytestmark = pytest.mark.skipif(not (AIRLOCK_REPO / "airlock" / "admin.py").exists(),
                                reason="edgecase-airlock not checked out alongside")


@pytest.fixture
def airlock(tmp_path):
    sys.path.insert(0, str(AIRLOCK_REPO))
    try:
        from airlock.admin import create_admin_app
        from airlock.public import create_public_app
        from airlock.settings import Settings, generate_admin_key
        from airlock.store import Store
    finally:
        sys.path.remove(str(AIRLOCK_REPO))
    settings = Settings(data_dir=tmp_path / "airlock-data")
    key = generate_admin_key(settings)
    store = Store(settings.db_path)
    servers = [make_server("127.0.0.1", 0, create_public_app(settings, store), threaded=True),
               make_server("127.0.0.1", 0, create_admin_app(settings, store), threaded=True)]
    threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in servers]
    for t in threads:
        t.start()
    public_url, admin_url = (f"http://127.0.0.1:{s.server_port}" for s in servers)
    yield {"public": public_url, "admin": admin_url, "key": key, "store": store}
    for s in servers:
        s.shutdown()
        s.server_close()
    for t in threads:
        t.join(timeout=5)


def _post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _browser_submit(public_url, token, pin, form, payload):
    """What the AirLock page will do: unlock, then encrypt to the key the
    server hands out, with AAD built from the token and the versions shown."""
    status, info = _post(public_url + "/i/unlock", {"token": token, "pin": pin})
    assert status == 200, info
    cfg = info["config"]
    if form == "consent":    # the page signs the text the server showed it, nothing else
        payload = dict(payload, consent_text=cfg["consent_text"])
    token_hash = ac.token_hash(token)
    aad = ac.build_aad(token_hash, form, cfg["config_version"], cfg["consent_version"])
    env = ac.encrypt_for_testing(json.dumps(payload).encode(), info["public_key"],
                                 info["key_id"], aad)
    return _post(public_url + "/i/submit", {
        "token": token, "pin": pin, "form": form, "key_id": info["key_id"],
        "config_version": cfg["config_version"], "consent_version": cfg["consent_version"],
        "envelope": env})


def test_edgecase_and_airlock_end_to_end(client, app_db, airlock):
    app_db.set_setting("airlock_server_url", airlock["admin"])
    app_db.set_setting("airlock_public_url", airlock["public"])
    app_db.set_setting("airlock_admin_key", airlock["key"])
    app_db.set_setting("file_number_format", "manual")
    app_db.set_setting("therapist_name", "Jordan Example")
    cfg = airlock_config.default_config()
    cfg["consent_text"] = "# Consent\n\nI agree to psychotherapy."
    airlock_config.save_config(app_db, cfg)

    # Settings -> Test connection: key and bundle accepted by the real server
    r = client.post("/api/airlock_test", json={})
    assert r.get_json()["success"], r.get_json()

    # Issue through EdgeCase's own screen
    cid = fx.a_client(app_db, file_number="E2E-001", email="ada@example.com")
    r = client.post(f"/airlock/invite/{cid}", data={"forms": "both", "ttl_days": "14"})
    assert r.status_code == 302, r.data
    inv = app_db.list_intake_invitations()[0]
    page = client.get(r.headers["Location"]).data.decode()
    link = re.search(r'id="al-link">([^<]+)<', page).group(1).strip()
    token = link.split("#", 1)[1]
    assert token == inv["token"]

    # The server holds no name, email, token or PIN
    with open(airlock["store"].path, "rb") as f:
        raw_db = f.read()
    for secret in (b"Ada", b"ada@example.com", token.encode(), inv["pin"].encode()):
        assert secret not in raw_db

    # The client's browser
    payload = fx.intake_payload(additional_info="Stress at work.")
    assert _browser_submit(airlock["public"], token, inv["pin"], "intake", payload)[0] == 201
    assert _browser_submit(airlock["public"], token, inv["pin"], "consent",
                           fx.consent_payload())[0] == 201
    # the server's copy is ciphertext
    subs = airlock["store"].submissions()
    assert len(subs) == 2 and all(b"Lovelace" not in s["envelope"].encode() for s in subs)

    # Back in EdgeCase: check, review, import
    r = client.post("/airlock/check")
    assert "checked=2" in r.headers["Location"]
    review = client.get(f"/airlock/review/{inv['id']}").data.decode()
    assert "Lovelace" in review and "Stress at work." in review
    r = client.post(f"/airlock/review/{inv['id']}/import")
    assert r.status_code == 302, r.data
    assert r.headers["Location"].endswith(f"/client/{cid}")
    assert app_db.get_client(cid)["file_number"] == "E2E-001"
    assert "Stress at work." in app_db.get_profile_entry(cid)["additional_info"]

    # Submissions removed from the server; the link is spent, and says the
    # forms arrived rather than "contact your therapist"
    assert airlock["store"].submissions() == []
    status, body = _post(airlock["public"] + "/i/unlock", {"token": token, "pin": inv["pin"]})
    assert status == 410 and body["error"] == "received"


def test_revoke_reaches_the_real_server(client, app_db, airlock):
    app_db.set_setting("airlock_server_url", airlock["admin"])
    app_db.set_setting("airlock_public_url", airlock["public"])
    app_db.set_setting("airlock_admin_key", airlock["key"])
    cfg = airlock_config.default_config()
    cfg["consent_text"] = "I agree."
    airlock_config.save_config(app_db, cfg)
    client.post(f"/airlock/invite/{fx.a_client(app_db)}",
                data={"forms": "both", "ttl_days": "14"})
    inv = app_db.list_intake_invitations()[0]
    r = client.post(f"/airlock/invitations/{inv['id']}/revoke")
    assert "msg=revoked" in r.headers["Location"]
    status, _ = _post(airlock["public"] + "/i/unlock", {"token": inv["token"], "pin": inv["pin"]})
    assert status == 410


def test_wrong_admin_key_is_reported(client, app_db, airlock):
    app_db.set_setting("airlock_server_url", airlock["admin"])
    app_db.set_setting("airlock_admin_key", "not-the-key")
    r = client.post("/api/airlock_test", json={})
    assert r.status_code == 502 and "refused the admin key" in r.get_json()["error"]


# ---------------------------------------------------------------------------
# The client pages (airlock/static): the real page code against this side
# ---------------------------------------------------------------------------

STATIC = AIRLOCK_REPO / "airlock" / "static"

PAGE_CRYPTO_JS = r"""
import { readFileSync } from 'node:fs';
import { buildAad, encryptEnvelope, tokenHash } from './crypto.js';
import { consentBlocks } from './consent.js';
const a = JSON.parse(readFileSync(0, 'utf8'));
const aad = buildAad(await tokenHash(a.token), a.form, a.cv, a.consentv);
console.log(JSON.stringify({
  hash: await tokenHash(a.token),
  aad: Buffer.from(aad).toString('base64'),
  envelope: await encryptEnvelope(a.plaintext, a.pub, a.kid, aad),
  blocks: consentBlocks(a.consent),
}));
"""


def _run_page_modules(tmp_path, **args):
    for name in ("crypto.js", "consent.js", "mlkem768.js"):
        (tmp_path / name).write_text((STATIC / name).read_text())
    script = tmp_path / "page.mjs"
    script.write_text(PAGE_CRYPTO_JS)
    out = subprocess.run(["node", str(script)], input=json.dumps(args), capture_output=True,
                         text=True, timeout=30, check=True)
    return json.loads(out.stdout)


def _give_old_key(app_db):
    """The state of a database from before the hybrid envelope."""
    kid, pem, public = ac.generate_keypair(hybrid=False)
    app_db.set_setting("airlock_keys", json.dumps({kid: {
        "private_pem": pem, "public": public, "created_at": 1, "retired_at": None}}))
    app_db.set_setting("airlock_active_key_id", kid)
    return kid


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.parametrize("hybrid", [True, False], ids=["hybrid", "p256"])
def test_page_crypto_module_is_opened_by_edgecase(app_db, tmp_path, hybrid):
    """Not a copy of the browser code: the page's own crypto.js file, run in
    Node's WebCrypto. Token hash and AAD bytes must equal this side's, and
    the envelope must open with the private key."""
    kid, pem, public = ac.generate_keypair(hybrid=hybrid)
    app_db.airlock_private_keys = lambda: {kid: pem}
    token = ac.new_token()
    consent = "# Consent\n\nFirst line\nsecond line\n\n- Fees apply\n* 24h notice\n## Privacy\nKept."
    text = json.dumps(fx.consent_payload(consent_text=consent), ensure_ascii=False)
    out = _run_page_modules(tmp_path, token=token, form="consent", cv="c0ffee",
                            consentv="beef", plaintext=text, pub=public, kid=kid,
                            consent=consent)
    assert out["hash"] == ac.token_hash(token)
    aad = ac.build_aad(ac.token_hash(token), "consent", "c0ffee", "beef")
    assert base64.b64decode(out["aad"]) == aad
    plain = ac.decrypt_envelope(out["envelope"], app_db.airlock_private_keys(), aad)
    assert plain.decode() == text
    assert json.loads(out["envelope"])["v"] == (2 if hybrid else 1)
    # wrong form in the AAD: refused
    with pytest.raises(ac.AirLockDecryptError):
        ac.decrypt_envelope(out["envelope"], app_db.airlock_private_keys(),
                            ac.build_aad(ac.token_hash(token), "intake", "c0ffee", "beef"))

    # The client reads the consent in the same structure the signed PDF shows.
    from pdf.airlock_records import _markdown_flowables
    styles = {name: ParagraphStyle(name) for name in ("ALHeading", "ALBody", "ALBullet")}
    kinds = {"ALHeading": "heading", "ALBody": "para", "ALBullet": "bullet"}
    pdf_blocks = [{"kind": kinds[p.style.name], "text": html.unescape(p.text)}
                  for p in _markdown_flowables(consent, styles)]
    assert out["blocks"] == pdf_blocks


MANY_JS = r"""
import { readFileSync } from 'node:fs';
import { encryptEnvelope } from './crypto.js';
import { ml_kem768 } from './mlkem768.js';
// On stdin: a hundred keys are too long for a Linux command line.
const keys = JSON.parse(readFileSync(0, 'utf8'));
const out = [];
for (const [kid, pub] of keys) {
  out.push(await encryptEnvelope('form ' + kid, pub, kid, new TextEncoder().encode('aad')));
}
const refused = [];
for (const make of [(b) => { b[66] = 255; b[67] = 255; }, (b) => { b.fill(255, 65); }]) {
  const raw = new Uint8Array(Buffer.from(keys[0][1], 'base64url'));
  make(raw);
  try {
    await encryptEnvelope('x', Buffer.from(raw).toString('base64url'), 'k', new Uint8Array(1));
    refused.push(false);
  } catch (_e) { refused.push(true); }
}
// and the other direction: a key made by the browser library
const seed = new Uint8Array(64).fill(7);
console.log(JSON.stringify({ out, refused,
  pub: Buffer.from(ml_kem768.keygen(seed).publicKey).toString('hex') }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_two_mlkem_libraries_agree(tmp_path):
    """The page's ML-KEM (noble) and this side's (cryptography) are separate
    implementations. A hundred fresh keys, a key pair from the same seed, and
    a damaged public key refused by the page."""
    from cryptography.hazmat.primitives.asymmetric import mlkem
    for name in ("crypto.js", "mlkem768.js"):
        (tmp_path / name).write_text((STATIC / name).read_text())
    script = tmp_path / "many.mjs"
    script.write_text(MANY_JS)
    keys = [ac.generate_keypair() for _ in range(100)]
    result = json.loads(subprocess.run(
        ["node", str(script)],
        input=json.dumps([[kid, public] for kid, _, public in keys]),
        capture_output=True, text=True, timeout=60, check=True).stdout)
    for (kid, pem, _), envelope in zip(keys, result["out"], strict=True):
        assert ac.decrypt_envelope(envelope, {kid: pem}, b"aad") == b"form " + kid.encode()
    assert result["refused"] == [True, True]
    same = mlkem.MLKEM768PrivateKey.from_seed_bytes(b"\x07" * 64)
    assert same.public_key().public_bytes_raw().hex() == result["pub"]


def test_page_validation_matches_import_rules():
    """The page refuses what import would refuse (a sent form cannot be sent
    again), so its rules must not drift from core/airlock_import."""
    from core import airlock_import as ai
    app = (STATIC / "app.js").read_text()

    def js_regex(name):
        m = re.search(rf"const {name} = /(.+)/(i?);\n", app)
        assert m, name
        return m.group(1), m.group(2)

    assert js_regex("EMAIL") == (ai._EMAIL.pattern, "")
    assert js_regex("PHONE") == (ai._PHONE.pattern, "i") and ai._PHONE.flags & re.I
    assert f"const PHONE_DIGITS = [{ai.PHONE_MIN_DIGITS}, {ai.PHONE_MAX_DIGITS}];" in app
    assert f"const MAX_TYPED_NAME = {ai.MAX_TYPED_NAME};" in app
    assert ("const CONTACT_FIELDS = ['email', 'phone', 'home_phone', 'work_phone'];" in app
            and set(ai.CONTACT_FIELDS) == {"email", "phone", "home_phone", "work_phone"})
    assert "const TEXTABLE = { cell: 'phone', home: 'home_phone', work: 'work_phone' };" in app
    assert ai.TEXTABLE == {"cell": "phone", "home": "home_phone", "work": "work_phone"}
    assert ai.CALLABLE == {"email": "email", "call_cell": "phone", "call_home": "home_phone",
                           "call_work": "work_phone"}
    assert re.search(r"const CALLABLE = \{ email: 'email', call_cell: 'phone', "
                     r"call_home: 'home_phone',\s+call_work: 'work_phone' \};", app)
    for key, (max_len, _kind) in ai.GUARDIAN_FIELDS.items():
        assert re.search(rf"\['{key}', '[^']+', '\w+', {max_len},", app), key


def test_server_form_is_the_import_field_list():
    """The server renders the form, EdgeCase imports it: same fields, same
    Profile order, same kinds and lengths, same choice values."""
    from core import airlock_import as ai
    sys.path.insert(0, str(AIRLOCK_REPO))
    try:
        from airlock import validation as v
    finally:
        sys.path.remove(str(AIRLOCK_REPO))
    kinds = {"text": "line", "textarea": "multiline", "tel": "phone", "email": "email",
             "date": "date", "choice": "choice"}
    assert [f[0] for f in v.FIELDS] == list(ai.INTAKE_FIELDS)
    for name, kind, max_len, _label, _section in v.FIELDS:
        assert (max_len, kinds[kind]) == ai.INTAKE_FIELDS[name][:2], name
    assert {n: {c for c, _ in opts} for n, opts in v.CHOICES.items()} == \
        {n: set(labels) for n, labels in ai.CHOICE_LABELS.items()}
    assert set(v.REQUIRED) == {"first_name", "last_name"}


# ---------------------------------------------------------------------------
# A real browser: Chromium fills in the forms; EdgeCase imports them
# ---------------------------------------------------------------------------

@pytest.fixture
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except sync_api.Error as e:
            pytest.skip(f"Chromium not available: {e}")
        yield b
        b.close()


def _page(browser):
    """A page that records every console error and uncaught exception;
    CSP and Trusted Types violations arrive as console errors."""
    page = browser.new_page()
    page.problems = []
    page.on("console", lambda m: page.problems.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page.problems.append(str(e)))
    return page


def _configure(app_db, airlock, website="maplestreet.example", **cfg_changes):
    app_db.set_setting("website", website)
    app_db.set_setting("airlock_server_url", airlock["admin"])
    app_db.set_setting("airlock_public_url", airlock["public"])
    app_db.set_setting("airlock_admin_key", airlock["key"])
    app_db.set_setting("file_number_format", "manual")
    app_db.set_setting("practice_name", "Maple Street Therapy")
    app_db.set_setting("therapist_name", "Jordan Example")
    cfg = airlock_config.default_config()
    cfg["consent_text"] = ("# Consent to Treatment\n\nI agree to psychotherapy.\n\n"
                           "- Fees are due at each session\n- 24 hours' notice to cancel")
    for k, v in cfg_changes.items():
        cfg[k] = v
    airlock_config.save_config(app_db, cfg)
    return cfg


def _issue(client, app_db, file_number="WEB", **form):
    cid = fx.a_client(app_db, first="New", last="Client", file_number=file_number)
    data = {"forms": "both", "ttl_days": "14"}
    data.update(form)
    r = client.post(f"/airlock/invite/{cid}", data=data)
    assert r.status_code == 302, r.data
    return app_db.list_intake_invitations()[0]


def _unlock(page, airlock, inv):
    page.goto(f"{airlock['public']}/i#{inv['token']}")
    page.fill("#pin", inv["pin"])
    page.click("button:has-text('Continue')")


def _fill_adult(page):
    page.fill("#f-first_name", "Ada")
    page.fill("#f-last_name", "Lovelace")
    page.fill("#f-date_of_birth", "1990-12-10")
    page.fill("#f-address", "12 Analytical Way\nOttawa ON")
    page.fill("#f-phone", "613-555-0101")
    page.fill("#f-email", "ada@example.com")
    page.check("#f-text_number-cell")
    page.check("#f-preferred_contact-text")
    page.fill("#f-emergency_contact_name", "Charles Babbage")
    page.fill("#f-emergency_contact_phone", "613-555-0102")


def _import(client, app_db, inv):
    r = client.post("/airlock/check")
    assert r.status_code == 302, r.data
    r = client.post(f"/airlock/review/{inv['id']}/import")
    assert r.status_code == 302, r.data
    cid = int(re.search(r"/client/(\d+)", r.headers["Location"]).group(1))
    assert cid == inv["client_id"]
    return cid


def _open_submissions(app_db, airlock):
    """{form: payload} for what is on the server, opened with EdgeCase's key."""
    out = {}
    for s in airlock["store"].submissions():
        aad = ac.build_aad(s["token_hash"], s["form"], s["config_version"],
                           s["consent_version"])
        out[s["form"]] = json.loads(ac.decrypt_envelope(
            s["envelope"], app_db.airlock_private_keys(), aad))
    return out


def test_browser_fills_both_forms_and_edgecase_imports(client, app_db, airlock, browser):
    cfg = _configure(app_db, airlock)
    inv = _issue(client, app_db)
    page = _page(browser)

    _unlock(page, airlock, inv)
    page.wait_for_selector("#intake-form")
    assert "Maple Street Therapy" in page.inner_text("#letterhead")
    assert "Jordan Example" in page.inner_text("#letterhead")
    headings = page.locator("#intake-form h3").all_inner_texts()
    assert headings[:4] == ["About you", "How to reach you", "Emergency contact",
                            "A little more"]
    assert page.inner_text(".step") == "Form 1 of 2"

    _fill_adult(page)
    page.fill("#f-gender", "she/her")
    page.fill("#f-additional_info", "Stress at work.\nTrouble sleeping.")
    page.check("#agreed")
    page.fill("#typed_name", "Ada Lovelace")
    # An email import would refuse is stopped here, before anything is sent.
    page.fill("#f-email", "ada@example")
    page.click("button:has-text('Send intake form')")
    assert page.eval_on_selector("#f-email", "el => el.validationMessage")
    assert airlock["store"].submissions() == []
    page.fill("#f-email", "ada@example.com")
    page.click("button:has-text('Send intake form')")

    page.wait_for_selector("#consent-form")
    assert page.inner_text(".consent-text h3") == "Consent to Treatment"
    assert page.locator(".consent-text li").count() == 2
    page.check("#agreed")
    page.fill("#typed_name", "Ada Lovelace")
    page.click("button:has-text('Send consent form')")
    page.wait_for_selector("h2:has-text('Thank you')")
    assert "Maple Street Therapy" in page.inner_text("main")
    link = page.locator("main a")
    assert link.inner_text() == "Return to maplestreet.example"
    assert link.get_attribute("href") == "https://maplestreet.example/"
    assert "noreferrer" in link.get_attribute("rel")
    assert page.problems == []

    # What the browser encrypted is exactly what EdgeCase expects
    subs = _open_submissions(app_db, airlock)
    intake, consent = subs["intake"], subs["consent"]
    assert list(intake["fields"]) == list(ai.INTAKE_FIELDS)
    assert intake["fields"]["work_phone"] == "" and intake["fields"]["gender"] == "she/her"
    assert intake["fields"]["address"] == "12 Analytical Way\nOttawa ON"
    assert intake["fields"]["text_number"] == "cell"
    assert "questions" not in intake
    assert intake["guardians"] == []
    assert intake["attestation"] == {"typed_name": "Ada Lovelace", "agreed": True}
    assert consent["consent_text"] == cfg["consent_text"]

    cid = _import(client, app_db, inv)
    profile = app_db.get_profile_entry(cid)
    assert app_db.get_client(cid)["first_name"] == "Ada"
    assert profile["content"] == "she/her" and profile["preferred_contact"] == "text"
    assert profile["text_number"] == "cell"
    assert "Trouble sleeping." in profile["additional_info"]
    assert airlock["store"].submissions() == []


def _versions(airlock):
    return [json.loads(s["envelope"])["v"] for s in airlock["store"].submissions()]


def test_browser_a_link_from_before_the_hybrid_key_still_works(client, app_db, airlock,
                                                               browser):
    """A link sent before the update is filled in after it, next to a new
    one. Each gets its own kind of encryption and both are imported."""
    _configure(app_db, airlock)
    old_kid = _give_old_key(app_db)
    keep = app_db.airlock_ensure_keypair
    app_db.airlock_ensure_keypair = lambda: old_kid          # EdgeCase before the update
    old = _issue(client, app_db, file_number="OLD", forms="intake")
    app_db.airlock_ensure_keypair = keep
    new = _issue(client, app_db, file_number="NEW", forms="intake")
    assert old["key_id"] == old_kid != new["key_id"]

    def fill(inv):
        page = _page(browser)
        _unlock(page, airlock, inv)
        page.wait_for_selector("#intake-form")
        _fill_adult(page)
        page.check("#agreed")
        page.fill("#typed_name", "Ada Lovelace")
        page.click("button:has-text('Send intake form')")
        page.wait_for_selector("h2:has-text('Thank you')")
        assert page.problems == []

    fill(old)
    assert _versions(airlock) == [1]
    fill(new)
    assert sorted(_versions(airlock)) == [1, 2]
    for inv in (old, new):
        _import(client, app_db, inv)
        assert app_db.get_client(inv["client_id"])["first_name"] == "Ada"


def test_browser_that_cannot_load_the_encryption_says_so_first(client, app_db, airlock,
                                                                browser):
    """Before the PIN, not after the whole form has been typed."""
    _configure(app_db, airlock)
    inv = _issue(client, app_db)
    page = _page(browser)
    page.route("**/static/mlkem768.js", lambda route: route.abort())
    page.goto(f"{airlock['public']}/i#{inv['token']}")
    page.wait_for_selector("h2:has-text('Please reload this page')")
    assert page.locator("#pin").count() == 0


def test_browser_minor_intake_with_two_guardians(client, app_db, airlock, browser):
    _configure(app_db, airlock, website="javascript:alert(1)")   # never becomes a link
    inv = _issue(client, app_db, forms="intake", is_minor="1")
    page = _page(browser)
    _unlock(page, airlock, inv)
    page.wait_for_selector("#intake-form")
    assert page.locator(".step").count() == 0          # one form, no "1 of 2"
    assert page.is_hidden("#guardian-2")
    _fill_adult(page)
    page.fill("#f-g1-name", "Grace Hopper")
    page.fill("#f-g1-phone", "613-555-0199")
    page.check("#has-guardian-2")
    assert page.is_visible("#guardian-2")
    page.check("#agreed")
    page.fill("#typed_name", "Grace Hopper")
    page.click("button:has-text('Send intake form')")
    # the second guardian's name becomes required once they are added
    assert page.eval_on_selector("#f-g2-name", "el => el.validationMessage")
    page.fill("#f-g2-name", "Alan Turing")
    page.click("button:has-text('Send intake form')")
    page.wait_for_selector("h2:has-text('Thank you')")
    assert page.locator("main a").count() == 0
    assert page.problems == []

    intake = _open_submissions(app_db, airlock)["intake"]
    assert [g["name"] for g in intake["guardians"]] == ["Grace Hopper", "Alan Turing"]
    cid = _import(client, app_db, inv)
    profile = app_db.get_profile_entry(cid)
    assert profile["guardian1_name"] == "Grace Hopper" and profile["guardian2_name"] == "Alan Turing"
    assert profile["is_minor"] == 1


def test_browser_refusals(client, app_db, airlock, browser):
    """No link, a wrong PIN, and a form changed mid-fill: the client is told
    plainly, and nothing reaches the server."""
    cfg = _configure(app_db, airlock)
    inv = _issue(client, app_db, forms="intake")
    page = _page(browser)

    page.goto(f"{airlock['public']}/i")
    page.wait_for_selector("h2:has-text('Please use your link')")

    page.goto(f"{airlock['public']}/i#{inv['token']}")
    page.fill("#pin", "000000" if inv["pin"] != "000000" else "111111")
    page.click("button:has-text('Continue')")
    page.wait_for_selector(".notice--error:not([hidden])")
    assert "not valid" in page.inner_text(".notice--error")

    page.fill("#pin", inv["pin"])
    page.click("button:has-text('Continue')")
    page.wait_for_selector("#intake-form")
    # The practitioner edits the form while the client is filling it in
    cfg["consent_text"] += "\n\nA new paragraph."
    airlock_config.save_config(app_db, cfg)
    ac_client = airlock_client.client_from_settings(app_db)
    ac_client.put_config(airlock_config.build_bundle(app_db, airlock_config.load_config(app_db),
                                                     str(AIRLOCK_REPO)))
    _fill_adult(page)
    page.check("#agreed")
    page.fill("#typed_name", "Ada Lovelace")
    page.click("button:has-text('Send intake form')")
    page.wait_for_selector("button:has-text('Reload the page')")
    assert "updated while you were filling it in" in page.inner_text(".notice--error")
    assert airlock["store"].submissions() == []
    # console errors here are the 401 and 409 responses themselves
    assert all("status of 40" in p for p in page.problems), page.problems


def test_browser_offers_only_contact_choices_the_client_filled_in(client, app_db, airlock,
                                                                   browser):
    _configure(app_db, airlock)
    inv = _issue(client, app_db, forms="intake")
    page = _page(browser)
    _unlock(page, airlock, inv)
    page.wait_for_selector("#intake-form")

    def offered(field):
        return [el.get_attribute("data-value")
                for el in page.locator(f"#f-{field} label.radio:visible").all()]

    assert offered("text_number") == ["none"]
    assert offered("preferred_contact") == []
    assert page.is_visible("#f-preferred_contact .choice-hint")

    page.fill("#f-home_phone", "613-555-0199")
    page.fill("#f-email", "ada@example.com")
    assert offered("text_number") == ["home", "none"]
    assert offered("preferred_contact") == ["email", "call_home"]
    assert page.is_hidden("#f-preferred_contact .choice-hint")

    page.check("#f-text_number-home")
    assert offered("preferred_contact") == ["email", "call_home", "text"]
    page.check("#f-preferred_contact-text")

    # Clearing the home phone withdraws both choices that depended on it
    page.fill("#f-home_phone", "")
    assert offered("text_number") == ["none"]
    assert not page.is_checked("#f-text_number-home")
    assert offered("preferred_contact") == ["email"]
    assert not page.is_checked("#f-preferred_contact-text")

    page.fill("#f-home_phone", "613-555-0199")
    page.check("#f-text_number-home")
    page.check("#f-preferred_contact-text")
    page.fill("#f-first_name", "Ada")
    page.fill("#f-last_name", "Lovelace")
    page.check("#agreed")
    page.fill("#typed_name", "Ada Lovelace")
    page.click("button:has-text('Send intake form')")
    page.wait_for_selector("h2:has-text('Thank you')")
    assert page.problems == []

    cid = _import(client, app_db, inv)
    profile = app_db.get_profile_entry(cid)
    assert (profile["text_number"], profile["preferred_contact"]) == ("home", "text")
    assert not profile["date_of_birth"] and not profile["emergency_contact_name"]


def test_browser_revoke_uses_the_app_modal(client, app_db, airlock, browser):
    """EdgeCase's own invitation page, with its real stylesheets, in Chromium:
    Revoke opens the app's modal (no browser dialog), Cancel and Escape close
    it, and confirming submits the revoke."""
    _configure(app_db, airlock)
    inv = _issue(client, app_db)
    page = _page(browser)
    dialogs = []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))

    # Chromium's route callbacks run outside Flask's context, so the page and
    # every file it loads are fetched first, and the form post it makes is
    # recorded here and replayed to EdgeCase afterwards.
    path = f"/airlock/invitations/{inv['id']}"
    html = client.get(path).data.decode()
    files = {path: (html.encode(), "text/html; charset=utf-8")}
    for ref in set(re.findall(r'(?:href|src)="(/static/[^"]+)"', html)):
        r = client.get(ref)
        files[ref] = (r.data, r.headers.get("Content-Type"))
    posts = []

    def serve(route):
        req = route.request
        url_path = req.url.removeprefix("http://edgecase.test")
        if req.method == "HEAD":        # base.html checks the server is up first
            route.fulfill(status=200, body="")
        elif req.method == "POST":
            posts.append((url_path, req.post_data, req.headers.get("content-type")))
            route.fulfill(status=200, body="posted", content_type="text/plain")
        elif url_path in files:
            body, ctype = files[url_path]
            route.fulfill(status=200, body=body, content_type=ctype)
        else:
            route.fulfill(status=404, body="")

    page.route("http://edgecase.test/**", serve)
    page.goto(f"http://edgecase.test{path}")
    assert page.is_hidden("#al-confirm-modal")

    page.click("button:has-text('Revoke')")
    assert page.is_visible("#al-confirm-modal")
    assert page.inner_text("#al-confirm-title") == "Revoke Invitation"
    page.click("#al-confirm-modal button:has-text('Cancel')")
    assert page.is_hidden("#al-confirm-modal")
    page.click("button:has-text('Revoke')")
    page.keyboard.press("Escape")
    assert page.is_hidden("#al-confirm-modal")
    page.wait_for_timeout(200)
    assert posts == []

    page.click("button:has-text('Revoke')")
    with page.expect_response(lambda r: r.request.method == "POST"):
        page.click("#al-confirm-ok")
    assert [p[0] for p in posts] == [f"/airlock/invitations/{inv['id']}/revoke"]
    r = client.post(posts[0][0], data=posts[0][1], content_type=posts[0][2])
    assert "msg=revoked" in r.headers["Location"]
    assert app_db.get_intake_invitation(inv["id"])["status"] == "revoked"
    assert dialogs == []


def test_browser_marks_required_fields_not_optional_ones(client, app_db, airlock, browser):
    _configure(app_db, airlock)
    inv = _issue(client, app_db, file_number="WEB-R")
    page = _page(browser)
    page.goto(f"{airlock['public']}/i#{inv['token']}")
    page.wait_for_selector("#pin")
    assert page.inner_text(".brand").lower() == "secure client forms"
    assert "separately" not in page.inner_text("#pin-help")
    page.fill("#pin", inv["pin"])
    page.click("button:has-text('Continue')")
    page.wait_for_selector("#intake-form")
    for name in ("first_name", "last_name"):
        assert page.inner_text(f"label[for=f-{name}]").endswith("(required)")
    for name in ("middle_name", "date_of_birth", "gender", "email", "emergency_contact_name"):
        label = page.inner_text(f"label[for=f-{name}]")
        assert "(required)" not in label and "(optional)" not in label, name
    assert page.inner_text("label[for=typed_name]").endswith("(required)")
    assert "at least one way to reach you" in page.inner_text("#intake-form")
    assert page.problems == []


def test_browser_tidies_phone_numbers_and_flags_short_ones(client, app_db, airlock, browser):
    _configure(app_db, airlock)
    inv = _issue(client, app_db, file_number="WEB-P")
    page = _page(browser)
    _unlock(page, airlock, inv)
    page.wait_for_selector("#intake-form")
    _fill_adult(page)
    # formatted like the Client Profile when the client leaves the field
    page.fill("#f-phone", "+16132219737")
    page.fill("#f-work_phone", "613.555.0100 x12")
    page.fill("#f-home_phone", "613123456")
    page.click("#f-first_name")
    assert page.input_value("#f-phone") == "(613) 221-9737"
    assert page.input_value("#f-work_phone") == "(613) 555-0100 x12"
    # a short number is flagged right away, beside the field
    assert page.is_visible("#f-home_phone-error")
    assert "area code" in page.inner_text("#f-home_phone-error")
    assert page.get_attribute("#f-home_phone", "aria-invalid") == "true"
    page.check("#agreed")
    page.fill("#typed_name", "Ada Lovelace")
    page.click("button:has-text('Send intake form')")
    assert airlock["store"].submissions() == []
    # fixing it clears the message; typing again doesn't reformat mid-number
    page.fill("#f-home_phone", "6131234567")
    assert page.is_hidden("#f-home_phone-error")
    page.click("#f-first_name")
    assert page.input_value("#f-home_phone") == "(613) 123-4567"
    page.click("button:has-text('Send intake form')")
    page.wait_for_selector("#consent-form")
    assert _open_submissions(app_db, airlock)["intake"]["fields"]["phone"] == "(613) 221-9737"
    assert page.problems == []


# ---------------------------------------------------------------------------
# 2026-11-11 review of the form page
# ---------------------------------------------------------------------------

def _lose_first_reply(page):
    """The next submit reaches the server, but its reply never reaches the
    page (a phone on a weak signal). Later submits go through normally."""
    state = {"lost": False}

    def handler(route):
        if state["lost"]:
            route.continue_()
            return
        state["lost"] = True
        route.fetch()
        route.abort()
    page.unroute("**/i/submit")
    page.route("**/i/submit", handler)


def test_browser_resend_after_a_lost_reply_moves_on(client, app_db, airlock, browser):
    """The retry used to be told "This link is no longer active... contact
    your therapist", with the Send button disabled, although the form was
    safely on the server."""
    _configure(app_db, airlock)
    inv = _issue(client, app_db)
    page = _page(browser)
    _unlock(page, airlock, inv)
    page.wait_for_selector("#intake-form")
    _fill_adult(page)
    page.check("#agreed")
    page.fill("#typed_name", "Ada Lovelace")
    _lose_first_reply(page)
    page.click("button:has-text('Send intake form')")
    page.wait_for_selector(".notice--error:not([hidden])")
    assert "reach the server" in page.inner_text(".notice--error")
    assert len(airlock["store"].submissions()) == 1
    page.click("button:has-text('Send intake form')")
    page.wait_for_selector("#consent-form")                 # on to the next form
    page.check("#agreed")
    page.fill("#typed_name", "Ada Lovelace")
    _lose_first_reply(page)                                 # and again on the last form
    page.click("button:has-text('Send consent form')")
    page.wait_for_selector(".notice--error:not([hidden])")
    page.click("button:has-text('Send consent form')")
    page.wait_for_selector("h2:has-text('Thank you')")
    assert sorted(s["form"] for s in airlock["store"].submissions()) == ["consent", "intake"]
    _import(client, app_db, inv)


def test_browser_reopening_a_finished_link_says_the_forms_arrived(client, app_db, airlock,
                                                                  browser):
    _configure(app_db, airlock)
    inv = _issue(client, app_db, forms="intake")
    page = _page(browser)
    _unlock(page, airlock, inv)
    page.wait_for_selector("#intake-form")
    _fill_adult(page)
    page.check("#agreed")
    page.fill("#typed_name", "Ada Lovelace")
    page.click("button:has-text('Send intake form')")
    page.wait_for_selector("h2:has-text('Thank you')")
    again = _page(browser)
    _unlock(again, airlock, inv)
    again.wait_for_selector("h2:has-text('Thank you')")
    text = again.inner_text("main")
    assert "already been received" in text and "contact your therapist" not in text


def test_browser_spaces_are_not_an_answer(client, app_db, airlock, browser):
    """A required field or a signature holding only spaces passed the page,
    was sent, and was then refused by import, with the link already spent."""
    _configure(app_db, airlock)
    inv = _issue(client, app_db)
    page = _page(browser)
    _unlock(page, airlock, inv)
    page.wait_for_selector("#intake-form")
    _fill_adult(page)
    page.check("#agreed")
    page.fill("#f-first_name", "   ")
    page.fill("#typed_name", "Ada Lovelace")
    page.click("button:has-text('Send intake form')")
    page.wait_for_timeout(700)
    assert airlock["store"].submissions() == []
    assert page.eval_on_selector("#f-first_name", "el => el.validationMessage")
    page.fill("#f-first_name", "Ada")
    page.fill("#typed_name", "  ")
    page.click("button:has-text('Send intake form')")
    page.wait_for_timeout(700)
    assert airlock["store"].submissions() == []
    assert page.eval_on_selector("#typed_name", "el => el.validationMessage")
    page.fill("#typed_name", "Ada Lovelace")
    page.click("button:has-text('Send intake form')")
    page.wait_for_selector("#consent-form")
    page.check("#agreed")
    page.fill("#typed_name", "   ")
    page.click("button:has-text('Send consent form')")
    page.wait_for_timeout(700)
    assert len(airlock["store"].submissions()) == 1
    assert page.eval_on_selector("#typed_name", "el => el.validationMessage")
    page.fill("#typed_name", "Ada Lovelace")
    page.click("button:has-text('Send consent form')")
    page.wait_for_selector("h2:has-text('Thank you')")
    _import(client, app_db, inv)


def test_browser_a_second_guardian_added_then_removed_does_not_block(client, app_db, airlock,
                                                                    browser):
    """Something invalid typed for a second guardian, then the box unticked:
    the hidden field still failed its check, so Send did nothing at all and
    showed no message."""
    _configure(app_db, airlock)
    inv = _issue(client, app_db, forms="intake", is_minor="1")
    page = _page(browser)
    _unlock(page, airlock, inv)
    page.wait_for_selector("#intake-form")
    _fill_adult(page)
    page.fill("#f-g1-name", "Grace Hopper")
    page.check("#has-guardian-2")
    page.fill("#f-g2-name", "Alan Turing")
    page.fill("#f-g2-email", "alan@")
    page.fill("#f-g2-phone", "555")
    page.uncheck("#has-guardian-2")
    page.check("#agreed")
    page.fill("#typed_name", "Grace Hopper")
    page.click("button:has-text('Send intake form')")
    page.wait_for_selector("h2:has-text('Thank you')")
    assert page.problems == []
    intake = _open_submissions(app_db, airlock)["intake"]
    assert [g["name"] for g in intake["guardians"]] == ["Grace Hopper"]
    _import(client, app_db, inv)


def test_browser_accepts_a_long_international_number(client, app_db, airlock, browser):
    """Numbers run to 15 digits; the page and import stopped at 12, so a
    German or Chinese mobile (13) could not be given at all."""
    _configure(app_db, airlock)
    inv = _issue(client, app_db, forms="intake")
    page = _page(browser)
    _unlock(page, airlock, inv)
    page.wait_for_selector("#intake-form")
    _fill_adult(page)
    page.fill("#f-emergency_contact_phone", "+49 1512 3456789")
    page.fill("#f-work_phone", "+1234567890123456")            # 16 digits: not a number
    page.check("#agreed")
    page.fill("#typed_name", "Ada Lovelace")
    page.click("button:has-text('Send intake form')")
    page.wait_for_timeout(700)
    assert airlock["store"].submissions() == []
    assert page.eval_on_selector("#f-work_phone", "el => el.validationMessage")
    assert not page.eval_on_selector("#f-emergency_contact_phone", "el => el.validationMessage")
    page.fill("#f-work_phone", "")
    page.click("button:has-text('Send intake form')")
    page.wait_for_selector("h2:has-text('Thank you')")
    cid = _import(client, app_db, inv)
    assert app_db.get_profile_entry(cid)["emergency_contact_phone"] == "+49 1512 3456789"
