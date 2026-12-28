"""Only these documents belong in the public repository.

Plans, reviews, status and session notes are kept in a separate private
repository (`notes/`, which this one ignores). A new document stays private
unless it is deliberately added here.
"""
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = {
    ".github/ISSUE_TEMPLATE.md",
    "CHANGELOG.md",
    "README.md",
    "SECURITY.md",
    "docs/Architecture_Decisions.md",
    "docs/Backup_Rules.md",
    "docs/Database_Schema.md",
    "docs/Linux_Packaging_Guide.md",
    "docs/Mac_Packaging_Guide.md",
    "pdf/fonts/LICENSE_DEJAVU.txt",
    "requirements-dev.txt",
    "requirements.txt",
    "web/static/fonts/OFL.txt",
    "web/static/fonts/README.txt",
}


def test_no_other_documents_are_published():
    listed = subprocess.run(["git", "ls-files", "*.md", "*.txt", "*.docx", "*.pdf", "docs", "notes"],
                            cwd=ROOT, capture_output=True, text=True)
    if listed.returncode or not listed.stdout:
        pytest.skip("not a git checkout")
    extra = [f for f in listed.stdout.splitlines()
             if f not in PUBLIC and not f.startswith("docs/screenshots/")]
    assert not extra
