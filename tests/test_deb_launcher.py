"""The Linux package must start on a computer other than the one that built it.

Its launcher ran `source venv/bin/activate`, and that file holds the path the
venv was made in. Up to 2.0.5 the package could only start where that folder
still existed (found installing 2.1 on Apollo, 2026-12-29).
"""
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parent.parent / "packaging" / "build_deb.sh").read_text()


def test_the_launcher_does_not_use_activate():
    launcher = SCRIPT.split('usr/bin/edgecase" << \'EOF\'\n')[1].split("\nEOF")[0]
    commands = [x for x in launcher.splitlines() if x and not x.startswith("#")]
    assert commands == ["cd /opt/edgecase", 'exec venv/bin/python desktop.py "$@"']


def test_the_package_asks_for_the_python_it_was_built_with():
    """Its libraries are in lib/python3.X, which no other version reads."""
    assert "python3 (>= ${PYVER})" in SCRIPT and "python3 (<< " in SCRIPT
