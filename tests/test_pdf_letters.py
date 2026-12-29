"""Names in any alphabet print in every PDF, not only on statements and signed
forms. The client export and the ledger report still printed black boxes; found
by testing the packaged 2.1 app (2026-12-29)."""
import io
import re
from pathlib import Path

import pytest
from pypdf import PdfReader

NAMES = ["Wałęsa", "Đặng", "Ελένη", "Иван", "林美玲", "김민지"]
ROOT = Path(__file__).resolve().parent.parent


def text_of(pdf):
    return "".join(p.extract_text() for p in PdfReader(pdf).pages)


@pytest.mark.parametrize("name", NAMES)
def test_client_export(app_db, name):
    from pdf.client_export import generate_client_export_pdf
    cid = app_db.add_client({"file_number": "T1", "first_name": "Zoë", "last_name": name, "type_id": 1})
    app_db.add_entry({"client_id": cid, "class": "profile", "description": name,
                      "emergency_contact_name": name})
    e = app_db.add_entry({"client_id": cid, "class": "session", "description": "Session 1",
                          "session_date": 1781841600, "fee": 0,
                          "content": f"Plain {name} & co.\n\n**bold {name}** and *slanted {name}*\n\n- {name}"})
    app_db.lock_entry(e)
    app_db.add_to_edit_history(e, f"Notes: <del>{name}</del> <strong>new</strong>")
    out = text_of(generate_client_export_pdf(db=app_db, client_id=cid, entry_types=["profile", "session"]))
    assert "■" not in out and out.count(name) >= 8, out


@pytest.mark.parametrize("name", NAMES)
def test_ledger_report(app_db, tmp_path, name):
    from pdf.ledger_report import generate_ledger_report_pdf
    app_db.set_setting("practice_name", f"Practice {name}")
    cat = app_db.add_expense_category(name)
    app_db.add_entry({"client_id": None, "class": "income", "ledger_type": "income", "ledger_date": 1781841600,
                      "total_amount": 10, "tax_amount": 0, "source": name, "description": name})
    app_db.add_entry({"client_id": None, "class": "expense", "ledger_type": "expense", "ledger_date": 1781841600,
                      "total_amount": 5, "tax_amount": 0, "category_id": cat, "description": name})
    path = tmp_path / "r.pdf"
    generate_ledger_report_pdf(app_db, 1767225600, 1798761600, str(path),
                               start_date_str="2026-01-01", end_date_str="2026-12-31")
    out = text_of(str(path))
    assert "■" not in out and out.lower().count(name.lower()) >= 6, out


def test_no_pdf_uses_the_plain_paragraph():
    """ReportLab's own Paragraph is only for files whose text all goes through
    generator.esc()."""
    for f in (ROOT / "pdf").glob("*.py"):
        code = f.read_text()
        if re.search(r"from reportlab\.platypus import (\([^)]*|[^\n(]*)\bParagraph\b(?! as)", code):
            assert "with_fonts(" in code or "from pdf.generator import" in code, f.name
