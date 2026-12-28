"""The outside AirLock review's own tests (ChatGPT, functional half, from
AirLock 690d3c2 / EdgeCase 6ce24c9), kept as delivered except for the paths
and test_consent_accepted_at_setup_can_be_sent, whose answer is that EdgeCase
refuses wording that is too long to send. The cases after the line at the end
were added while fixing. See docs/Outside_Review_2026-12.md.

They run EdgeCase, the real server's apps and the real page scripts together,
so they need ../edgecase-airlock and Node, and are skipped without them.
"""
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT.parent / "edgecase-airlock"
if not (SERVER / "airlock").is_dir():
    pytest.skip("needs ../edgecase-airlock", allow_module_level=True)
sys.path[:0] = [str(SERVER)]
from tests import test_airlock_import as fx, test_airlock_server_integration as flow
from core import config
from airlock.admin import create_admin_app
from airlock.public import create_public_app
from airlock.settings import Settings, generate_admin_key
from airlock.store import Store
from pdf.airlock_records import _stamp

DAY = 86400


class Pair:
    """Route requests directly to the appropriate Flask test client."""
    def __init__(self, db, desktop, tmp, patch):
        self.db, self.desktop, self.tmp = db, desktop, tmp
        self.now = int(time.time())
        from types import SimpleNamespace
        patch.setattr("core.db.airlock.time", SimpleNamespace(time=lambda: self.now))
        patch.setattr(config, "ATTACHMENTS_DIR", tmp / "docs")
        settings = Settings(data_dir=tmp / "server")
        key = generate_admin_key(settings)
        self.store = Store(settings.db_path)
        clock = lambda: self.now
        self.public = create_public_app(settings, self.store, clock=clock).test_client()
        admin = create_admin_app(settings, self.store, clock=clock).test_client()

        def dispatch(req, **kwargs):
            assert req.host == "127.0.0.1:8094", "unexpected destination"
            r = admin.open(req.selector, method=req.get_method(), data=req.data,
                           headers=dict(req.header_items()))
            if r.status_code >= 400:
                raise urllib.error.HTTPError(req.full_url, r.status_code, r.status,
                                             r.headers, io.BytesIO(r.data))
            return io.BytesIO(r.data)

        patch.setattr(urllib.request, "urlopen", dispatch)
        flow._configure(db, {"admin": "http://127.0.0.1:8094", "key": key,
                             "public": "http://127.0.0.1:8093"})

    def issue(self, **kwargs):
        return flow._issue(self.desktop, self.db, **kwargs)

    def unlock(self, inv):
        r = self.public.post("/i/unlock", json={"token": inv["token"], "pin": inv["pin"]})
        assert r.status_code == 200, r.json
        return r.json

    def send(self, inv, form="intake", **fields):
        info = self.unlock(inv)
        cfg = info["config"]
        data = (fx.intake_payload(**fields) if form == "intake" else
                fx.consent_payload(consent_text=cfg["consent_text"], **fields))
        js = flow._run_page_modules(
            self.tmp, token=inv["token"], form=form, cv=cfg["config_version"],
            consentv=cfg["consent_version"], pub=info["public_key"], kid=info["key_id"],
            plaintext=json.dumps(data, ensure_ascii=False, separators=(",", ":")),
            consent="")
        body = dict(token=inv["token"], pin=inv["pin"], form=form, key_id=info["key_id"],
                    config_version=cfg["config_version"], consent_version=cfg["consent_version"],
                    envelope=js["envelope"])
        self.last_size = len(js["envelope"].encode())
        return self.public.post("/i/submit", json=body)

    def check(self):
        assert self.desktop.post("/airlock/check").status_code == 302

    def finish(self, inv):
        return flow._import(self.desktop, self.db, inv)

    def pdf(self, inv, kind):
        upload, = [e for e in fx._entries(self.db, inv["client_id"]) if e["class"] == "upload"]
        att, = [a for a in self.db.get_attachments(upload["id"])
                if a["filename"].startswith(kind + "_")]
        path = config.DATA_ROOT / att["filepath"]
        return "\n".join(page.extract_text() for page in PdfReader(path).pages)


@pytest.fixture
def pair(app_db, client, tmp_path, monkeypatch):
    if not shutil.which("node"):
        pytest.skip("requires Node.js for the supplied page modules")
    return Pair(app_db, client, tmp_path, monkeypatch)


def test_reissue_preserves_uncollected_forms(pair):
    inv = pair.issue(ttl_days="1")
    assert pair.send(inv).status_code == 201
    assert pair.send(inv, "consent").status_code == 201
    assert len(pair.store.submissions()) == 2
    pair.now += 2 * DAY  # no collection before link expiry
    cid = inv["client_id"]
    r = pair.desktop.post(f"/airlock/invite/{cid}", data={"forms": "both", "ttl_days": "14"})
    assert r.status_code in (302, 409)
    pair.check()
    old = pair.db.get_intake_invitation(inv["id"])
    left = [s["form"] for s in pair.store.submissions() if s["token_hash"] == inv["token_hash"]]
    assert (old["status"], sorted(left), fx._counts(pair.db)["attachments"]) == (
        "complete", ["consent", "intake"], 0)


def test_long_link_never_confirms_a_missing_intake(pair):
    inv = pair.issue(ttl_days="60")
    assert pair.send(inv).status_code == 201
    pair.now += 31 * DAY
    assert pair.store.housekeeping(now=pair.now)[0] == 1
    r = pair.public.post("/i/unlock", json={"token": inv["token"], "pin": inv["pin"]})
    if r.status_code != 200 or "intake" in r.json["forms_remaining"]:
        return  # closed or explicitly asking for the missing form
    reply = pair.send(inv, "consent")
    pair.check()
    stored = [s["form"] for s in pair.store.submissions()]
    status = pair.db.get_intake_invitation(inv["id"])["status"]
    assert not (reply.status_code == 201 and reply.json["forms_remaining"] == []
                and "intake" not in stored), (reply.json, stored, status)


def test_each_pdf_records_its_own_receipt_time(pair):
    inv = pair.issue()
    assert pair.send(inv).status_code == 201
    pair.now += DAY
    assert pair.send(inv, "consent").status_code == 201
    times = {s["form"]: s["received_at"] for s in pair.store.submissions()}
    assert times["consent"] - times["intake"] == DAY
    pair.finish(inv)
    for kind in ("Consent", "Intake"):
        pdf = pair.pdf(inv, kind)
        assert "Received: " + _stamp(times[kind.lower()]) in pdf, (kind, pdf[-260:])


def test_valid_multiline_intake_imports(pair):
    inv = pair.issue(forms="intake")
    notes = "\n".join(f"Day {i}: woke up twice." for i in range(1, 65))
    field, = [f for f in pair.unlock(inv)["fields"] if f["name"] == "additional_info"]
    assert len(notes) < field["max"]
    assert pair.send(inv, additional_info=notes).status_code == 201
    from reportlab.platypus.doctemplate import LayoutError
    try:
        cid = pair.finish(inv)
    except LayoutError as exc:
        assert len(pair.store.submissions()) == 1
        assert fx._counts(pair.db)["attachments"] == 0
        pytest.fail(f"Accepted {len(notes)} characters but could not import: {exc}", pytrace=False)
    assert pair.db.get_profile_entry(cid)["additional_info"] == notes
    assert "Day 64" in pair.pdf(inv, "Intake")


def test_signed_name_survives_pdf(pair):
    inv = pair.issue()
    name = "林美玲"
    sig = {"typed_name": name, "agreed": True}
    assert pair.send(inv, first_name="美玲", last_name="林", attestation=sig).status_code == 201
    assert pair.send(inv, "consent", attestation=sig).status_code == 201
    cid = pair.finish(inv)
    assert pair.db.get_client(cid)["first_name"] == "美玲"
    assert pair.store.submissions() == []
    docs = [pair.pdf(inv, kind) for kind in ("Consent", "Intake")]
    assert all(name in text for text in docs), [s.split("typing their full name:")[-1][:24]
                                               for s in docs]


def test_consent_accepted_at_setup_can_be_sent(pair):
    text = "The following terms apply to each appointment.\n\n" * 1030
    refused = pair.desktop.post("/airlock/consent", data={"consent_text": text.strip()})
    assert refused.status_code == 400 and b"too long to send" in refused.data
    # The longest that is accepted, signed with the longest name there can be.
    text = ("é" * 200 + "\n") * 111
    text = text.strip()
    assert 44_000 < len(json.dumps(text, ensure_ascii=False).encode()) <= 45_000
    setup = pair.desktop.post("/airlock/consent", data={"consent_text": text})
    assert setup.status_code == 302 and "msg=consent_saved" in setup.location
    inv = pair.issue()
    assert pair.send(inv).status_code == 201
    assert pair.unlock(inv)["config"]["consent_text"] == text
    r = pair.send(inv, "consent", attestation={"typed_name": "é" * 200, "agreed": True})
    assert r.status_code == 201, (len(text), pair.last_size, r.status_code, r.json)


def test_housekeeping_at_thirty_days(pair):
    inv = pair.issue(forms="intake")
    assert pair.send(inv).status_code == 201
    t = pair.store.submissions()[0]["received_at"]
    assert pair.store.housekeeping(now=t + 30 * DAY - 1)[0] == 0
    pair.store.housekeeping(now=t + 30 * DAY)
    at_deadline = len(pair.store.submissions())
    pair.store.housekeeping(now=t + 30 * DAY + 3600)
    assert pair.store.submissions() == []
    assert at_deadline == 0


def test_old_and_new_links_keep_their_own_files(pair, monkeypatch):
    old_key = flow._give_old_key(pair.db)
    with monkeypatch.context() as patch:
        patch.setattr(pair.db, "airlock_ensure_keypair", lambda: old_key)
        old = pair.issue(file_number="OLD", forms="intake")
    new = pair.issue(file_number="NEW", forms="intake")
    assert old["key_id"] == old_key != new["key_id"]
    assert pair.send(old, first_name="Lena", additional_info="OldCanary41").status_code == 201
    assert pair.send(new, first_name="Vera", additional_info="NewCanary82").status_code == 201
    rows = pair.store.submissions()
    assert {s["token_hash"]: json.loads(s["envelope"])["v"] for s in rows} == {
        old["token_hash"]: 1, new["token_hash"]: 2}
    with pair.store.tx() as conn:
        contents = "\n".join(conn.iterdump())
    assert "OldCanary41" not in contents and "NewCanary82" not in contents
    assert "PRIVATE KEY" not in contents
    for pem in pair.db.airlock_private_keys().values():
        assert pem not in contents
    for inv, name, note in [(new, "Vera", "NewCanary82"), (old, "Lena", "OldCanary41")]:
        cid = pair.finish(inv)
        assert pair.db.get_client(cid)["first_name"] == name
        assert pair.db.get_profile_entry(cid)["additional_info"] == note
    assert pair.store.submissions() == []


# Minimal DOM for the supplied, unmodified app.js. No browser installation or
# listener needed. Only adult text fields are exercised here. A Python callback
# supplies the real Flask responses. The shim performs no form sequencing.
PAGE = r"""
import {createInterface} from 'node:readline';
import {setTimeout as sleep} from 'node:timers/promises';
const input = createInterface({input:process.stdin})[Symbol.asyncIterator]();
const read = async () => JSON.parse((await input.next()).value);
const {token,pin,scenario} = await read();
const registry = new Map();
class Element {
  constructor(tag) {
    this.tag=tag; this.children=[]; this.dataset={}; this.events={}; this.value='';
  }
  append(...xs){this.children.push(...xs)}
  replaceChildren(...xs){this.children=xs}
  setAttribute(k,v) {
    if (k==='id') registry.set(v,this);
    if (k.startsWith('data-')) this.dataset[k.slice(5)]=v;
    else this[k]=v;
  }
  addEventListener(k,fn){(this.events[k]??=[]).push(fn)}
  async fire(k,target=this) {
    for (const fn of this.events[k]||[]) await fn({target,preventDefault(){}});
  }
  descendants(){return this.children.flatMap(n=>n instanceof Element?[n,...n.descendants()]:[])}
  querySelector(sel){return this.descendants().find(n=>n.tag===sel)}
  querySelectorAll(sel){return this.descendants().filter(n=>sel==='label.radio' && n.class==='radio')}
  get elements(){
    const a=this.descendants().filter(n=>n.name);
    a.namedItem=k=>a.find(n=>n.name===k && (n.type!=='radio'||n.checked));
    return a;
  }
  setCustomValidity(msg){this.problem=msg}
  reportValidity(){return this.elements.every(n=>!n.problem)}
  focus(){} scrollIntoView(){}
}
const get=id=>registry.get(id);
registry.set('main',new Element('main'));
registry.set('letterhead',new Element('header'));
globalThis.document={createElement:t=>new Element(t),createTextNode:t=>t,getElementById:get};
globalThis.window={location:{hash:'#'+token},addEventListener(){},scrollTo(){}};
let sends=0;
globalThis.fetch=async (path,options)=>{
  console.log(JSON.stringify({path,body:JSON.parse(options.body)}));
  const reply=await read();
  if(path==='/i/submit' && ++sends===1){
    if(scenario.startsWith('lost')) throw Error('lost reply after acceptance');
    if(scenario==='partial') return new Response('{"ok":', {status:reply.status});
  }
  return Response.json(reply.body,{status:reply.status});
};
let uncaught='';
process.on('unhandledRejection',e=>{uncaught=String(e)});
async function until(check){
  for(let i=0;i<500;i++){if(check()||uncaught)return;await sleep(5)}
  throw Error('UI did not settle');
}
await import('./app.js');
await until(()=>get('unlock-form'));
get('pin').value=pin;
await get('unlock-form').fire('submit');
const f=get('intake-form');
get('f-first_name').value='Ada';get('f-last_name').value='Example';
get('f-email').value='ada@example.org';get('typed_name').value='Ada Example';
get('agreed').checked=true;
const notes=get('f-additional_info');
notes.value='First version';
await f.fire('input',notes);
const button=f.querySelector('button');
await f.fire('submit');
if(scenario==='double') await f.fire('submit');
await until(()=>sends && !button.disabled);
if(scenario==='lost' && get('main').children[0]===f && !notes.disabled && !notes.readOnly){
  notes.value='Corrected version';
  await f.fire('input',notes);
  await f.fire('submit');
  await until(()=>!button.disabled);
}
if(scenario==='lost-same'){
  await f.fire('submit');
  await until(()=>!button.disabled);
}
await sleep(5);
const heading=get('main').querySelector('h2').children[0];
console.log(JSON.stringify({heading,uncaught,sends}));
process.exit(0);
"""


def run_page(pair, inv, scenario):
    with subprocess.Popen(["node", "--input-type=module", "-e", PAGE],
                          cwd=SERVER / "airlock/static", text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            def respond(data):
                print(json.dumps(data), file=proc.stdin, flush=True)
            respond(dict(token=inv["token"], pin=inv["pin"], scenario=scenario))
            statuses = []
            for line in proc.stdout:
                msg = json.loads(line)
                if "heading" in msg:
                    return msg, statuses
                assert msg["path"] in ("/i/unlock", "/i/submit")
                r = pair.public.post(msg["path"], json=msg["body"])
                statuses.append(r.status_code)
                respond({"status": r.status_code, "body": r.json})
            pytest.fail(f"Node exited before reporting the UI state: {proc.wait()}")
        finally:
            if proc.poll() is None:
                proc.terminate()


def test_corrected_retry_is_not_silently_ignored(pair):
    inv = pair.issue(forms="intake")
    ui, codes = run_page(pair, inv, "lost")
    assert codes[:2] == [200, 201]
    if len(codes) == 2 or ui["heading"] != "Thank you":
        return  # the page prevented the edit or did not acknowledge it
    cid = pair.finish(inv)
    actual = pair.db.get_profile_entry(cid)["additional_info"]
    assert actual == "Corrected version", (ui, codes, actual)


def test_cut_off_receipt_keeps_the_next_step_usable(pair):
    inv = pair.issue()
    ui, codes = run_page(pair, inv, "partial")
    assert codes == [200, 201]
    assert pair.unlock(inv)["forms_remaining"] == ["consent"]
    assert not ui["uncaught"] and ui["heading"] != "Thank you", ui


def test_double_submit_once_then_reload(pair):
    inv = pair.issue()
    ui, codes = run_page(pair, inv, "double")
    assert codes == [200, 201] and ui["heading"] == "Consent form" and not ui["uncaught"]
    assert pair.unlock(inv)["forms_remaining"] == ["consent"]
    assert pair.send(inv, "consent").status_code == 201
    cid = pair.finish(inv)
    assert pair.db.get_profile_entry(cid)["additional_info"] == "First version"
    assert fx._counts(pair.db)["attachments"] == 2 and pair.store.submissions() == []


def test_no_texting_does_not_leave_text_as_preferred(pair):
    cid = fx.a_client(pair.db, phone="613-555-0101", text_number="cell",
                      preferred_contact="text")
    r = pair.desktop.post(f"/airlock/invite/{cid}", data={"forms": "intake"})
    assert r.status_code == 302
    inv = pair.db.list_intake_invitations()[0]
    assert pair.send(inv, text_number="none", preferred_contact="").status_code == 201
    pair.finish(inv)
    profile = pair.db.get_profile_entry(cid)
    assert profile["text_number"] == "none"
    assert profile["preferred_contact"] != "text"


def test_rejecting_second_guardian_does_not_add_an_empty_one(pair):
    inv = pair.issue(forms="intake", is_minor="1")
    assert pair.send(inv, guardians=[{"name": "Parent One"}, {"name": "Parent Two"}]
                     ).status_code == 201
    pair.check()
    url = f"/airlock/review/{inv['id']}"
    assert b'value="guardian2_name"' in pair.desktop.get(url).data
    r = pair.desktop.post(url + "/import", data={"keep": "guardian2_name"})
    assert r.status_code == 302 and "/client/" in r.location
    p = pair.db.get_profile_entry(inv["client_id"])
    assert p["guardian1_name"] == "Parent One" and not p["guardian2_name"]
    assert not p["has_guardian2"]


def test_interrupted_first_write_then_retry(pair, monkeypatch):
    inv = pair.issue()
    assert pair.send(inv).status_code == 201
    assert pair.send(inv, "consent").status_code == 201
    pair.check()
    before = fx._counts(pair.db)
    real = Path.write_bytes

    def interrupted(path, contents):
        if path.is_relative_to(config.ATTACHMENTS_DIR):
            real(path, contents[:32])
            raise OSError("simulated disk full during first write")
        return real(path, contents)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", interrupted)
        with pytest.raises(OSError, match="simulated disk full"):
            pair.finish(inv)
    assert fx._counts(pair.db) == before
    assert pair.db.get_intake_invitation(inv["id"])["status"] == "complete"
    assert len(pair.store.submissions()) == 2
    pair.finish(inv)
    assert pair.store.submissions() == []
    assert fx._counts(pair.db)["attachments"] == 2
    disk = sorted(p.stat().st_size for p in config.ATTACHMENTS_DIR.rglob("*") if p.is_file())
    assert len(disk) == 2, disk


def test_service_wait_accepts_configured_private_ipv6():
    """Execute only the shipped pre-start check. Fake ip output and the 60 sleeps."""
    import os
    import shlex
    unit = (SERVER / "deploy/airlock.service").read_text()
    pre, = [line.split("=", 1)[1] for line in unit.splitlines()
            if line.startswith("ExecStartPre=")]
    shell, flag, script = shlex.split(pre.replace("$$", "$"))
    assert (shell, flag) == ("/bin/sh", "-c")
    stubs = 'ip() { printf "%s\\n" "$LINE"; }\nsleep() { :; }\n'
    for host, family, bits in [("100.64.0.10", "inet", 32), ("fd7a:115c:a1e0::1", "inet6", 128)]:
        env = {"PATH": os.defpath, "AIRLOCK_ADMIN_HOST": host,
               "LINE": f"3: tailscale0    {family} {host}/{bits} scope global"}
        r = subprocess.run([shell, flag, stubs + script], env=env, text=True,
                           capture_output=True, timeout=10)
        assert r.returncode == 0, r.stderr


def test_interrupted_cleanup_recovers_without_duplicate(pair, monkeypatch):
    inv = pair.issue()
    assert pair.send(inv).status_code == 201
    assert pair.send(inv, "consent").status_code == 201
    pair.check()

    from core.airlock_client import AirLockClient, AirLockConnectionError

    def unavailable(*args):
        raise AirLockConnectionError("Simulated outage after commit")

    with monkeypatch.context() as patch:
        patch.setattr(AirLockClient, "delete_submission", unavailable)
        r = pair.desktop.post(f"/airlock/review/{inv['id']}/import")
        assert "msg=cleanup_failed" in r.location
    assert pair.db.get_intake_invitation(inv["id"])["status"] == "imported"
    assert len(pair.store.submissions()) == 2
    pair.check()
    assert pair.store.submissions() == []
    assert fx._counts(pair.db)["attachments"] == 2
    assert len([e for e in fx._entries(pair.db, inv["client_id"]) if e["class"] == "upload"]) == 1


def test_check_before_reissue_preserves_completed_packet(pair):
    inv = pair.issue(ttl_days="1")
    assert pair.send(inv).status_code == 201
    assert pair.send(inv, "consent").status_code == 201
    pair.now += 2 * DAY
    pair.check()
    cid = inv["client_id"]
    r = pair.desktop.post(f"/airlock/invite/{cid}", data={"forms": "both"})
    assert r.status_code == 409
    assert pair.finish(inv) == cid
    assert fx._counts(pair.db)["attachments"] == 2
    assert pair.store.submissions() == []


# ---- added while fixing ------------------------------------------------------

@pytest.mark.parametrize("days", [0, 2])
def test_closing_a_link_whose_forms_already_came_in(pair, days):
    """Revoking an open link, or dismissing an expired one, without having
    checked since the client finished."""
    inv = pair.issue(ttl_days="1")
    pair.send(inv)
    pair.send(inv, "consent")
    pair.now += days * DAY
    r = pair.desktop.post(f"/airlock/invitations/{inv['id']}/revoke")
    assert "msg=arrived" in r.location
    pair.check()
    assert len(pair.store.submissions()) == 2
    pair.finish(inv)


def test_replacing_an_expired_link_waits_for_the_server(pair, monkeypatch):
    from core.airlock_client import AirLockClient, AirLockConnectionError
    inv = pair.issue(ttl_days="1")
    pair.now += 2 * DAY

    def unavailable(*args):
        raise AirLockConnectionError("No answer.")

    monkeypatch.setattr(AirLockClient, "list_submissions", unavailable)
    url = f"/airlock/invite/{inv['client_id']}"
    r = pair.desktop.post(url, data={"forms": "both"})
    assert r.status_code == 502 and b"may be waiting on the server" in r.data
    assert len(pair.db.list_intake_invitations(include_closed=True)) == 1
    assert pair.desktop.get(url).status_code == 200


def test_replacing_a_half_done_link_says_so(pair):
    inv = pair.issue(ttl_days="1")
    pair.send(inv)
    pair.now += 2 * DAY
    page = pair.desktop.get(f"/airlock/invite/{inv['client_id']}").text
    assert "sent one of the two forms" in page


def test_an_unchanged_retry_is_simply_received(pair):
    """The other side of test_corrected_retry: nothing alarming is said."""
    inv = pair.issue(forms="intake")
    ui, codes = run_page(pair, inv, "lost-same")
    assert codes == [200, 201, 200] and ui["heading"] == "Thank you"


def test_a_corrected_retry_is_told(pair):
    inv = pair.issue(forms="intake")
    ui, codes = run_page(pair, inv, "lost")
    assert codes == [200, 201, 200] and ui["heading"] == "We already had this form"


def test_review_shows_that_texting_will_be_cleared(pair):
    cid = fx.a_client(pair.db, phone="613-555-0101", text_number="cell",
                      preferred_contact="text")
    pair.desktop.post(f"/airlock/invite/{cid}", data={"forms": "intake"})
    inv = pair.db.list_intake_invitations()[0]
    pair.send(inv, text_number="none", preferred_contact="")
    pair.check()
    url = f"/airlock/review/{inv['id']}"
    assert "asked not to be texted" in pair.desktop.get(url).text
    # Rejecting that answer keeps the preference too.
    pair.desktop.post(url + "/import", data={"keep": "text_number"})
    p = pair.db.get_profile_entry(cid)
    assert (p["text_number"], p["preferred_contact"]) == ("cell", "text")


@pytest.mark.parametrize("name", ["Lech Wałęsa", "Dvořák", "Đặng Thị Hồng", "Ελένη", "Иван",
                                  "林美玲", "山田はなこ", "김민지"])
def test_names_print_on_every_kind_of_page(app_db, name):
    from pdf.generator import StatementPDFGenerator, esc
    from reportlab.platypus import Paragraph, SimpleDocTemplate
    gen = StatementPDFGenerator(app_db)
    table, _ = gen._build_line_items_table([{
        "id": 1, "class": "item", "description": name, "item_date": 1781841600,
        "fee": 10, "base_price": 10, "tax_rate": 0}], "CAD")
    out = io.BytesIO()
    SimpleDocTemplate(out).build([
        Paragraph(f"<b>{esc(name + ' & Co')}</b>", gen.styles["Normal"]), table])
    text = "".join(p.extract_text() for p in PdfReader(out).pages)
    assert text.count(name) == 2 and "& Co" in text, text
