"""Editing and locked entries: the outside review of 2026-12-28, finding by
finding.

The first part is the reviewer's own test file (ChatGPT, reviewing 139a085),
where 34 of these failed. Two changes: the two-editor test sends the hidden
revision field its forms now carry, and the full-history test looks in the
stored record, not the shortened line made for reading. The second part is
what the fixes themselves need.
"""
import json
import re
import shutil
import subprocess
from io import BytesIO
from pathlib import Path
from datetime import date
import pytest
from tests.test_payment_record_filter import _make_statement, _make_portion
import sqlcipher3

DAY = "2026-06-19"
SESSION = dict(modality="in-person", format="individual", service="Therapy",
               date=DAY, session_time="13:05", duration="50", content="First note",
               base_fee="100", fee="100", tax_rate="0", risk_assessment="none")
PROFILE = dict(first_name="Test", last_name="One", file_number="E01",
               middle_name="", email="one@example.test", preferred_contact="email")
COMM = dict(description="Call", recipient="to_client", comm_type="phone",
            date=DAY, comm_time="13:11", content="Called on Friday")
ITEM = dict(description="Report", item_date=DAY, item_time="14:01", base_price="100",
            fee="100", tax_rate="0", content="Report notes")
ABS = dict(description="Missed", date=DAY, absence_time="09:10", format="individual",
           content="Reschedule", base_fee="100", fee="100", tax_rate="0")
UPLOAD = dict(description="Form", date=DAY, upload_time="09:13", content="Reviewed")
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def cid(app_db):
    return app_db.add_client(dict(PROFILE, type_id=1))


def post(c, path, form):
    result = c.post(path, data=form)
    assert result.status_code == 302, (path, result.status_code, result.data[:120])
    return result


def create(c, db, cid, kind, form):
    path = f"/client/{cid}/{kind}"
    before = {e["id"] for e in db.get_client_entries(cid, kind)}
    post(c, path, form)
    eid, = [e["id"] for e in db.get_client_entries(cid, kind) if e["id"] not in before]
    return eid, f"{path}/{eid}"


def history(db, eid):
    return "\n".join(h["description"] for h in db.get_edit_history(eid))


def files(*names):
    return {"files[]": [(BytesIO(n.encode()), n) for n in names],
            "file_descriptions[]": list(names)}


def test_first_profile_link(client, app_db, cid):
    path = f"/client/{cid}/profile"
    link = "https://example.test/consult"
    assert 'name="meeting_link"' in client.get(path).text
    post(client, path, dict(PROFILE, meeting_link=link))
    saved = app_db.get_profile_entry(cid)["meeting_link"]
    reopened = client.get(path).text
    assert saved == link and link in reopened


def test_control_link_on_edit(client, app_db, cid):
    path = f"/client/{cid}/profile"
    post(client, path, PROFILE)
    link = "https://example.test/consult"
    post(client, path, dict(PROFILE, meeting_link=link))
    row = app_db.get_profile_entry(cid)
    assert row["meeting_link"] == link and "Meeting Link" in history(app_db, row["id"])


def test_duplicate_number_keeps_profile_consistent(client, app_db, cid, monkeypatch):
    app_db.add_client(dict(PROFILE, file_number="E02", type_id=1))
    path = f"/client/{cid}/profile"
    post(client, path, PROFILE)
    before = app_db.get_profile_entry(cid)
    monkeypatch.setitem(client.application.config, "PROPAGATE_EXCEPTIONS", False)
    result = client.post(path, data=dict(PROFILE, file_number="E02", email="new@example.test"))
    after = app_db.get_profile_entry(cid)
    assert app_db.get_client(cid)["file_number"] == "E01"
    assert (after["email"], after["edit_history"], after["locked"]) == (
        before["email"], before["edit_history"], before["locked"]), (
            result.status_code, after["email"], after["edit_history"])
    assert result.status_code < 500


def test_renumber_preserves_payment_ownership(client, app_db, cid, tmp_path):
    from pdf.ledger_report import generate_ledger_report_pdf
    from pypdf import PdfReader
    path = f"/client/{cid}/profile"
    post(client, path, PROFILE)
    pid = _make_portion(app_db, _make_statement(app_db, cid, 137), cid, 137)
    r = client.post("/statements/record-payment", json={
        "portion_id": pid, "payment_amount": 137,
        "allocations": [{"portion_id": pid, "amount": 137}]})
    assert r.get_json()["entry_id"]
    post(client, path, dict(PROFILE, file_number="E03"))
    if app_db.get_client(cid)["file_number"] == "E01":
        return  # A policy freezing the number after payment is also safe here.
    app_db.set_setting("file_number_format", "manual")
    add = client.post("/add_client", data=dict(first_name="Ada", middle_name="",
        last_name="Lovelace", type_id="1", session_offset="0", file_number="E01"))
    assert add.status_code < 500
    second = [c for c in app_db.get_all_clients() if c["file_number"] == "E01"]
    if not second:
        return  # A retired-number policy also prevents this mix-up.
    other, = second
    assert other["id"] != cid
    def record(c):
        file = tmp_path / f"payment-{c['id']}.pdf"
        generate_ledger_report_pdf(app_db, 0, 4_000_000_000, str(file), start_date_str="1970-01-01", end_date_str="2096-10-02",
                                   client=dict(c, name=c["first_name"]+" "+c["last_name"]))
        return "\n".join(p.extract_text() for p in PdfReader(file).pages)
    first_text = record(app_db.get_client(cid))
    second_text = record(other)
    assert "137.00" in first_text
    assert "137.00" not in second_text, second_text[:650]


@pytest.mark.parametrize("mode", ["draft", "locked", "scribe"])
def test_two_open_editors(client, app_db, cid, mode):
    original = SESSION if mode == "locked" else dict(SESSION, save_draft="1")
    eid, path = create(client, app_db, cid, "session", original)
    alt = f"/ai/scribe/{eid}" if mode == "scribe" else path
    first, second = client.get(path).text, client.get(alt).text
    assert "First note" in first and "First note" in second
    opened = re.search(r'(?:name="revision" value=|ENTRY_REVISION = )"(\w+)"', second)[1]
    post(client, path, dict(original, content="Updated plan", risk_assessment="ideation",
                            revision=re.search(r'name="revision" value="(\w+)"', first)[1]))
    assert app_db.get_entry(eid)["content"] == "Updated plan"
    if mode == "scribe":
        response = client.post(alt + "/save", json={"content": "Edited first note", "revision": opened})
    else:
        response = client.post(path, data=dict(original, mood="anxious", revision=opened))
    assert response.status_code == 409
    row = app_db.get_entry(eid)
    assert (row["content"], row["risk_assessment"]) == ("Updated plan", "ideation"), (
        response.status_code, row["content"], row["risk_assessment"], history(app_db, eid))


def test_control_locked_amendment(client, app_db, cid):
    eid, path = create(client, app_db, cid, "session", SESSION)
    post(client, path, dict(SESSION, content="Second note"))
    row = app_db.get_entry(eid)
    assert row["locked"] and row["content"] == "Second note"
    assert "First" in history(app_db, eid) and "Second" in history(app_db, eid)


def test_absence_format_history(client, app_db, cid):
    eid, path = create(client, app_db, cid, "absence", ABS)
    post(client, path, dict(ABS, format=""))
    assert app_db.get_entry(eid)["format"] == ""
    assert "format" in history(app_db, eid).lower()


def test_item_split_history(client, app_db, cid):
    guardians(client, cid)
    eid, path = create(client, app_db, cid, "item", dict(ITEM, guardian1_amount="50", guardian2_amount="50"))
    assert 'name="guardian1_amount"' in client.get(path).text
    post(client, path, dict(ITEM, guardian1_amount="70", guardian2_amount="30"))
    row = app_db.get_entry(eid)
    assert (row["guardian1_amount"], row["guardian2_amount"]) == (70, 30)
    assert "guardian" in history(app_db, eid).lower()


def test_item_blank_note_roundtrip(client, app_db, cid):
    eid, path = create(client, app_db, cid, "item", dict(ITEM, content=""))
    value = re.search(r'<textarea[^>]*name="content"[^>]*>(.*?)</textarea>',
                      client.get(path).text, re.S)[1]
    post(client, path, dict(ITEM, description="Corrected report", content=value))
    row = app_db.get_entry(eid)
    assert not row["content"], (value, history(app_db, eid))


def test_pro_bono_creation_matches_edit(client, app_db, cid):
    # A clinician can type a fee after ticking Pro Bono. The form permits it.
    form = dict(SESSION, is_pro_bono="on")
    eid, path = create(client, app_db, cid, "session", form)
    before = app_db.get_unbilled_total(cid)
    post(client, path, dict(form, content="Revised note"))
    after = app_db.get_unbilled_total(cid)
    assert before == after == 0, (before, after)


def test_consultation_has_no_number(client, app_db, cid):
    eid, path = create(client, app_db, cid, "session", SESSION)
    post(client, path, dict(SESSION, is_consultation="on", service="Consultation", fee="0", base_fee="0"))
    other, _ = create(client, app_db, cid, "session", dict(SESSION, date="2026-06-20"))
    rows = [app_db.get_entry(i) for i in (eid, other)]
    assert rows[0]["is_consultation"] and rows[1]["session_number"] == 1
    assert rows[0]["session_number"] is None


def test_preview_excludes_redacted(client, app_db, cid):
    eid, _ = create(client, app_db, cid, "session", SESSION)
    post(client, f"/client/{cid}/redact/{eid}", {"reason": "Wrong file"})
    assert app_db.get_entry(eid)["is_redacted"]
    page = client.get(f"/client/{cid}/session").text
    preview = int(re.search(r'id="session-number-display">\s*Session (\d+)', page)[1])
    saved, _ = create(client, app_db, cid, "session", dict(SESSION, date=date.today().isoformat()))
    assert preview == app_db.get_entry(saved)["session_number"]


@pytest.mark.parametrize("draft", [False, True], ids=["amend", "finalize"])
def test_failed_note_write_is_atomic(client, app_db, cid, monkeypatch, draft):
    form = dict(SESSION, save_draft="1") if draft else SESSION
    eid, path = create(client, app_db, cid, "session", form)
    # Abort the final content write, leaving earlier SQL statements unaffected.
    conn = app_db.connect()
    conn.execute("""CREATE TEMP TRIGGER fail_content BEFORE UPDATE OF content ON entries
                    BEGIN SELECT RAISE(ABORT, 'simulated write failure'); END""")
    monkeypatch.setitem(client.application.config, "PROPAGATE_EXCEPTIONS", False)
    r = client.post(path, data=dict(SESSION, content="Revised note"))
    assert r.status_code >= 400
    with sqlcipher3.connect(str(app_db.db_path)) as readback:
        actual = tuple(readback.execute(
            "SELECT content,locked,edit_history FROM entries WHERE id=?", (eid,)).fetchone())
    assert actual == ("First note", int(not draft), None)


@pytest.fixture
def fail_second_file(monkeypatch):
    original = Path.write_bytes
    written = []
    def write(self, data):
        written.append(self)
        if len(written) == 2:
            original(self, data[:1])        # a full disk stops partway
            raise OSError("simulated file write failure")
        return original(self, data)
    monkeypatch.setattr(Path, "write_bytes", write)


@pytest.mark.parametrize("kind,form", [("communication", COMM), ("item", ITEM), ("upload", UPLOAD)])
def test_multifile_creation(client, app_db, cid, monkeypatch, fail_second_file, kind, form):
    monkeypatch.setitem(client.application.config, "PROPAGATE_EXCEPTIONS", False)
    r = client.post(f"/client/{cid}/{kind}", data={**form, **files("one.txt", "two.txt")})
    assert r.status_code >= 400
    with sqlcipher3.connect(str(app_db.db_path)) as readback:
        rows = readback.execute("""SELECT e.locked, a.filename FROM entries e
             LEFT JOIN attachments a ON a.entry_id=e.id WHERE e.class=?""", (kind,)).fetchall()
    assert not rows, rows


@pytest.mark.parametrize("kind,form", [("communication", COMM), ("item", ITEM), ("upload", UPLOAD)])
def test_multifile_amendment(client, app_db, cid, monkeypatch, fail_second_file, kind, form):
    seed = {**form, **files("seed.txt")} if kind == "upload" else form
    eid, path = create(client, app_db, cid, kind, seed)
    def state():
        return (app_db.get_entry(eid)["content"], history(app_db, eid),
                sorted(a["filename"] for a in app_db.get_attachments(eid)))
    before = state()
    monkeypatch.setitem(client.application.config, "PROPAGATE_EXCEPTIONS", False)
    r = client.post(path, data=dict(form, content="Revision", **files("one.txt", "two.txt")))
    assert r.status_code >= 400
    assert state() == before, state()


@pytest.mark.parametrize("kind,form", [("communication", COMM), ("item", ITEM), ("upload", UPLOAD)])
def test_empty_first_picker(client, app_db, cid, kind, form):
    seed = {**form, **files("seed.txt")} if kind == "upload" else form
    eid, path = create(client, app_db, cid, kind, seed)
    post(client, path, dict(form, **files("", "selected.txt")))
    assert "selected.txt" in [a["filename"] for a in app_db.get_attachments(eid)]


def test_control_multifile_edit(client, app_db, cid):
    eid, path = create(client, app_db, cid, "communication", COMM)
    post(client, path, dict(COMM, **files("one.txt", "two.txt", "")))
    assert sorted(a["filename"] for a in app_db.get_attachments(eid)) == ["one.txt", "two.txt"]
    assert "one.txt" in history(app_db, eid) and "two.txt" in history(app_db, eid)


def test_control_billed_fields(client, app_db, cid):
    eid, path = create(client, app_db, cid, "session", SESSION)
    s = client.post("/statements/generate", json=dict(
        client_ids=[cid], start_date="2026-06-01", end_date="2026-06-30"))
    assert s.get_json()["count"] == 1
    assert app_db.get_entry(eid)["statement_id"]
    form = dict(SESSION, content="Revised")
    for k in ("base_fee", "fee", "tax_rate", "duration"):
        del form[k]  # disabled form fields
    post(client, path, form)
    row = app_db.get_entry(eid)
    assert (row["content"], row["duration"], row["fee"]) == ("Revised", 50, 100)
    assert history(app_db, eid).startswith("Notes:")


def test_control_redaction_renumbers(client, app_db, cid):
    first, _ = create(client, app_db, cid, "session", SESSION)
    later, _ = create(client, app_db, cid, "session", dict(SESSION, date="2026-06-20"))
    assert app_db.get_entry(later)["session_number"] == 2
    post(client, f"/client/{cid}/redact/{first}", {"reason":"Wrong file"})
    assert app_db.get_entry(later)["session_number"] == 1
    assert app_db.get_entry(first)["session_number"] is None


def test_control_finalize_draft(client, app_db, cid):
    eid, path = create(client, app_db, cid, "session", dict(SESSION, save_draft="1"))
    assert app_db.get_unbilled_total(cid) == 0
    post(client, path, dict(SESSION, content="Final text"))
    row = app_db.get_entry(eid)
    assert row["locked"] and not history(app_db, eid) and row["content"] == "Final text"
    assert app_db.get_unbilled_total(cid) == 100


def test_design_history_recovers_replaced_text(client, app_db, cid):
    text = " ".join(f"word{i}" for i in range(120)) + " endmarker"
    eid, path = create(client, app_db, cid, "session", dict(SESSION, content=text))
    post(client, path, dict(SESSION, content="New paragraph"))
    assert app_db.get_entry(eid)["content"] == "New paragraph"
    record, = app_db.get_edit_history(eid)
    assert record["previous"] == [{"field": "content", "label": "Notes", "value": text}]
    assert text in client.get(path).text


def guardians(client, cid, first=50):
    post(client, f"/client/{cid}/profile", dict(PROFILE, is_minor="on",
         guardian1_name="Parent One", has_guardian2="on", guardian2_name="Parent Two",
         guardian1_amount=str(first), guardian2_amount=str(100-first)))


def amounts(client, db, cid):
    r = client.post("/statements/generate", json=dict(
        client_ids=[cid], start_date="2026-06-01", end_date="2026-06-30"))
    assert r.get_json()["count"] == 1, r.data
    return [tuple(row) for row in db.connect().execute(
        """SELECT e.statement_total, s.guardian_number, s.amount_due
           FROM statement_portions s JOIN entries e ON e.id=s.statement_entry_id
           WHERE s.client_id=? ORDER BY guardian_number""", (cid,))]


def test_item_reprice(client, app_db, cid):
    guardians(client, cid)
    form = dict(ITEM, guardian1_amount="50", guardian2_amount="50")
    eid, path = create(client, app_db, cid, "item", form)
    # Only the fee changes. The edit form leaves split fields untouched.
    r = client.post(path, data=dict(form, base_price="60", fee="60"))
    if r.status_code in (400, 409, 422):
        assert app_db.get_entry(eid)["fee"] == 100
        return
    assert r.status_code == 302
    parts = amounts(client, app_db, cid)
    assert sum(p[2] for p in parts) == parts[0][0], parts


def test_zero_item_share_survives_edit(client, app_db, cid):
    guardians(client, cid)
    form = dict(ITEM, guardian1_amount="0", guardian2_amount="100")
    eid, path = create(client, app_db, cid, "item", form)
    assert app_db.get_entry(eid)["guardian1_amount"] == 0
    page = client.get(path).text
    for name in ("guardian1_amount", "guardian2_amount"):
        form[name] = re.search(r'name="' + name + r'"[^>]*value="([^"]*)"', page)[1]
    post(client, path, dict(form, content="Revised notes"))
    parts = amounts(client, app_db, cid)
    assert parts == [(100, 1, 0), (100, 2, 100)], (form["guardian1_amount"], parts)


def test_zero_profile_share(client, app_db, cid):
    guardians(client, cid, 0)
    assert app_db.get_profile_entry(cid)["guardian1_pays_percent"] == 0
    create(client, app_db, cid, "session", SESSION)
    parts = amounts(client, app_db, cid)
    assert parts == [(100, 1, 0), (100, 2, 100)], parts


@pytest.mark.parametrize("existing", [False, True])
def test_configured_consultation_fee(client, app_db, cid, existing):
    app_db.set_setting("consultation_base_price", "40.00")
    app_db.set_setting("consultation_fee", "40.00")
    app_db.set_setting("consultation_tax_rate", "0.00")
    info = client.get("/api/practice_info").get_json()["info"]
    form = dict(SESSION, is_consultation="on", service="Consultation",
                duration="20", fee=info["consultation_fee"], base_fee=info["consultation_base_price"])
    if existing:
        eid, path = create(client, app_db, cid, "session", SESSION)
        post(client, path, form)
    else:
        eid, _ = create(client, app_db, cid, "session", form)
    row = app_db.get_entry(eid)
    assert row["is_consultation"]
    assert (row["fee"], app_db.get_unbilled_total(cid)) == (40, 40)


def node(js, data=None):
    if not shutil.which("node"):
        pytest.skip("Requires Node.js")
    result = subprocess.run(["node", "-e", js, json.dumps(data)], cwd=ROOT,
                            capture_output=True, text=True, timeout=12)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


# Small DOM stand-in. Run the actual scripts against deterministic form values.
DOM = r"""
const fs = require('fs'), opts = JSON.parse(process.argv[1]);
const load = name => fs.readFileSync('web/static/js/'+name+'.js','utf8');
class El extends EventTarget {
  constructor(){ super(); this.value=''; this.style={}; this.dataset={}; this.checked=false; }
  querySelectorAll(){return []}
  querySelector(){return null}
  submit(){this.sent=true}
}
const document=new El(), window=new El(), els={};
const get=document.getElementById=id=>els[id]??=new El();
document.readyState='loading';
const autoResizeTextarea=()=>{};
"""


def test_consultation_note_preserves_duration(client, app_db, cid):
    form = dict(SESSION, is_consultation="on", service="Consultation",
                base_fee="0", fee="0", duration="35")
    eid, path = create(client, app_db, cid, "session", form)
    app_db.set_setting("consultation_duration", "20")
    html = client.get(path).text
    duration = re.search(r'name="duration"[^>]*value="([^"]+)"', html)[1]
    assert duration == "35" and re.search(r'name="is_consultation"[^>]*checked', html)
    value = node(DOM + """
      get('session-data').dataset.isEdit='true';
      get('fee-sources-data').textContent='{}';
      get('duration').value=opts.duration;
      get('is_consultation').checked=true;
      const fetch=async()=>({json:async()=>opts.data});
      eval(load('session'));
      setImmediate(()=>console.log(JSON.stringify(get('duration').value)));
    """, dict(duration=duration, data=client.get("/api/practice_info").get_json()))
    post(client, path, dict(form, duration=value, content="Note correction"))
    assert app_db.get_entry(eid)["duration"] == 35, history(app_db, eid)


def test_single_guardian_profile(client, cid):
    html = client.get(f"/client/{cid}/profile").text
    value = re.search(r'name="guardian1_amount"[^>]*value="([^"]*)"', html)[1]
    result = node(DOM + """
      get('guardian1_amount').value=opts;
      eval(load('profile'));
      document.dispatchEvent(new Event('DOMContentLoaded'));
      get('is_minor').checked=true;
      get('is_minor').dispatchEvent(new Event('change'));
      get('guardian1_name').value='Parent One';
      const f=get('profile-form');
      f.dispatchEvent(new Event('submit',{cancelable:true}));
      console.log(JSON.stringify([!!f.sent,get('validation-errors').innerHTML]));
    """, value)
    assert result[0], result


@pytest.mark.parametrize("failed_save", [False, True])
def test_profile_unload_guard(failed_save):
    result = node(DOM + """
      const f=get('profile-form');
      document.querySelectorAll=s=>s==='form[data-dirty-guard]'?[f]:[];
      class FormData extends URLSearchParams {constructor(){super({phone:get('phone').value})}}
      eval(load('profile'));
      eval(load('form-guard'));
      document.dispatchEvent(new Event('DOMContentLoaded'));
      get('phone').value='123';
      f.dispatchEvent(new Event('input'));
      const submit=new Event('submit',{cancelable:true});
      if(opts) f.dispatchEvent(submit);
      const unload=new Event('beforeunload',{cancelable:true});
      // A browser BeforeUnloadEvent has a writable returnValue.
      Object.defineProperty(unload,'returnValue',{value:true,writable:true});
      window.dispatchEvent(unload);
      console.log(JSON.stringify([submit.defaultPrevented,!!f.sent,
        get('validation-errors').innerHTML,unload.defaultPrevented]));
    """, failed_save)
    if failed_save:
        assert result[0] and not result[1] and "Cell" in result[2], result
    assert result[3], result


def test_client_count_excludes_redacted(client, app_db, cid):
    eid, _ = create(client, app_db, cid, "session", SESSION)
    post(client, f"/client/{cid}/redact/{eid}", {"reason":"Wrong file"})
    later, _ = create(client, app_db, cid, "session", dict(SESSION, date="2026-06-20"))
    assert app_db.get_entry(later)["session_number"] == 1
    page = client.get(f"/client/{cid}").text
    assert re.search(r"\((\d+) Sessions?", page)[1] == "1"


def test_control_balanced_item(client, app_db, cid):
    guardians(client, cid)
    form = dict(ITEM, guardian1_amount="50", guardian2_amount="50")
    eid, path = create(client, app_db, cid, "item", form)
    post(client, path, dict(form, base_price="60", fee="60",
                            guardian1_amount="30", guardian2_amount="30"))
    assert amounts(client, app_db, cid) == [(60, 1, 30), (60, 2, 30)]


def test_control_two_guardians(client, app_db, cid):
    guardians(client, cid, 60)
    create(client, app_db, cid, "session", SESSION)
    assert amounts(client, app_db, cid) == [(100, 1, 60), (100, 2, 40)]


def test_upload_failed_first_file_leaves_no_amendment(client, app_db, cid, monkeypatch, fail_second_file):
    # Isolate the change since v2.0.4. Fail the only new file, not a later one.
    eid, path = create(client, app_db, cid, "upload", dict(UPLOAD, **files("seed.txt")))
    monkeypatch.setitem(client.application.config, "PROPAGATE_EXCEPTIONS", False)
    resp = client.post(path, data=dict(UPLOAD, content="Correction", **files("two.txt")))
    assert resp.status_code >= 400
    with sqlcipher3.connect(str(app_db.db_path)) as other:
        stored = other.execute("SELECT content,edit_history FROM entries WHERE id=?",
                               (eid,)).fetchone()
    assert tuple(stored) == ("Reviewed", None), tuple(stored)


# ============================================================================
# The fixes themselves
# ============================================================================

FORMS = {"session": SESSION, "absence": ABS, "item": ITEM,
         "communication": COMM, "upload": UPLOAD}


def opened(c, path):
    """The revision an edit form carries. Fails if the form has none."""
    return re.search(r'name="revision" value="(\w+)"', c.get(path).text)[1]


@pytest.mark.parametrize("kind", [*FORMS, "profile"])
def test_every_edit_form_refuses_to_undo_a_newer_save(client, app_db, cid, kind):
    if kind == "profile":
        form, path = PROFILE, f"/client/{cid}/profile"
        post(client, path, form)
        field, eid = "additional_info", app_db.get_profile_entry(cid)["id"]
    else:
        form, field = FORMS[kind], "content"
        eid, path = create(client, app_db, cid, kind, form)
    old = opened(client, path)
    post(client, path, {**form, field: "The newer version", "revision": old})
    mine = "What I typed in the older window, <b>all</b> of it"
    refused = client.post(path, data={**form, field: mine, "revision": old})
    assert refused.status_code == 409
    assert app_db.get_entry(eid)[field] == "The newer version"
    assert "What I typed in the older window, &lt;b&gt;all&lt;/b&gt; of it" in refused.text
    post(client, path, {**form, field: mine, "revision": opened(client, path)})
    assert app_db.get_entry(eid)[field] == mine


def test_a_first_profile_cannot_replace_one_made_meanwhile(client, app_db, cid):
    path = f"/client/{cid}/profile"
    old = opened(client, path)
    post(client, path, dict(PROFILE, revision=old, email="first@example.test"))
    assert client.post(path, data=dict(PROFILE, revision=old)).status_code == 409
    assert app_db.get_profile_entry(cid)["email"] == "first@example.test"


def test_a_double_click_on_save_is_not_a_conflict(client, app_db, cid):
    eid, path = create(client, app_db, cid, "session", SESSION)
    form = dict(SESSION, content="Second note", revision=opened(client, path))
    post(client, path, form)
    post(client, path, form)
    assert len(app_db.get_edit_history(eid)) == 1


def test_renumbering_does_not_make_an_open_form_out_of_date(client, app_db, cid):
    eid, path = create(client, app_db, cid, "session", SESSION)
    form = dict(SESSION, content="Second note", revision=opened(client, path))
    create(client, app_db, cid, "session", dict(SESSION, date="2026-06-01"))
    assert app_db.get_entry(eid)["session_number"] == 2
    post(client, path, form)
    assert app_db.get_entry(eid)["content"] == "Second note"


def test_removing_a_file_does_not_make_its_form_out_of_date(client, app_db, cid):
    eid, path = create(client, app_db, cid, "communication", {**COMM, **files("a.txt")})
    form = dict(COMM, content="Changed", revision=opened(client, path))
    attachment, = app_db.get_attachments(eid)
    assert client.post(f"/attachment/{attachment['id']}/delete").status_code == 200
    post(client, path, form)
    assert "Deleted file: a.txt" in history(app_db, eid)


CHANGES = [
    *(("session", f, v) for f, v in dict(
        modality="telephone", format="couples", service="Counselling", date="2026-06-20",
        session_time="14:00", duration="80", content="Changed", base_fee="90", fee="90",
        tax_rate="13", risk_assessment="threat", mood="angry", affect="labile",
        is_consultation="on", is_pro_bono="on").items()),
    *(("absence", f, v) for f, v in dict(
        description="Late", date="2026-06-20", absence_time="10:00", format="group",
        content="Changed", base_fee="50", fee="50", tax_rate="13").items()),
    *(("item", f, v) for f, v in dict(
        description="Letter", item_date="2026-06-20", item_time="15:00", base_price="90",
        fee="90", tax_rate="13", content="Changed").items()),
    *(("communication", f, v) for f, v in dict(
        description="Email", recipient="from_client", comm_type="email",
        date="2026-06-20", comm_time="14:00", content="Changed").items()),
    *(("upload", f, v) for f, v in dict(
        description="Scan", date="2026-06-20", upload_time="10:00",
        content="Changed").items()),
]


@pytest.mark.parametrize("kind,field,value", CHANGES)
def test_every_field_of_a_locked_entry_leaves_a_record(client, app_db, cid, kind, field, value):
    eid, path = create(client, app_db, cid, kind, FORMS[kind])
    before = app_db.get_entry(eid)
    post(client, path, {**FORMS[kind], field: value})
    record, = app_db.get_edit_history(eid)
    assert record["description"]
    for change in record["previous"]:
        assert change["value"] == before[change["field"]]
        assert app_db.get_entry(eid)[change["field"]] != change["value"]


def test_a_new_column_is_recorded_even_if_nobody_listed_it():
    from web.blueprints.entries.saving import describe
    lines, previous = describe("upload", {"brand_new": "a"}, {"brand_new": "b"})
    assert lines == ["Brand new: a → b"] and previous[0]["value"] == "a"


def test_saving_a_locked_entry_unchanged_records_nothing(client, app_db, cid):
    for kind, form in FORMS.items():
        eid, path = create(client, app_db, cid, kind, form)
        page = client.get(path).text
        assert ">None</textarea>" not in page and 'value="None"' not in page
        before = app_db.get_entry(eid)
        post(client, path, dict(form, revision=opened(client, path)))
        assert app_db.get_entry(eid) == before


def test_a_cleared_note_is_kept_and_shown_and_exported(client, app_db, cid):
    from pdf.client_export import format_edit_history, get_styles
    note = "First paragraph <b>& more</b>.\r\n\r\nSecond paragraph."
    eid, path = create(client, app_db, cid, "upload", dict(UPLOAD, content=note))
    post(client, path, dict(UPLOAD, content=""))
    record, = app_db.get_edit_history(eid)
    assert record["description"] == "Content: Cleared"
    assert record["previous"][0]["value"] == note
    assert "First paragraph &lt;b&gt;&amp; more&lt;/b&gt;." in client.get(path).text
    exported = format_edit_history(app_db.get_entry(eid)["edit_history"], get_styles())
    assert any("Second paragraph." in p.getPlainText() for p in exported)


def test_redaction_removes_the_earlier_versions_too(client, app_db, cid):
    eid, path = create(client, app_db, cid, "session", SESSION)
    post(client, path, dict(SESSION, content="Second note"))
    post(client, f"/client/{cid}/redact/{eid}", {"reason": "Wrong file"})
    assert app_db.get_entry(eid)["edit_history"] is None


@pytest.mark.parametrize("kind", ["communication", "item", "upload"])
def test_a_failed_save_leaves_no_files_behind(client, app_db, cid, monkeypatch,
                                              fail_second_file, kind):
    from web import utils
    before = {p for p in utils.ATTACHMENTS_DIR.rglob("*") if p.is_file()}
    r = client.post(f"/client/{cid}/{kind}", data={**FORMS[kind], **files("one.txt", "two.txt")})
    assert r.status_code == 500 and "two.txt" in r.text
    assert {p for p in utils.ATTACHMENTS_DIR.rglob("*") if p.is_file()} == before


def test_a_ledger_entry_and_its_files_are_saved_together(client, app_db, fail_second_file,
                                                         monkeypatch):
    monkeypatch.setitem(client.application.config, "PROPAGATE_EXCEPTIONS", False)
    r = client.post("/ledger/income", data={
        "source": "Book", "total_amount": "20", "date": DAY, **files("one.txt", "two.txt")})
    assert r.status_code == 500
    rows = app_db.connect().execute(
        "SELECT (SELECT COUNT(*) FROM entries WHERE class = 'income'), "
        "(SELECT COUNT(*) FROM attachments)").fetchone()
    assert tuple(rows) == (0, 0)


def test_a_paid_consultation_is_billed(client, app_db, cid):
    create(client, app_db, cid, "session", dict(
        SESSION, is_consultation="on", service="Consultation", base_fee="40", fee="40"))
    r = client.post("/statements/generate", json=dict(
        client_ids=[cid], start_date="2026-06-01", end_date="2026-06-30"))
    assert r.get_json()["count"] == 1
    due = app_db.connect().execute("SELECT amount_due FROM statement_portions").fetchone()[0]
    assert due == 40


def test_a_consultation_that_becomes_a_session_is_numbered(client, app_db, cid):
    eid, path = create(client, app_db, cid, "session", dict(SESSION, is_consultation="on"))
    assert app_db.get_entry(eid)["description"] == "Consultation"
    post(client, path, SESSION)
    row = app_db.get_entry(eid)
    assert (row["session_number"], row["description"]) == (1, "Session 1")


def test_pro_bono_keeps_its_label_when_renumbered(client, app_db, cid):
    eid, _ = create(client, app_db, cid, "session", dict(SESSION, is_pro_bono="on"))
    assert app_db.get_entry(eid)["description"] == "Session 1 (Pro Bono)"
    create(client, app_db, cid, "session", dict(SESSION, date="2026-06-01"))
    assert app_db.get_entry(eid)["description"] == "Session 2 (Pro Bono)"


def test_a_file_number_left_behind_is_never_reused(client, app_db, cid):
    path = f"/client/{cid}/profile"
    post(client, path, PROFILE)
    post(client, path, dict(PROFILE, file_number="E03"))
    other = app_db.add_client(dict(PROFILE, file_number="E09", type_id=1))
    refused = client.post(f"/client/{other}/profile", data=dict(PROFILE, file_number="E01"))
    assert refused.status_code == 400 and "once belonged" in refused.text
    assert app_db.file_number_exists("E01")
    post(client, path, dict(PROFILE, file_number="E01"))    # its own, back again
    assert app_db.file_numbers_of(cid) == ["E01", "E03"]


def test_hand_entered_income_follows_a_renumbered_client(client, app_db, cid):
    """Typed into the ledger with the file number as payor, and so owned by
    nothing but that text."""
    app_db.add_entry({"client_id": None, "class": "income", "ledger_type": "income",
                      "ledger_date": 1_800_000_000, "source": "E01", "total_amount": 60})
    app_db.update_client(cid, {"file_number": "E03"})
    (sql, params), _ = app_db.client_ledger_filters(cid)
    total = app_db.connect().execute(
        f"SELECT SUM(e.total_amount) FROM entries e WHERE e.class = 'income' AND {sql}",
        params).fetchone()[0]
    assert total == 60


@pytest.mark.parametrize("shares,ok", [(("", ""), True), (("50", "50"), True),
                                       (("0", "100"), True), (("50", ""), False),
                                       (("50", "40"), False)])
def test_item_shares_must_add_up(client, app_db, cid, shares, ok):
    guardians(client, cid)
    r = client.post(f"/client/{cid}/item", data=dict(
        ITEM, guardian1_amount=shares[0], guardian2_amount=shares[1]))
    assert (r.status_code == 302) == ok
    assert len(app_db.get_client_entries(cid, "item")) == int(ok)


def test_an_item_already_split_wrongly_is_not_billed(client, app_db, cid):
    guardians(client, cid)
    eid, _ = create(client, app_db, cid, "item",
                    dict(ITEM, guardian1_amount="50", guardian2_amount="50"))
    app_db.update_entry(eid, {"fee": 60, "base_price": 60}, allow_locked=True)
    r = client.post("/statements/generate", json=dict(
        client_ids=[cid], start_date="2026-06-01", end_date="2026-06-30"))
    assert r.status_code == 400 and "Report" in r.get_json()["error"]
    assert app_db.get_entry(eid)["statement_id"] is None


def test_guardian_percentages_must_add_up(client, app_db, cid):
    r = client.post(f"/client/{cid}/profile", data=dict(
        PROFILE, is_minor="on", guardian1_name="One", has_guardian2="on",
        guardian2_name="Two", guardian1_amount="60", guardian2_amount="60"))
    assert r.status_code == 400 and app_db.get_profile_entry(cid) is None


def test_a_transaction_inside_another_waits_for_it(app_db):
    done = []
    with pytest.raises(KeyboardInterrupt):
        with app_db.transaction():
            app_db.on_failure(lambda: done.append("undone"))
            with app_db.transaction():
                app_db.add_client(dict(PROFILE, file_number="T01", type_id=1))
            raise KeyboardInterrupt
    assert not app_db.file_number_exists("T01") and done == ["undone"]
    app_db.add_client(dict(PROFILE, file_number="T02", type_id=1))
    assert not app_db.connect().in_transaction


def test_an_intake_import_keeps_what_it_replaced():
    from core.db.edit_history import earlier_text
    edit = {"description": "Updated from the AirLock intake: Phone",
            "previous": [{"field": "phone", "label": "Phone", "value": "613-555-0101"}]}
    assert earlier_text(edit) == [("Phone", "613-555-0101")]
    edit["description"] = "Phone: 613-555-0101 → 613-555-0102"
    assert earlier_text(edit) == []


def test_a_session_form_does_not_credit_the_client_type_with_a_fee(client, app_db):
    """Client types have no fees; the label was a leftover."""
    cid = app_db.add_client({"first_name": "Ann", "last_name": "Example",
                             "file_number": "FS-1", "type_id": 1})
    app_db.add_entry({"client_id": cid, "class": "profile", "description": "Ann Example"})
    page = client.get(f"/client/{cid}/session").get_data(as_text=True)
    assert 'id="fee-source"' in page and "Source: Client Type" not in page
