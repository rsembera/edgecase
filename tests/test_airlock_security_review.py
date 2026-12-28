"""What the security reviews of 2026-12-28 found (Fable and Gemini, working
separately), as tests. See notes/Outside_Review_2026-12.md."""
import http.server
import json
import threading

import pytest

from core import airlock_client, config
from core import airlock_crypto as ac
from core import airlock_import as ai
from tests import test_airlock_import as fx


def _issue(client, db, forms="intake"):
    cid = fx.a_client(db, email="ada@example.com")
    r = client.post(f"/airlock/invite/{cid}", data={"forms": forms, "ttl_days": "14"})
    assert r.status_code == 302
    return db.list_intake_invitations(include_closed=True)[0]


def test_a_form_opens_only_with_its_invitations_own_key(client, app_db, airlock_server):
    """A changed row on the server points a new link at an old P-256-only key.
    The unaltered page then encrypts without ML-KEM, and EdgeCase, which still
    held that key, used to import the result without a word."""
    inv = _issue(client, app_db)
    kid, pem, public = ac.generate_keypair(hybrid=False)
    keys = app_db._airlock_keys()
    keys[kid] = {"private_pem": pem, "public": public, "created_at": 1, "retired_at": None}
    app_db._save_airlock_keys(keys)
    cfg = airlock_server.config
    aad = ac.build_aad(inv["token_hash"], "intake", cfg["config_version"],
                       cfg["consent_version"])
    airlock_server.submissions.append({
        "id": "a" * 32, "token_hash": inv["token_hash"], "form": "intake", "key_id": kid,
        "config_version": cfg["config_version"], "consent_version": cfg["consent_version"],
        "envelope": ac.encrypt_for_testing(json.dumps(fx.intake_payload()).encode(),
                                           public, kid, aad),
        "received_at": fx.RECEIVED})
    page = client.get(f"/airlock/review/{inv['id']}").text
    assert "could not be decrypted" in page and "Import into client file" not in page


def test_import_refuses_forms_swapped_since_the_review(client, app_db, airlock_server):
    inv = _issue(client, app_db)
    airlock_server.submit(inv["token_hash"], "intake", fx.intake_payload(phone="613-555-0101"))
    url = f"/airlock/review/{inv['id']}"

    def reviewed():
        return client.get(url).text.split('name="reviewed" value="')[1].split('"')[0]

    seen = reviewed()
    airlock_server.submissions.clear()
    airlock_server.submit(inv["token_hash"], "intake", fx.intake_payload(phone="613-555-0199"))
    r = client.post(url + "/import", data={"reviewed": seen})
    assert r.status_code == 409 and "Nothing was imported" in r.text and "555-0199" in r.text
    assert app_db.get_intake_invitation(inv["id"])["status"] == "complete"
    assert "/client/" in client.post(url + "/import", data={"reviewed": reviewed()}).location


def test_retired_keys_go_once_nothing_needs_them(client, app_db, airlock_server):
    inv = _issue(client, app_db)
    app_db.airlock_rotate_keypair()
    client.post("/airlock/check")
    assert inv["key_id"] in app_db.airlock_private_keys()
    client.post(f"/airlock/invitations/{inv['id']}/revoke")
    client.post("/airlock/check")
    assert inv["key_id"] not in app_db.airlock_private_keys()


@pytest.mark.parametrize("when", [10 ** 20, -5, 0])
def test_an_impossible_time_of_arrival_still_opens_the_review(client, app_db, airlock_server,
                                                              when):
    inv = _issue(client, app_db)
    airlock_server.submit(inv["token_hash"], "intake", fx.intake_payload(), received_at=when)
    page = client.get(f"/airlock/review/{inv['id']}")
    assert page.status_code == 200 and "no usable time of arrival" in page.text
    assert "Discard" in page.text and "Import into client file" not in page.text


def _serve(reply):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            reply(self)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


def _body(handler, body):
    handler.send_response(200)
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def test_the_admin_key_does_not_follow_a_redirect():
    seen = []
    other, there = _serve(lambda h: (seen.append(h.headers.get("Authorization")),
                                     _body(h, b'{"submissions":[]}')))

    def redirect(h):
        h.send_response(302)
        h.send_header("Location", there + "/x")
        h.send_header("Content-Length", "0")
        h.end_headers()

    first, here = _serve(redirect)
    try:
        with pytest.raises(airlock_client.AirLockConnectionError):
            airlock_client.AirLockClient(here, "k" * 43).list_submissions()
        assert seen == []
    finally:
        first.shutdown()
        other.shutdown()


def test_infinity_in_a_reply_is_a_clean_error():
    srv, url = _serve(lambda h: _body(h, (
        b'{"submissions":[{"id":"a","token_hash":"b","form":"intake","key_id":"c",'
        b'"envelope":"{}","received_at":Infinity}]}')))
    try:
        with pytest.raises(airlock_client.AirLockConnectionError):
            airlock_client.AirLockClient(url, "k" * 43).list_submissions()
    finally:
        srv.shutdown()


@pytest.mark.parametrize("name", ["\u3164", "\u115f\u1160", "\u2800", "\u061c",
                                  "\u2060\u2063", "\u00ad"])
def test_an_invisible_name_is_no_name(name):
    with pytest.raises(ai.AirLockImportError):
        ai.parse_intake(fx.enc(fx.intake_payload(first_name=name)), False)


def test_a_name_on_manage_links_is_never_script(client, app_db):
    """Escaped for HTML, but it sat inside a JavaScript string, where that
    doesn't help. D'Arcy also broke the Delete button."""
    name = "');alert(1)//"
    a = fx.a_client(app_db, first=name, last="One", file_number="C-10")
    b = fx.a_client(app_db, first="D'Arcy", last="Two", file_number="C-11")
    fee = {"base_fee": 50.0, "tax_rate": 0.0, "total_fee": 50.0}
    app_db.create_link_group([a, b], "couples", 50, {a: fee, b: fee})
    page = client.get("/links").text
    handlers = [p.split('"')[0] for p in page.split('onclick="')[1:]]
    assert any(h.startswith("deleteGroup(") for h in handlers)
    assert not any("alert" in h or "Arcy" in h for h in handlers), handlers
    shown = [p.split('"')[0] for p in page.split('data-name="')[1:]]
    assert any("D&#39;Arcy" in s and "alert(1)" in s for s in shown), shown


def test_a_form_is_a_form_whatever_else_its_type_says(client, app_db, monkeypatch):
    from flask_wtf import csrf
    checked = []
    monkeypatch.setattr(csrf.CSRFProtect, "protect", lambda self: checked.append(1))
    client.post("/airlock/check", data="x=1",
                content_type="application/x-www-form-urlencoded; application/json")
    assert checked
    checked.clear()
    client.post("/api/airlock_settings", json={}, content_type="application/json; charset=utf-8")
    assert not checked


def test_imported_forms_are_never_on_disk_unencrypted(app_db, tmp_path, monkeypatch):
    """They were written as readable PDFs and encrypted a moment later, which
    leaves the readable copy in the disk's free space."""
    from pathlib import Path
    written = []
    real = Path.write_bytes
    monkeypatch.setattr(Path, "write_bytes",
                        lambda self, data: written.append(data[:5]) or real(self, data))
    monkeypatch.setattr("core.encryption.encrypt_bytes", lambda data, pw: b"SEALED" + data[::-1])
    monkeypatch.setattr(config, "ATTACHMENTS_DIR", tmp_path / "docs")
    inv = fx.complete_invitation(app_db)
    monkeypatch.setattr(app_db, "password", "pw", raising=False)
    monkeypatch.setattr(app_db, "connect", lambda conn=app_db.connect(): conn)
    ai.import_client(app_db, inv["id"], ai.parse_intake(fx.enc(fx.intake_payload()), False),
                     ai.parse_consent(fx.enc(fx.consent_payload())),
                     received_at=fx.RECEIVED, versions={})
    assert written and all(w == b"SEALE" for w in written)
