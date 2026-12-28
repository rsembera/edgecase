#!/usr/bin/env python
"""Regenerate the body of the website's schema.html and routes.html from the code.

Run from the edgecase repo root with the venv python:
    venv/bin/python tools/gen_site_reference.py /path/to/edgecase-website/docs

Keeps each page's chrome (everything outside <article>, and the
previous/next links at its end) and rebuilds the article from the live schema and Flask url_map, so the
reference pages cannot drift from the code between releases.
"""
import html
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TABLE_PURPOSE = {
    'clients': 'Client records',
    'client_types': 'Status categories (Active, Inactive, custom)',
    'entries': 'Unified entry storage (the core)',
    'link_groups': 'Couples / family / group therapy',
    'client_links': 'Link group membership with per-member fees',
    'entry_links': 'Links between entries across clients',
    'attachments': 'Encrypted file uploads',
    'expense_categories': 'User-defined expense categories',
    'payees': 'Expense payee names (autocomplete)',
    'income_payors': 'Income payor names (autocomplete)',
    'settings': 'Application configuration',
    'archived_clients': 'Minimal record kept after retention deletion',
    'statement_portions': 'Per-payer statement balances and status',
    'payment_allocations': 'Which statements each payment settled; NULL portion = credit',
    'insurance_providers': 'Provider numbers printed for clients of each insurer',
    'intake_invitations': 'Online intake links: who each is for, its forms and its status',
    'retired_file_numbers': 'Numbers a client had before; never given to anyone else',
}

BP_PURPOSE = {
    'auth': 'Login, first run, recovery key, disaster recovery',
    'clients': 'Client list, client file, profile, retention',
    'entries': 'Session, communication, absence, item, upload forms; redaction; edit history',
    'statements': 'Unbilled search, generation, sending, payments, write-offs',
    'ledger': 'Income, expenses, financial and payment-record reports',
    'links': 'Link groups',
    'types': 'Client types',
    'backups': 'Backup, restore, retention settings',
    'scheduler': 'Calendar events',
    'settings': 'Practice settings, security, AI model management',
    'ai': 'AI Scribe',
    'airlock': 'Online intake: invitations, review, import, consent text',
    'app': 'Session keepalive and status endpoints registered on the app itself, not a blueprint',
}


def with_added_columns(lines, columns):
    """Columns that arrived by ALTER TABLE, put after the original ones."""
    held = {ln.split()[0] for ln in lines}
    new = ['%s %s,' % (name, kind) for name, kind in columns if name not in held]
    if not new:
        return lines
    at = next((i for i, ln in enumerate(lines) if ln.startswith(('FOREIGN', 'UNIQUE', 'PRIMARY'))),
              len(lines))
    if at == len(lines):
        lines = lines[:-1] + [lines[-1] + ',']
        new[-1] = new[-1].rstrip(',')
    return lines[:at] + new + lines[at:]


def real_columns():
    """{table: [(column, type)]} from a database EdgeCase has just made."""
    from core.database import Database
    db = Database(os.path.join(tempfile.mkdtemp(prefix='ec-schema-'), 'edgecase.db'))
    cur = db.connect().cursor()
    names = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return {n: [(c[1], c[2]) for c in cur.execute(f'PRAGMA table_info({n})')] for n in names}


def schema_sql():
    src = (ROOT / 'core' / 'database.py').read_text()
    added = real_columns()
    out = []
    for m in re.finditer(r'CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\s*\)', src, re.S):
        name, body = m.group(1), m.group(2)
        lines = [ln.strip() for ln in body.strip().splitlines()]
        lines = [ln for ln in lines if ln and not ln.startswith('--')]
        lines = with_added_columns(lines, added.get(name, []))
        out.append((name, 'CREATE TABLE %s (\n    %s\n);' % (name, '\n    '.join(lines))))
    return out


def routes():
    os.environ.setdefault('EDGECASE_DATA', tempfile.mkdtemp(prefix='ec-routes-'))
    os.environ.setdefault('EDGECASE_FAST_KDF', '1')
    from web.app import app
    rules = [r for r in app.url_map.iter_rules() if r.endpoint != 'static']
    by_bp = {}
    for r in rules:
        bp = r.endpoint.split('.')[0] if '.' in r.endpoint else 'app'
        methods = sorted(m for m in r.methods if m not in ('HEAD', 'OPTIONS'))
        by_bp.setdefault(bp, []).append((r.rule, ', '.join(methods), r.endpoint.split('.')[-1]))
    for bp in by_bp:
        by_bp[bp].sort()
    return by_bp, len(rules)


def replace_article(path, article_html):
    s = Path(path).read_text()
    a = s.index('<article>') + len('<article>')
    b = s.index('<div class="pager">', a)
    Path(path).write_text(s[:a] + article_html + s[b:])


def build_schema(tables):
    rows = '\n'.join('<tr><td><code>%s</code></td><td>%s</td></tr>' % (n, html.escape(TABLE_PURPOSE[n]))
                     for n, _ in tables)
    sections = '\n'.join('<h2>%s</h2>\n<p>%s.</p>\n<pre><code>%s</code></pre>'
                         % (n, html.escape(TABLE_PURPOSE[n]), html.escape(sql)) for n, sql in tables)
    return '''
<p>EdgeCase uses SQLite with SQLCipher encryption. There are %d tables. Everything in a client\'s file is an entry, and all entries share one table. This page is generated from <code>core/database.py</code>.</p>
<h2>Tables at a glance</h2>
<div class="scroll"><table>
<thead><tr><th>Table</th><th>Purpose</th></tr></thead>
<tbody>
%s
</tbody>
</table></div>
%s
''' % (len(tables), rows, sections)


def build_routes(by_bp, total):
    order = list(BP_PURPOSE)
    assert set(by_bp) <= set(order), set(by_bp) - set(order)
    sections = []
    for bp in order:
        rows = '\n'.join('<tr><td><code>%s</code></td><td>%s</td><td><code>%s</code></td></tr>'
                         % (html.escape(rule), methods, fn) for rule, methods, fn in by_bp[bp])
        name = 'app (no blueprint)' if bp == 'app' else bp
        sections.append('''<h2>%s</h2>
<p>%s. %d route%s.</p>
<div class="scroll"><table>
<thead><tr><th>Route</th><th>Methods</th><th>Handler</th></tr></thead>
<tbody>
%s
</tbody>
</table></div>''' % (name, html.escape(BP_PURPOSE[bp]), len(by_bp[bp]), '' if len(by_bp[bp]) == 1 else 's', rows))
    return '''
<p>There are %d routes in %d blueprints, plus %d on the app itself, listed last. Routes under <code>/restore</code> and <code>/recover</code> can be reached without logging in, on purpose: see <a href="backups.html">Backups</a>. This page is generated from the running app.</p>
%s
''' % (total - len(by_bp['app']), len(by_bp) - 1, len(by_bp['app']), '\n'.join(sections))


def main():
    docs = Path(sys.argv[1])
    tables = schema_sql()
    by_bp, total = routes()
    replace_article(docs / 'schema.html', build_schema(tables))
    replace_article(docs / 'routes.html', build_routes(by_bp, total))
    print('schema: %d tables; routes: %d across %d blueprints' % (len(tables), total, len(by_bp)))


if __name__ == '__main__':
    main()
