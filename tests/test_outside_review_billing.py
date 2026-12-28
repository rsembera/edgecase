"""Outside review, part 4 (billing), from Gemini's read-through.

notes/Outside_Review_2026-12.md lists each claim and what became of it.
"""
from datetime import datetime
from decimal import Decimal
from io import BytesIO

import pytest
from pypdf import PdfReader

from core.billing import compute_statement_totals, entry_tax, line_tax
from core.money import dec

D = Decimal


@pytest.fixture
def cid(app_db):
    return app_db.add_client({"first_name": "Elena", "last_name": "Example",
                              "file_number": "ER-1", "type_id": 1})


def _ts(day):
    return int(datetime.fromisoformat(day + "T10:00").timestamp())


def _session(db, cid, day, fee, base=None, rate=0):
    eid = db.add_entry({"client_id": cid, "class": "session", "description": "Session",
                        "service": "Psychotherapy", "session_date": _ts(day), "duration": 50,
                        "base_fee": fee if base is None else base, "tax_rate": rate, "fee": fee})
    db.lock_entry(eid)
    return eid


def _item(db, cid, day, fee, base=None, rate=0, **more):
    eid = db.add_entry({"client_id": cid, "class": "item", "description": "Adjustment",
                        "item_date": _ts(day), "base_price": fee if base is None else base,
                        "tax_rate": rate, "fee": fee, **more})
    db.lock_entry(eid)
    return eid


def _bill(client, db, cid, month, send=True):
    """Portion ids of the statement for one month, oldest guardian first."""
    r = client.post("/statements/generate", json={
        "client_ids": [cid], "start_date": f"2026-{month}-01", "end_date": f"2026-{month}-28"})
    sid = r.get_json()["generated"][0]["statement_id"]
    ids = [row[0] for row in db.connect().execute(
        "SELECT id FROM statement_portions WHERE statement_entry_id = ? "
        "ORDER BY guardian_number", (sid,))]
    if send:
        for pid in ids:
            assert _send(client, pid).status_code == 200
    return ids


def _send(client, pid):
    return client.post(f"/statements/mark-sent/{pid}?skip_email=1", json={})


def _pay(client, pid, amount, day="2026-10-20"):
    r = client.post("/statements/record-payment", json={
        "portion_id": pid, "payment_amount": amount, "payment_date": day}).get_json()
    assert r["success"], r
    return r["entry_id"]


def _write_off(client, pid, reason="billing_error"):
    return client.post("/statements/write-off", json={"portion_id": pid, "reason": reason})


def _portion(db, pid):
    row = db.connect().execute("SELECT amount_due, amount_paid, status FROM "
                               "statement_portions WHERE id = ?", (pid,)).fetchone()
    return dec(row[0]), dec(row[1]), row[2]


def _tax(db):
    return sum((dec(r[0]) for r in db.connect().execute(
        "SELECT tax_amount FROM entries WHERE class = 'income'")), D(0)) + \
        db.get_credit_tax_applied()


# --- a cancelled statement gives back what was paid on it -----------------------

def _reprice(db, eid, fee):
    db.update_entry(eid, {"fee": fee, "base_fee": fee}, allow_locked=True)


@pytest.mark.parametrize("how", ["payment", "credit"])
def test_correcting_a_bill_does_not_charge_twice(client, app_db, cid, how):
    """$50 paid on a $150 statement that should have said $140: the client
    owes $90 on the corrected one, not $140."""
    if how == "credit":                    # $50 left over from September
        _session(app_db, cid, "2026-09-10", 100)
        _pay(client, _bill(client, app_db, cid, "09")[0], 150, "2026-09-20")
    eid = _session(app_db, cid, "2026-10-10", 150)
    wrong, = _bill(client, app_db, cid, "10")
    if how == "payment":
        _pay(client, wrong, 50)
    assert _portion(app_db, wrong)[1] == 50

    r = _write_off(client, wrong).get_json()
    assert r["success"] and r["returned_to_credit"] == 50
    assert app_db.get_client_credit(cid, None) == 50
    assert _portion(app_db, wrong)[1:] == (0, "written_off")
    note = app_db.get_client_entries(cid, "communication")
    assert any("**Returned to Credit:** $50.00" in (e["content"] or "") for e in note)

    _reprice(app_db, eid, 140)
    right, = _bill(client, app_db, cid, "10")
    assert _portion(app_db, right)[:2] == (140, 50)
    assert app_db.get_client_credit(cid, None) == 0


def test_a_payment_on_a_cancelled_statement_can_still_be_reversed(client, app_db, cid):
    _session(app_db, cid, "2026-10-10", 150)
    pid, = _bill(client, app_db, cid, "10")
    paid = _pay(client, pid, 50)
    _write_off(client, pid)
    assert client.post("/statements/reverse-payment", json={"entry_id": paid}).status_code == 200
    assert app_db.get_client_credit(cid, None) == 0
    assert _portion(app_db, pid)[1:] == (0, "written_off")


def test_tax_is_not_counted_twice_after_a_correction(client, app_db, cid):
    eid = _session(app_db, cid, "2026-10-10", 113, 100, 13)
    pid, = _bill(client, app_db, cid, "10")
    _pay(client, pid, 56.5)
    assert _tax(app_db) == D("6.50")
    _write_off(client, pid)
    assert _tax(app_db) == 0
    app_db.update_entry(eid, {"fee": 56.5, "base_fee": 50}, allow_locked=True)
    _bill(client, app_db, cid, "10")
    assert _tax(app_db) == D("6.50")


def test_other_write_offs_leave_payments_alone(client, app_db, cid):
    _session(app_db, cid, "2026-10-10", 150)
    pid, = _bill(client, app_db, cid, "10")
    _pay(client, pid, 50)
    assert _write_off(client, pid, "waived").get_json()["returned_to_credit"] == 0
    assert _portion(app_db, pid)[1:] == (50, "written_off")
    assert app_db.get_client_credit(cid, None) == 0


def test_an_untraceable_payment_stops_the_correction(client, app_db, cid):
    _session(app_db, cid, "2026-10-10", 150)
    pid, = _bill(client, app_db, cid, "10")
    _pay(client, pid, 50)
    conn = app_db.connect()
    conn.execute("DELETE FROM payment_allocations")
    conn.commit()
    assert _write_off(client, pid).status_code == 409
    assert _portion(app_db, pid) == (150, 50, "partial")


# --- tax on credits ----------------------------------------------------------------

@pytest.mark.parametrize("fee,base,tax", [
    (113, 100, 13), (-56.5, -50, "-6.50"), (100, 100, 0), (-50, -50, 0),
    (100, 120, 0), (-50, -40, "-10.00"), (-50, -60, 0)])
def test_tax_has_the_sign_of_its_line(fee, base, tax):
    assert line_tax(fee, base) == D(str(tax))


def test_a_taxed_credit_reduces_the_tax(client, app_db, cid):
    _session(app_db, cid, "2026-10-10", 113, 100, 13)
    _item(app_db, cid, "2026-10-12", -56.5, -50, 13)
    pid, = _bill(client, app_db, cid, "10")
    assert _portion(app_db, pid)[0] == D("56.50")
    pdf = client.get(f"/statements/pdf/{pid}")
    text = "\n".join(p.extract_text() for p in PdfReader(BytesIO(pdf.data)).pages)
    assert "56.50" in text and "63.00" not in text      # it used to total $63.00
    _pay(client, pid, 56.5)
    assert _tax(app_db) == D("6.50")


def test_statement_totals_with_a_taxed_credit():
    entries = [{"class": "session", "base_fee": 100, "fee": 113},
               {"class": "item", "base_price": -50, "fee": -56.5}]
    assert compute_statement_totals(entries) == (D("56.50"), D("6.50"))
    assert entry_tax(entries[1]) == D("-6.50")


# --- tax to the cent ------------------------------------------------------------------

def test_instalments_collect_exactly_the_statements_tax(client, app_db, cid):
    _session(app_db, cid, "2026-10-10", 113, 100, 13)
    pid, = _bill(client, app_db, cid, "10")
    for amount in (37.67, 37.67, 37.66):
        _pay(client, pid, amount)
    assert _portion(app_db, pid)[2] == "paid"
    assert _tax(app_db) == 13                            # it used to be 12.99


def test_two_guardians_collect_exactly_the_statements_tax(client, app_db, cid):
    app_db.add_entry({"client_id": cid, "class": "profile", "description": "p", "is_minor": 1,
                      "guardian1_name": "Pat", "has_guardian2": 1, "guardian2_name": "Chris",
                      "guardian1_pays_percent": 50, "guardian2_pays_percent": 50})
    _session(app_db, cid, "2026-10-10", 89.89)
    _item(app_db, cid, "2026-10-11", 10.11, 9.10, 11.1, guardian1_amount=5.05,
          guardian2_amount=5.06)
    one, two = _bill(client, app_db, cid, "10")
    _pay(client, one, 50)
    _pay(client, two, 50)
    assert _tax(app_db) == D("1.01")                     # it used to be 1.02


def test_credit_and_payment_together_collect_exactly_the_tax(client, app_db, cid):
    _session(app_db, cid, "2026-09-10", 100)
    _pay(client, _bill(client, app_db, cid, "09")[0], 137.67, "2026-09-20")
    _session(app_db, cid, "2026-10-10", 113, 100, 13)
    pid, = _bill(client, app_db, cid, "10")
    _pay(client, pid, 37.67)
    _pay(client, pid, 37.66)
    assert _portion(app_db, pid)[2] == "paid" and _tax(app_db) == 13


def test_an_old_payments_missing_tax_is_not_put_on_the_next(client, app_db, cid):
    _session(app_db, cid, "2026-10-10", 113, 100, 13)
    pid, = _bill(client, app_db, cid, "10")
    _pay(client, pid, 56.5)
    conn = app_db.connect()
    conn.execute("UPDATE payment_allocations SET tax_amount = NULL")
    conn.commit()
    second = _pay(client, pid, 56.5)
    assert dec(app_db.get_entry(second)["tax_amount"]) == D("6.50")


# --- smaller ------------------------------------------------------------------------------

def test_a_statement_is_sent_once(client, app_db, cid):
    _session(app_db, cid, "2026-10-10", 150)
    pid, = _bill(client, app_db, cid, "10")
    assert _send(client, pid).status_code == 409
    assert len(app_db.get_client_entries(cid, "communication")) == 1


def test_the_unbilled_list_adds_up_in_cents(client, app_db, cid):
    for amount in (19.99, 19.99, 19.90):
        _item(app_db, cid, "2026-10-10", amount)
    found = client.get("/statements/find-unbilled?start=2026-10-01&end=2026-10-31").get_json()
    assert found["clients"][0]["unbilled_total"] == 59.88
