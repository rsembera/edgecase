"""Outside review, part 3 (privacy): a document holds what its form promised.

notes/Outside_Review_2026-12.md. The attendance report printed amounts with
fees turned off; the export's count missed files on Communications; both
guardians' statements downloaded under one name.
"""
from io import BytesIO

import pytest
from pypdf import PdfReader
from reportlab.pdfgen import canvas

PERIOD = {"start_year": "2026", "start_month": "06", "start_day": "01",
          "end_year": "2026", "end_month": "06", "end_day": "30"}
DAY = "2026-06-16"


def _submit(client, path, data):
    response = client.post(path, data=data)
    assert response.status_code == 302, (path, response.status_code)


def _text(response):
    assert response.status_code == 200 and response.mimetype == "application/pdf"
    return "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(response.data)).pages)


def _file(marker, suffix=".pdf"):
    buf = BytesIO()
    if suffix == ".pdf":
        pdf = canvas.Canvas(buf)
        pdf.drawString(80, 700, marker)
        pdf.save()
    else:
        buf.write(b"plain")
    buf.seek(0)
    return {"files[]": (buf, marker + suffix), "file_descriptions[]": ""}


@pytest.fixture
def record(client, app_db):
    cid = app_db.add_client({"first_name": "Piper", "last_name": "Example",
                             "file_number": "EX701", "type_id": 1})
    root = f"/client/{cid}"
    _submit(client, root + "/profile", {
        "first_name": "Piper", "last_name": "Example", "file_number": "EX701",
        "email": "piper@example.test"})
    _submit(client, root + "/session", {
        "date": DAY, "session_time": "10:00", "duration": "50", "modality": "in-person",
        "format": "individual", "service": "ExampleCare", "base_fee": "145.00",
        "tax_rate": "0", "fee": "145.00", "content": "Narrative"})
    return cid, root


def _communication(client, root, day=DAY, **files):
    _submit(client, root + "/communication", {
        "description": "Letter to school", "recipient": "from_client", "comm_type": "email",
        "date": day, "comm_time": "11:00", "content": "Text", **files})


def _upload(client, root, **files):
    _submit(client, root + "/upload", {
        "description": "Signed form", "date": DAY, "upload_time": "12:00", "content": "Text",
        **files})


def _statements(client, db, cid):
    response = client.post("/statements/generate", json={
        "client_ids": [cid], "start_date": "2026-06-01", "end_date": "2026-06-30"})
    assert response.get_json()["count"] == 1
    return db.connect().execute(
        "SELECT id, guardian_number FROM statement_portions WHERE client_id = ? "
        "ORDER BY guardian_number", (cid,)).fetchall()


def _issue(client, portion_id):
    assert client.post(f"/statements/mark-sent/{portion_id}?skip_email=1", json={}
                       ).get_json()["success"]


# --- the attendance report ---------------------------------------------------

@pytest.mark.parametrize("fees", [False, True])
@pytest.mark.parametrize("status", [False, True])
@pytest.mark.parametrize("paid", [0, 45, 145])
def test_no_amount_appears_unless_fees_were_asked_for(client, app_db, record, fees, status, paid):
    cid, root = record
    (portion, _), = _statements(client, app_db, cid)
    _issue(client, portion)
    if paid:
        conn = app_db.connect()
        conn.execute("UPDATE statement_portions SET amount_paid = ?, status = ? WHERE id = ?",
                     (paid, "paid" if paid == 145 else "partial", portion))
        conn.commit()
    query = dict(PERIOD, include_sessions="on")
    if fees:
        query["include_fees"] = "on"
    if status:
        query["include_payment_status"] = "on"
    text = _text(client.get(root + "/session-report", query_string=query))

    label = {0: "Owing", 45: "Partial", 145: "Paid"}[paid]
    assert (label in text) == status
    assert ("145.00" in text) == fees
    assert ("balance owing" in text) == (fees and status and paid < 145)
    if not fees:
        assert "$" not in text


# --- the export's count --------------------------------------------------------

def _export(client, root, kinds, **period):
    query = dict(types=list(kinds), **(period or {"all_time": "1"}))
    counted = client.get(root + "/export/calculate", query_string=query).get_json()
    return counted, _text(client.get(root + "/export/pdf", query_string=query))


@pytest.mark.parametrize("kinds,names", [
    (["upload"], ["FormPage"]),
    (["communication"], ["LetterPage"]),
    (["communication", "upload"], ["LetterPage", "FormPage"]),
    (["session"], [])])
def test_the_count_names_every_file_the_pdf_holds(client, record, kinds, names):
    _, root = record
    _communication(client, root, **_file("LetterPage"))
    _upload(client, root, **_file("FormPage"))
    counted, text = _export(client, root, kinds)
    pages = [line.strip() for line in text.splitlines()
             if line.strip() in ("LetterPage", "FormPage")]
    assert sorted(pages) == sorted(names)
    assert counted["attachments"] == len(names)
    assert sorted(f["name"] for f in counted["files"]) == sorted(n + ".pdf" for n in names)
    assert all(f["outcome"] == "included" for f in counted["files"])


@pytest.mark.parametrize("name,expect", [(".pdf", "included"), (".csv", "listed")])
def test_an_items_files_travel_with_it(client, record, name, expect):
    """Items take files too (a letter, a report), and the export left them
    out without a word: neither in the PDF nor in the count."""
    _, root = record
    _submit(client, root + "/item", {
        "description": "Letter for work", "item_date": DAY, "item_time": "13:00",
        "base_price": "10", "fee": "10", "content": "Text", **_file("ItemPage", name)})
    counted, text = _export(client, root, ["item"])
    assert [f["outcome"] for f in counted["files"]] == [expect]
    assert "ItemPage" + name in text
    assert ("ItemPage" in [line.strip() for line in text.splitlines()]) == (name == ".pdf")


def test_guardians_addresses_are_in_the_export(client, record):
    _, root = record
    _submit(client, root + "/profile", {
        "first_name": "Piper", "last_name": "Example", "file_number": "EX701",
        "is_minor": "1", "has_guardian2": "1", "guardian1_name": "Robin Example",
        "guardian1_address": "1 North Street\nOttawa", "guardian2_name": "Alex Example",
        "guardian2_address": "2 South Street", "guardian1_amount": "60",
        "guardian2_amount": "40"})
    _, text = _export(client, root, ["profile"])
    assert "1 North Street / Ottawa" in text and "2 South Street" in text


def test_a_statement_filed_by_edgecase_is_counted(client, app_db, record):
    cid, root = record
    (portion, _), = _statements(client, app_db, cid)
    _issue(client, portion)
    counted, text = _export(client, root, ["communication"])
    assert "ExampleCare" in text and "145.00" in text
    assert counted["attachments"] == 1
    assert counted["files"][0]["name"].startswith("Statement_EX701_")


def test_files_outside_the_dates_are_not_counted(client, record):
    _, root = record
    _communication(client, root, day="2026-05-02", **_file("LetterPage"))
    counted, text = _export(client, root, ["communication"], **PERIOD)
    assert counted["attachments"] == 0 and counted["total"] == 0
    assert "LetterPage" not in text


def test_a_file_the_pdf_cannot_hold_is_said_to_be_left_out(client, app_db, record):
    from core.config import resolve_attachment_path
    cid, root = record
    _upload(client, root, **_file("Spreadsheet", ".csv"))
    _communication(client, root, **_file("LetterPage"))
    letter, = app_db.get_client_entries(cid, "communication")
    import os
    os.remove(resolve_attachment_path(app_db.get_attachments(letter["id"])[0]["filepath"]))
    counted, _ = _export(client, root, ["communication", "upload"])
    assert {f["name"]: f["outcome"] for f in counted["files"]} == {
        "Spreadsheet.csv": "listed", "LetterPage.pdf": "missing"}


# --- guardians' statements -------------------------------------------------------

def test_each_guardians_statement_has_its_own_name(client, app_db, record):
    cid, root = record
    _submit(client, root + "/profile", {
        "first_name": "Piper", "last_name": "Example", "file_number": "EX701",
        "is_minor": "1", "has_guardian2": "1",
        "guardian1_name": "Robin Example", "guardian1_email": "robin@example.test",
        "guardian2_name": "Alex Example", "guardian2_email": "alex@example.test",
        "guardian1_amount": "60", "guardian2_amount": "40"})
    portions = _statements(client, app_db, cid)
    for portion, number in portions:
        name = client.get(f"/statements/pdf/{portion}").headers["Content-Disposition"]
        assert f"Statement_EX701_guardian{number}_" in name
        assert "Robin" not in name and "Alex" not in name
        _issue(client, portion)
    filed = [a["filename"] for e in app_db.get_client_entries(cid, "communication")
             for a in app_db.get_attachments(e["id"])]
    assert len(set(filed)) == 2


def test_a_client_who_pays_for_themselves_keeps_the_plain_name(client, app_db, record):
    cid, _ = record
    (portion, _), = _statements(client, app_db, cid)
    name = client.get(f"/statements/pdf/{portion}").headers["Content-Disposition"]
    assert "Statement_EX701_2" in name and "guardian" not in name
