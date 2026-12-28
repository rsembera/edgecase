"""The outside billing review's own tests (ChatGPT, from f4f93fe), kept as
delivered except that the page scripts load shared_utils.js, as the real pages
do. Every expected amount was worked out by hand. The cases after the line at
the end were added while fixing. See notes/Outside_Review_2026-12.md.
"""
import json
import re
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader
from tests.test_outside_review_editing import (
    DOM, node, create, post, guardians, PROFILE, ITEM, SESSION, ABS, history)
from web.blueprints.entries.saving import revision

ROOT = Path(__file__).resolve().parent.parent
TAXED = dict(SESSION, base_fee="100", tax_rate="13", fee="113")
JUNE = dict(start_date="2026-06-01", end_date="2026-06-30")


@pytest.fixture
def cid(app_db):
    return app_db.add_client(dict(PROFILE, type_id=1))


def edit(c, db, eid, path, data):
    post(c, path, dict(data, revision=revision(db.get_entry(eid))))


def action(c, endpoint, **kw):
    r = c.post("/statements/" + endpoint, json=kw)
    assert r.status_code == 200 and r.json["success"], (endpoint, r.data[:300])
    return r.json


def parts(db, cid):
    return [dict(zip(("id", "statement", "guardian", "due", "paid", "status"), row))
            for row in db.connect().execute(
                "SELECT id,statement_entry_id,guardian_number,amount_due,amount_paid,status "
                "FROM statement_portions WHERE client_id=? ORDER BY id", (cid,))]


def bill(c, db, cid, *others):
    count = len(parts(db, cid))
    result = action(c, "generate", client_ids=[cid, *others], **JUNE)
    assert result["count"] == 1 + len(others), result
    return parts(db, cid)[count:]


def send(c, p):
    # Mark as issued locally. Never send mail.
    action(c, f"mark-sent/{p['id']}?skip_email=1")


def pay(c, p, amount, **kw):
    return action(c, "record-payment", portion_id=p["id"], payment_amount=amount,
                  payment_date="2026-06-22", **kw)


def pdf(r):
    assert r.status_code == 200 and r.data.startswith(b"%PDF"), r.data[:150]
    return " ".join(" ".join(page.extract_text() or "" for page in
                             PdfReader(BytesIO(r.data)).pages).split()).replace("$ ", "$")


def invoice(c, p):
    return pdf(c.get(f"/statements/pdf/{p['id']}"))


def report(c, cid=None, output="calculate", **dates):
    q = dict(start="2026-01-01", end="2099-12-31", taxes="1", details="1")
    if cid:
        q["client"] = cid
    r = c.get("/ledger/report/" + output, query_string={**q, **dates})
    assert r.status_code == 200
    return pdf(r) if output == "pdf" else r.json


def totals(r):
    return tuple(round(r[k], 2) for k in
                 ("total_income", "total_expenses", "net_income", "tax_collected", "tax_paid"))


def taxes(c, db, cid):
    return (round(db.get_ledger_totals()["total_tax_collected"], 2),
            report(c)["tax_collected"], report(c, cid)["tax_collected"])


def test_taxable_discount(client, app_db, cid):
    create(client, app_db, cid, "session", TAXED)
    create(client, app_db, cid, "item",
           dict(ITEM, description="Adjustment", base_price="-20", tax_rate="13", fee="-22.60"))
    p, = bill(client, app_db, cid)
    text = invoice(client, p)
    entry = app_db.get_entry(p["statement"])
    send(client, p)
    pay(client, p, 90.40)
    client_doc = services(client, cid)
    print("Statement", text, "Client report", client_doc)
    assert entry["statement_total"] == 90.40
    assert (p["due"], entry["statement_tax_total"], taxes(client, app_db, cid),
            all("Tax $10.40 TOTAL $90.40" in d for d in [text, client_doc])) == (
            90.40, 10.40, (10.40,) * 3, True)


def test_three_instalments(client, app_db, cid):
    create(client, app_db, cid, "session", TAXED)
    p, = bill(client, app_db, cid)
    send(client, p)
    for amount in (37.67, 37.67, 37.66):
        pay(client, p, amount)
    assert parts(app_db, cid)[0]["paid"] == 113
    doc = report(client, cid, "pdf")
    print("Payment Record", doc)
    assert (taxes(client, app_db, cid), "Tax Collected $13.00" in doc) == ((13,) * 3, True)


def test_even_split_odd_tax(client, app_db, cid):
    guardians(client, cid)
    create(client, app_db, cid, "session", dict(TAXED, base_fee="100.05", fee="113.06"))
    ps = bill(client, app_db, cid)
    assert [p["due"] for p in ps] == [56.53, 56.53]
    docs = [invoice(client, p) for p in ps]
    print("Guardian statements", docs)
    for p in ps:
        send(client, p)
        pay(client, p, 56.53)
    assert taxes(client, app_db, cid) == (13.01,) * 3


def test_ready_statement_after_profile_change(client, app_db, cid):
    guardians(client, cid, 60)
    create(client, app_db, cid, "session", SESSION)
    ps = bill(client, app_db, cid)
    guardians(client, cid, 20)
    assert [p["due"] for p in parts(app_db, cid)] == [60, 40]
    docs = [invoice(client, p) for p in ps]
    print("Observed", docs)
    assert "TOTAL $60.00" in docs[0] and "TOTAL $40.00" in docs[1], docs


def partial(client, db, cid):
    create(client, db, cid, "session", SESSION)
    p, = bill(client, db, cid)
    send(client, p)
    return p, pay(client, p, 40)["entry_id"]


def test_bad_debt_is_no_refund(client, app_db, cid):
    p, _ = partial(client, app_db, cid)
    action(client, "write-off", portion_id=p["id"], reason="uncollectible")
    doc = report(client, cid, "pdf")
    print("Observed", doc, totals(report(client)))
    assert (totals(report(client, cid))[:3], "Refunds $0.00 Net Received $40.00" in doc) == (
        (40, 0, 40), True), doc


def test_rebill_keeps_payment(client, app_db, cid):
    p, _ = partial(client, app_db, cid)
    action(client, "write-off", portion_id=p["id"], reason="billing_error")
    bill(client, app_db, cid)
    print("Observed", parts(app_db, cid), report(client, cid))
    assert report(client, cid)["total_income"] == 40
    assert app_db.get_outstanding_balance(cid) - app_db.get_client_credit(cid, None) == 60


def test_reverse_after_rebill(client, app_db, cid):
    p, eid = partial(client, app_db, cid)
    action(client, "write-off", portion_id=p["id"], reason="billing_error")
    bill(client, app_db, cid)
    r = client.post("/statements/reverse-payment", json={"entry_id": eid})
    if r.status_code == 409:
        assert parts(app_db, cid)[0]["status"] == "written_off"
        return
    assert r.status_code == 200 and r.json["success"], r.data
    rows = parts(app_db, cid)
    assert report(client, cid)["total_income"] == 0
    print("After reversal", rows)
    assert app_db.get_outstanding_balance(cid) == 100, rows

def test_remove_second_guardian(client, app_db, cid):
    guardians(client, cid)
    create(client, app_db, cid, "item", dict(ITEM, guardian1_amount="30", guardian2_amount="70"))
    post(client, f"/client/{cid}/profile", dict(PROFILE, is_minor="on", guardian1_name="Parent One"))
    p, = bill(client, app_db, cid)
    assert p["due"] == 100
    assert "TOTAL $100.00" in invoice(client, p)


def test_payer_tax_follows_items(client, app_db, cid):
    """Design check. Assumes collected tax follows the specific payer PDF."""
    guardians(client, cid)
    for name, base, rate, first, second in [
            ("Taxable", "100", "13", "113", "0"), ("Exempt", "113", "0", "0", "113")]:
        create(client, app_db, cid, "item", dict(ITEM, description=name, base_price=base,
               tax_rate=rate, fee="113", guardian1_amount=first, guardian2_amount=second))
    a, b = bill(client, app_db, cid)
    assert [a["due"], b["due"]] == [113, 113]
    docs = [invoice(client, p) for p in (a, b)]
    assert "Tax $13.00 TOTAL $113.00" in docs[0] and "Tax $0.00 TOTAL $113.00" in docs[1]
    print("Observed", docs)
    send(client, a)
    send(client, b)
    pay(client, a, 113)
    first = taxes(client, app_db, cid)
    pay(client, b, 113)
    assert taxes(client, app_db, cid) == (13,) * 3
    assert first == (13,) * 3, docs


def fee_sources(c, path):
    page = c.get(path).text
    return json.loads(re.search(r'<script id="fee-sources-data"[^>]*>(.*?)</script>', page, re.S)[1])


def form_values(c, path, fmt, timing="ordinary", editing=False):
    # Dispatch the format selection after page initialization. Resolve settings
    # either before or after the consultation change, without a wall-clock race.
    return node(DOM + """
    get('session-data').dataset.isEdit=String(opts.editing);
    get('fee-sources-data').textContent=JSON.stringify(opts.sources);
    const fetch=async()=>({json:async()=>opts.practice});
    eval(load('session'));
    get('format').value=opts.fmt;
    get('format').dispatchEvent(new Event('change'));
    function tick(){
      get('is_consultation').checked=true;
      get('is_consultation').dispatchEvent(new Event('change'));
    }
    if (opts.timing==='early') tick();
    setImmediate(()=>{
      if (opts.timing==='late') tick();
      console.log(JSON.stringify(Object.fromEntries(
        ['base_fee','tax_rate','fee','duration'].map(k=>[k,get(k).value]))));
    });
    """, dict(editing=editing, sources=fee_sources(c, path), fmt=fmt,
              timing=timing, practice=c.get("/api/practice_info").json))


@pytest.mark.parametrize("editing", [False, True])
@pytest.mark.parametrize("timing", ["late", "early"])
def test_switch_to_paid_consultation(client, app_db, cid, editing, timing):
    for key, value in dict(base_price="40.00", tax_rate="13.00", fee="45.20", duration="30").items():
        app_db.set_setting("consultation_" + key, value)
    post(client, f"/client/{cid}/profile",
         dict(PROFILE, session_base="100", session_tax_rate="13", session_total="113"))
    path = f"/client/{cid}/session"
    if editing:
        eid, path = create(client, app_db, cid, "session", TAXED)
    fields = form_values(client, path, "individual", timing, editing)
    data = SESSION | fields | dict(is_consultation="on", service="Consultation")
    if editing:
        edit(client, app_db, eid, path, data)
    else:
        eid, path = create(client, app_db, cid, "session", data)
    saved = app_db.get_entry(eid)
    assert (saved["fee"], saved["duration"], float(app_db.get_unbilled_total(cid))) == (45.20, 30, 45.20), fields
    p, = bill(client, app_db, cid)
    assert p["due"] == 45.2 and "TOTAL $45.20" in invoice(client, p)


def shared(*names):
    """Functions from the script every page loads."""
    source = (ROOT / "web/static/js/shared_utils.js").read_text()
    return "".join(source[source.index(f"function {name}("):].split("\n}", 1)[0] + "\n}\n"
                   for name in names)


def browser_total(base):
    fn = shared("roundCents", "calculateThreeWayFee")
    return node(fn + """
    const total={value:''};
    calculateThreeWayFee({value:process.argv[1]}, {value:'13'}, total, 'base');
    console.log(JSON.stringify(total.value));
    """, base)


def linked(c, db, a, b, price, total):
    data = dict(client_ids=[a, b], format="couples", session_duration=65,
                member_fees={str(a): dict(base_fee=price, tax_rate=13, total_fee=total),
                             str(b): dict(base_fee=70, tax_rate=0, total_fee=70)})
    row = db.connect().execute("SELECT id FROM link_groups").fetchone()
    path = f"/links/{row[0]}/edit" if row else "/links/add"
    r = c.post(path, json=data)
    assert r.status_code == 204, r.data


@pytest.mark.parametrize("group", [False, True])
@pytest.mark.parametrize("editing", [False, True])
@pytest.mark.parametrize("base, expected", [(100.50, 113.57), (100.00, 113.00)])
def test_fee_to_statement(client, app_db, cid, group, editing, base, expected):
    b = app_db.add_client(dict(PROFILE, first_name="Casey", last_name="Two", type_id=1,
                               file_number="E02", email="two@example.test"))
    fmt = "couples" if group else "individual"

    def configure(price, total):
        if group:
            linked(client, app_db, cid, b, price, total)
        else:
            post(client, f"/client/{cid}/profile", dict(PROFILE, session_base=str(price),
                 session_tax_rate="13", session_total=str(total)))
    path = f"/client/{cid}/session"
    if editing:
        configure(50, 56.50)
        eid, path = create(client, app_db, cid, "session",
                           dict(SESSION, format=fmt) | form_values(client, path, fmt))
        assert app_db.get_entry(eid)["fee"] == 56.5
    screen = browser_total(base)
    configure(base, float(screen))
    fields = form_values(client, path, fmt, editing=editing)
    data = dict(SESSION, format=fmt) | fields
    if editing:
        edit(client, app_db, eid, path, data)
        assert history(app_db, eid)
    else:
        eid, path = create(client, app_db, cid, "session", data)
    saved = app_db.get_entry(eid)
    assert saved["duration"] == (65 if group else 50)
    if group:
        other = form_values(client, f"/client/{b}/session", fmt)
        create(client, app_db, b, "session", dict(SESSION, format=fmt) | other)
        p, = bill(client, app_db, cid, b)
        bp, = parts(app_db, b)
        assert bp["due"] == 70 and "TOTAL $70.00" in invoice(client, bp)
    else:
        p, = bill(client, app_db, cid)
    doc = invoice(client, p)
    assert app_db.get_entry(p["statement"])["statement_total"] == p["due"]
    result = (float(screen), float(fields["fee"]), saved["fee"], p["due"], f"TOTAL ${expected:.2f}" in doc)
    assert result == (expected,) * 4 + (True,), doc


def services(c, cid):
    return pdf(c.get(f"/client/{cid}/session-report", query_string=dict(
        start_year=2026, start_month=6, start_day=1, end_year=2026, end_month=6, end_day=30,
        include_fees="on", include_payment_status="on", include_sessions="on",
        include_absences="on", include_items="on")))


def test_guardian_item_tax_rounds_twice(client, app_db, cid):
    guardians(client, cid)
    create(client, app_db, cid, "item", dict(ITEM, base_price="100.05", tax_rate="13",
        fee="113.06", guardian1_amount="56.53", guardian2_amount="56.53"))
    a, b = bill(client, app_db, cid)
    docs = [invoice(client, p) for p in (a, b)]
    assert app_db.get_entry(a["statement"])["statement_tax_total"] == 13.01
    assert sorted(re.search(r"Subtotal .*? Tax (\S+) TOTAL", d)[1] for d in docs) == [
        "$6.50", "$6.51"], docs


def test_equal_item_credit_cancels_each_share(client, app_db, cid):
    guardians(client, cid)
    create(client, app_db, cid, "session", dict(SESSION, base_fee="10.01", fee="10.01"))
    shares = node(DOM + shared("roundCents") + """
    get('item-data').dataset={hasTwoGuardians:'true',guardian1Percent:'50'};
    get('fee').value='-10.01';
    eval(load('item')+';initGuardianData();autoPopulateGuardianSplit()');
    console.log(JSON.stringify([get('guardian1_amount').value,get('guardian2_amount').value]));
    """)
    create(client, app_db, cid, "item", dict(ITEM, base_price="-10.01", fee="-10.01",
        guardian1_amount=shares[0], guardian2_amount=shares[1]))
    result = action(client, "generate", client_ids=[cid], **JUNE)
    print("Credit split", shares, result)
    assert (shares, result["count"]) == (["-5.01", "-5.00"], 1), result


def test_rebill_keeps_applied_credit(client, app_db, cid):
    create(client, app_db, cid, "session", SESSION)
    first, = bill(client, app_db, cid)
    send(client, first)
    assert pay(client, first, 140)["credit"] == 40
    create(client, app_db, cid, "item", ITEM)
    second, = bill(client, app_db, cid)
    assert second["paid"] == 40
    send(client, second)
    action(client, "write-off", portion_id=second["id"], reason="billing_error")
    bill(client, app_db, cid)
    assert report(client, cid)["total_income"] == 140
    assert app_db.get_outstanding_balance(cid) - app_db.get_client_credit(cid, None) == 60


def test_credit_and_reversal_control(client, app_db, cid):
    create(client, app_db, cid, "session", TAXED)
    a, = bill(client, app_db, cid)
    send(client, a)
    first = pay(client, a, 169.50)
    assert first["credit"] == 56.5 and taxes(client, app_db, cid) == (13,) * 3
    create(client, app_db, cid, "absence", dict(ABS, fee="113", tax_rate="13"))
    b, = bill(client, app_db, cid)
    assert b["paid"] == 56.50 and app_db.get_client_credit(cid, None) == 0
    doc = invoice(client, b)
    print("Observed", doc)
    assert "Credit applied" in doc and "$56.50" in doc
    send(client, b)
    assert taxes(client, app_db, cid) == (19.50,) * 3
    assert client.post("/statements/reverse-payment", json={"entry_id":first["entry_id"]}).status_code == 409
    last = pay(client, b, 56.50)
    assert totals(report(client, cid)) == (226, 0, 226, 26, 0)
    assert "Tax Collected $26.00" in report(client, cid, "pdf")
    action(client, "reverse-payment", entry_id=last["entry_id"])
    assert totals(report(client, cid)) == (169.5, 0, 169.5, 19.5, 0)
    assert float(app_db.get_outstanding_balance(cid)) == 56.5


def test_ledger_and_payment_record_control(client, app_db, cid):
    create(client, app_db, cid, "session", TAXED)
    p, = bill(client, app_db, cid)
    send(client, p)
    pay(client, p, 113)
    for kind, fields in [
        ("income", dict(source="Example Studio", total_amount="56.50", tax_amount="6.50")),
        ("expense", dict(payee_name="Example Books", category_name="Books", total_amount="22.60", tax_amount="2.60")),
        ("expense", dict(payee_name=PROFILE["file_number"], category_name="Refund", total_amount="11.30", tax_amount="1.30"))]:
        path = "/ledger/" + kind
        data = dict(date="2026-06-22", description="Manual " + kind, **fields)
        post(client, path, dict(data, total_amount="1.00", tax_amount="0"))
        eid = app_db.connect().execute("SELECT MAX(id) FROM entries WHERE class=?", (kind,)).fetchone()[0]
        post(client, path + "/" + str(eid), data)
    q = dict(start="2026-06-22", end="2026-06-22")
    practice = report(client, output="pdf", **q)
    personal = report(client, cid, "pdf", **q)
    print("Observed", practice, personal)
    assert totals(report(client, **q)) == (169.5, 33.9, 135.6, 19.5, 3.9)
    assert totals(report(client, cid, **q)) == (113, 11.3, 101.7, 13, 1.3)
    t = app_db.get_ledger_totals()
    assert tuple(round(t[k], 2) for k in ("total_income", "total_expenses", "net_income", "net_tax_owing")) == (169.5, 33.9, 135.6, 15.6)
    assert all(x in practice for x in ("$169.50", "$33.90", "$135.60", "$19.50", "$3.90"))
    assert all(x in personal for x in ("$113.00", "$11.30", "$101.70", "$13.00", "$1.30"))


def test_edited_and_billed_values_control(client, app_db, cid):
    for kind, initial, amended in [
        ("session", dict(SESSION, save_draft="1"), dict(TAXED, is_consultation="on", service="Consultation",
              base_fee="40", fee="45.20", duration="30")),
        ("absence", ABS, dict(ABS, base_fee="50", tax_rate="13", fee="56.50")),
        ("item", ITEM, dict(ITEM, base_price="25", tax_rate="13", fee="28.25"))]:
        eid, path = create(client, app_db, cid, kind, initial)
        edit(client, app_db, eid, path, amended)
        assert app_db.get_entry(eid)["fee"] == float(amended["fee"])
        if kind != "session":
            assert history(app_db, eid)
    assert float(app_db.get_unbilled_total(cid)) == 129.95
    p, = bill(client, app_db, cid)
    assert (p["due"], app_db.get_entry(p["statement"])["statement_tax_total"]) == (129.95, 14.95)
    edit(client, app_db, eid, path, dict(ITEM, content="Updated wording"))
    assert app_db.get_entry(eid)["fee"] == 28.25
    for doc in [invoice(client, p), services(client, cid)]:
        print("Observed", doc)
        assert "$129.95" in doc and "$14.95" in doc


def test_zero_share_does_not_block_correction(client, app_db, cid):
    guardians(client, cid, 0)
    eid, _ = create(client, app_db, cid, "session", SESSION)
    zero, full = bill(client, app_db, cid)
    assert [zero["due"], full["due"]] == [0, 100]
    for p in (zero, full):
        send(client, p)
    action(client, "write-off", portion_id=full["id"], reason="billing_error")
    rows = parts(app_db, cid)
    print("Observed", rows, app_db.get_unbilled_total(cid), app_db.get_outstanding_balance(cid))
    assert app_db.get_unbilled_total(cid) == 100, rows
    assert app_db.get_entry(eid)["statement_id"] is None


@pytest.mark.parametrize("kind,source", [("item", ITEM), ("absence", ABS)])
def test_legacy_base_only(client, app_db, cid, kind, source):
    # Mimic an older row. A modern user need not be able to type this.
    create(client, app_db, cid, kind, dict(source, fee=""))
    r = client.get("/statements/find-unbilled", query_string=dict(start="2026-06-01", end="2026-06-30"))
    assert r.json["clients"][0]["unbilled_total"] == 100
    p, = bill(client, app_db, cid)
    assert p["due"] == 100
    docs = [invoice(client, p), services(client, cid)]
    print("Observed", docs)
    assert all("TOTAL $100.00" in doc for doc in docs), docs


def test_to_date_cards(client, app_db, monkeypatch):
    from datetime import datetime
    from importlib import import_module

    class AsOf(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 6, 15, 12, tzinfo=tz)

    monkeypatch.setattr(import_module("web.blueprints.ledger"), "datetime", AsOf)
    for day, amount in [(14, 100), (20, 50)]:
        post(client, "/ledger/income", dict(date=f"2026-06-{day}", source="Workshop", total_amount=str(amount)))
    post(client, "/ledger/expense", dict(date="2026-07-01", payee_name="Shop", category_name="Supplies", total_amount="20"))
    q = dict(start="2026-01-01", end="2026-06-15")
    assert totals(report(client, **q))[:3] == (100, 0, 100)
    assert "Net Income $100.00" in report(client, output="pdf", **q)
    page = client.get("/ledger").text
    cards = dict(re.findall(r'data-card-id="([^"]+)">\s*<div class="stat-number[^"]*">([^<]+)', page))
    assert [cards[k] for k in ("ytd-income", "ytd-expenses", "ytd-net", "mtd-income")] == [
        "$100.00", "$0.00", "$100.00", "$100.00"], cards


def test_two_statements_one_payment_control(client, app_db, cid):
    a, _ = partial(client, app_db, cid)
    create(client, app_db, cid, "item", dict(ITEM, fee="113", tax_rate="13"))
    b, = bill(client, app_db, cid)
    doc = invoice(client, b)
    assert "Previous balance $60.00" in doc and "TOTAL AMOUNT DUE $173.00" in doc
    send(client, b)
    proposal = client.get("/statements/payment-proposal", query_string=dict(portion_id=b["id"], amount=116.50)).json
    assert [row["proposed"] for row in proposal["portions"]] == [60, 56.5]
    eid = pay(client, b, 116.5)["entry_id"]
    assert [row["paid"] for row in parts(app_db, cid)] == [100, 56.5]
    assert totals(report(client, cid)) == (156.5, 0, 156.5, 6.5, 0)
    action(client, "reverse-payment", entry_id=eid)
    assert [row["paid"] for row in parts(app_db, cid)] == [40, 0]
    assert totals(report(client, cid)) == (40, 0, 40, 0, 0)


def test_guardian_credit_control(client, app_db, cid):
    guardians(client, cid, 60)
    create(client, app_db, cid, "session", SESSION)
    a, b = bill(client, app_db, cid)
    for p in (a, b):
        send(client, p)
    assert pay(client, a, 80)["credit"] == 20
    assert app_db.get_client_credit(cid, 1) == 20 and app_db.get_client_credit(cid, 2) == 0
    create(client, app_db, cid, "item", dict(ITEM, guardian1_amount="30", guardian2_amount="70"))
    c, d = bill(client, app_db, cid)
    assert [(p["due"], p["paid"]) for p in [c, d]] == [(30, 20), (70, 0)]
    assert "TOTAL AMOUNT DUE $10.00" in invoice(client, c)
    assert "TOTAL AMOUNT DUE $110.00" in invoice(client, d)
    assert app_db.get_outstanding_balance(cid) == 120


def test_fee_revision_control(client, app_db, cid):
    guardians(client, cid, 50)
    eid, path = create(client, app_db, cid, "item", ITEM)
    old = revision(app_db.get_entry(eid))
    split = dict(ITEM, guardian1_amount="0", guardian2_amount="100")
    edit(client, app_db, eid, path, split)
    assert "Guardian 1 Share" in history(app_db, eid)
    assert client.post(path, data=dict(ITEM, revision=old, fee="120", base_price="120")).status_code == 409
    edit(client, app_db, eid, path, split | dict(guardian1_amount="", guardian2_amount=""))
    assert app_db.get_entry(eid)["guardian1_amount"] is None
    assert [p["due"] for p in bill(client, app_db, cid)] == [50, 50]


def test_no_charge_control(client, app_db, cid):
    for form in [dict(TAXED, is_pro_bono="on"), dict(SESSION, is_consultation="on",
                 service="Consultation", base_fee="0", fee="0")]:
        eid, path = create(client, app_db, cid, "session", form)
        assert app_db.get_entry(eid)["fee"] == 0
        edit(client, app_db, eid, path, dict(form, content="Changed wording"))
        assert app_db.get_entry(eid)["fee"] == 0
    assert app_db.get_unbilled_total(cid) == 0
    assert action(client, "generate", client_ids=[cid], **JUNE)["count"] == 0


def test_tax_from_three_credit_rows(client, app_db, cid):
    # Generate all three exempt bills first. Direct $100 of each receipt
    # to its own statement and leave the balance on account.
    bills = []
    for day in (10, 11, 12):
        create(client, app_db, cid, "session", dict(SESSION, date=f"2026-06-{day}"))
        p, = bill(client, app_db, cid)
        send(client, p)
        bills.append(p)
    for p, amount in zip(bills, (137.67, 137.67, 137.66)):
        pay(client, p, amount, allocations=[dict(portion_id=p["id"], amount=100)])
    assert app_db.get_client_credit(cid, None) == 113
    create(client, app_db, cid, "session", TAXED)
    p, = bill(client, app_db, cid)
    assert p["paid"] == 113 and app_db.get_client_credit(cid, None) == 0
    send(client, p)
    assert report(client, cid)["total_income"] == 413
    assert taxes(client, app_db, cid) == (13,) * 3


# ---- added while fixing ------------------------------------------------------

@pytest.mark.parametrize("reason", ["uncollectible", "waived"])
def test_reversal_leaves_a_written_off_statement_closed(client, app_db, cid, reason):
    p, eid = partial(client, app_db, cid)
    action(client, "write-off", portion_id=p["id"], reason=reason)
    action(client, "reverse-payment", entry_id=eid)
    row, = parts(app_db, cid)
    assert (row["status"], row["paid"]) == ("written_off", 0)
    assert app_db.get_outstanding_balance(cid) == 0


def test_removing_a_guardian_leaves_issued_statements_alone(client, app_db, cid):
    guardians(client, cid, 60)
    create(client, app_db, cid, "session", TAXED)
    ps = bill(client, app_db, cid)
    post(client, f"/client/{cid}/profile", dict(PROFILE, is_minor="on", guardian1_name="Parent One"))
    docs = [invoice(client, p) for p in ps]
    assert "Tax $7.80 TOTAL $67.80" in docs[0] and "Tax $5.20 TOTAL $45.20" in docs[1], docs


def test_a_statement_from_before_line_shares_still_prints(client, app_db, cid):
    guardians(client, cid, 60)
    create(client, app_db, cid, "session", TAXED)
    ps = bill(client, app_db, cid)
    app_db.connect().execute("UPDATE statement_portions SET line_shares = NULL")
    app_db.connect().commit()
    docs = [invoice(client, p) for p in ps]
    assert "TOTAL $67.80" in docs[0] and "TOTAL $45.20" in docs[1], docs
    for p, amount in zip(ps, (67.80, 45.20), strict=True):
        send(client, p)
        pay(client, p, amount)
    assert taxes(client, app_db, cid) == (13,) * 3


def test_a_guardian_who_really_paid_still_holds_up_a_correction(client, app_db, cid):
    guardians(client, cid, 60)
    eid, _ = create(client, app_db, cid, "session", SESSION)
    a, b = bill(client, app_db, cid)
    for p in (a, b):
        send(client, p)
    pay(client, a, 60)
    action(client, "write-off", portion_id=b["id"], reason="billing_error")
    assert app_db.get_entry(eid)["statement_id"] == a["statement"]
    assert parts(app_db, cid)[0]["status"] == "paid"


def test_an_old_bad_debt_entry_is_not_a_refund(client, app_db, cid):
    p, _ = partial(client, app_db, cid)
    action(client, "write-off", portion_id=p["id"], reason="uncollectible")
    # As EdgeCase booked it until 2.1.
    app_db.connect().execute(
        "INSERT INTO entries (class, ledger_type, created_at, modified_at, description,"
        " ledger_date, total_amount, tax_amount, statement_id)"
        " SELECT 'expense', 'expense', created_at, modified_at, 'Uncollectible',"
        " ledger_date, 60, 0, statement_id FROM entries WHERE class = 'income'")
    app_db.connect().commit()
    assert totals(report(client, cid))[:3] == (40, 0, 40)
    assert "Refunds $0.00" in report(client, cid, "pdf")


@pytest.mark.parametrize("amount, expected", [
    (113.565, 113.57), (-113.565, -113.57), (1.005, 1.01), (110.524875, 110.52), (0, 0)])
def test_page_rounding_matches_the_server(amount, expected):
    from core.money import money_float
    page = node(shared("roundCents")
                + "console.log(JSON.stringify(roundCents(JSON.parse(process.argv[1])[0])))",
                [amount])
    assert page == expected == money_float(amount)


def test_an_existing_database_gains_the_line_shares_column(app_db, cid):
    conn = app_db.connect()
    conn.execute("ALTER TABLE statement_portions DROP COLUMN line_shares")
    conn.commit()
    app_db._initialize_schema()
    assert "line_shares" in {r[1] for r in conn.execute("PRAGMA table_info(statement_portions)")}
