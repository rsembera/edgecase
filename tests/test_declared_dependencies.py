"""A fresh `pip install -e .` must install everything EdgeCase imports.

Flask-WTF was missing from pyproject.toml, so anyone who followed the README
got an app that would not start. The working copies never showed it: they are
installed from requirements.txt, which had it.
"""
import ast
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = ('ai', 'core', 'pdf', 'utils', 'web')

# Import name -> distribution, where they differ.
DISTRIBUTION = {
    'PIL': 'pillow',
    'argon2': 'argon2-cffi',
    'flask_wtf': 'flask-wtf',
    'llama_cpp': 'llama-cpp-python',
    'sqlcipher3': 'sqlcipher3-wheels',
}


def _name(requirement):
    return re.match(r'[A-Za-z0-9._-]+', requirement)[0].lower().replace('_', '-')


def test_every_import_is_a_declared_dependency():
    project = tomllib.loads((ROOT / 'pyproject.toml').read_text())['project']
    declared = {_name(r) for r in project['dependencies']}
    declared |= {_name(r) for r in project['optional-dependencies']['ai']}

    missing = {}
    files = [ROOT / 'main.py']
    for package in PACKAGES:
        files += (ROOT / package).rglob('*.py')
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module]
            else:
                continue
            for name in names:
                top = name.split('.')[0]
                if (top in sys.stdlib_module_names or top in PACKAGES
                        or (ROOT / f'{top}.py').exists()
                        or (path.parent / f'{top}.py').exists()):
                    continue
                dist = DISTRIBUTION.get(top, top.lower().replace('_', '-'))
                if dist not in declared:
                    missing.setdefault(dist, set()).add(str(path.relative_to(ROOT)))
    assert not missing
