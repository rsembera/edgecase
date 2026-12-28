"""
EdgeCase Flask Application
Main web interface for EdgeCase Equalizer
"""

from flask import Flask, g, render_template, request, redirect, url_for, jsonify, session
from pathlib import Path
import time
import os
from werkzeug.utils import secure_filename


def _get_secret_key() -> bytes:
    """Get or create persistent SECRET_KEY.
    
    Key is stored in data/.secret_key file. Generated once on first run,
    then reused for all subsequent app starts. This ensures:
    - Sessions persist across app restarts
    - Each installation has a unique key
    """
    from core.config import DATA_DIR
    secret_file = DATA_DIR / '.secret_key'
    
    # Check environment variable first (for advanced users)
    env_key = os.environ.get('EDGECASE_SECRET_KEY')
    if env_key:
        return env_key.encode() if isinstance(env_key, str) else env_key
    
    # Use persisted key if it exists
    if secret_file.exists():
        return secret_file.read_bytes()
    
    # Generate new key and persist it
    secret_file.parent.mkdir(parents=True, exist_ok=True)
    key = os.urandom(24)
    secret_file.write_bytes(key)
    os.chmod(secret_file, 0o600)  # Owner read/write only
    
    return key

# ============================================================================
# STARTUP RESTORE CHECK
# Must happen BEFORE database is opened
# ============================================================================

from utils import backup as backup_utils

_restore_result = None
try:
    _restore_result = backup_utils.complete_restore()
    if _restore_result:
        print(f"✔ Restore completed from {_restore_result['original_date'][:10]}")
except backup_utils.RestoreStuckError as e:
    print(f"✗ {e}")
    _restore_result = {'error': str(e), 'stuck': True}
except Exception as e:
    # Undone: the practice is as it was, and the restore is still prepared
    print(f"✗ Restore failed: {e}")
    _restore_result = {'error': str(e)}

# ============================================================================
# FLASK APP SETUP
# ============================================================================

from web.blueprints.auth import auth_bp
from web.blueprints.settings import settings_bp
from web.blueprints.types import types_bp
from web.blueprints.links import links_bp
from web.blueprints.clients import clients_bp
from web.blueprints.entries import entries_bp
from web.blueprints.ledger import ledger_bp
from web.blueprints.scheduler import scheduler_bp
from web.blueprints.statements import statements_bp
from web.blueprints.backups import backups_bp
from web.blueprints.ai import ai_bp
from web.blueprints.airlock import airlock_bp

from flask_wtf.csrf import CSRFProtect

app = Flask(__name__)
app.config['SECRET_KEY'] = _get_secret_key()

# Static asset cache-busting: a per-process version appended to asset URLs
# (?v=...) so browsers fetch fresh CSS/JS after every server restart.
# Safari in particular reuses its in-memory copy of subresources within a
# session even when the server supports conditional revalidation, which
# makes "is it fixed or is it cached?" a real failure mode after updates.
app.config['STATIC_VERSION'] = str(int(time.time()))


@app.context_processor
def inject_static_version():
    return {'static_v': app.config['STATIC_VERSION']}


@app.context_processor
def inject_currency_symbol():
    """The practice's currency symbol, for script on every page
    (window.CURRENCY_SYMBOL in base.html). '$' until a practice is open."""
    from core.money import get_currency_symbol
    db = app.config.get('db')
    try:
        code = db.get_setting('currency', 'CAD') if db else 'CAD'
    except Exception:
        code = 'CAD'
    return {'currency_symbol': get_currency_symbol(code)}


@app.context_processor
def inject_restore_pending():
    """Say on every page that a restore is waiting: nothing can be saved
    until EdgeCase restarts or the restore is cancelled."""
    return {'restore_pending': bool(backup_utils.check_restore_pending())}


@app.context_processor
def inject_app_version():
    from core.config import APP_VERSION, APP_RELEASE_NAME
    return {'app_version': APP_VERSION, 'app_release_name': APP_RELEASE_NAME}


@app.context_processor
def inject_password_policy():
    """One source of truth for the password rule.

    The three screens that set a password each render their own hint and
    live-validation message; without this they would hardcode the number in
    six places and drift the moment it changed.
    """
    from web.blueprints.auth import MIN_PASSWORD_LENGTH
    return {'min_password_length': MIN_PASSWORD_LENGTH}


@app.context_processor
def inject_recovery_key_pending():
    """Surface an unacknowledged recovery key to every template.

    Deliberately a persistent banner rather than a one-shot modal: a key the
    user never wrote down is exactly the state that must not be dismissible by
    accident, and the flag survives restarts and crashes. Fails closed to
    False — a banner that cannot be computed must not break the app.

    has_recovery_key drives whether the login page offers the recovery route at
    all; a v1/v2 install must not advertise a door it does not have.
    """
    try:
        from core import migrate_crypto
        return {
            'recovery_key_pending': migrate_crypto.recovery_key_pending(),
            'has_recovery_key': migrate_crypto.has_recovery_key(),
        }
    except Exception:
        return {'recovery_key_pending': False, 'has_recovery_key': False}


# ============================================================================
# HOST HEADER VALIDATION (DNS rebinding protection)
#
# EdgeCase binds to localhost, but localhost binding alone does not stop
# DNS rebinding: a malicious page in the user's own browser can point its
# domain at 127.0.0.1 and then issue requests that the browser treats as
# same-origin — bypassing both same-origin policy and the CSRF JSON
# exemption below, whose safety argument assumes cross-origin requests
# stay cross-origin. Rebound requests arrive with the attacker's domain in
# the Host header, so rejecting unexpected Hosts kills the technique for
# every endpoint, including the login page.
#
# Allowed by default: localhost, 127.0.0.1, ::1 (any port).
# In LAN mode (EDGECASE_LAN=1): additionally private-range and
# Tailscale CGNAT (100.64/10) IP literals — covers "iPad on home Wi-Fi"
# and Tailscale-IP access without admitting public DNS names.
# EDGECASE_ALLOWED_HOSTS (comma-separated) covers anything else, e.g. a
# Tailscale MagicDNS hostname.
# ============================================================================

_LOCAL_HOSTNAMES = {'localhost', '127.0.0.1', '::1'}


def _host_is_allowed(host: str) -> bool:
    """Return True if the request's Host header is an expected local host."""
    import ipaddress
    if not host:
        return False
    # Strip the port: '[::1]:8080' → '::1', 'localhost:8080' → 'localhost'
    if host.startswith('['):
        hostname = host.partition(']')[0].lstrip('[')
    else:
        hostname = host.rsplit(':', 1)[0] if ':' in host else host
    hostname = hostname.lower().rstrip('.')

    if hostname in _LOCAL_HOSTNAMES:
        return True

    extra = os.environ.get('EDGECASE_ALLOWED_HOSTS', '')
    if hostname in {h.strip().lower() for h in extra.split(',') if h.strip()}:
        return True

    if os.environ.get('EDGECASE_LAN') == '1':
        try:
            ip = ipaddress.ip_address(hostname)
        except ValueError:
            return False  # LAN mode admits IP literals, not DNS names
        return (ip.is_private or ip.is_loopback
                or ip in ipaddress.ip_network('100.64.0.0/10'))

    return False


@app.before_request
def validate_host_header():
    """Reject requests whose Host header is not a recognized local host.

    Runs before everything else (including the login page and static
    files) — a DNS-rebound request must never reach any handler.
    """
    if not _host_is_allowed(request.host):
        return ('Invalid Host header. EdgeCase only accepts requests '
                'addressed to localhost (or configured LAN hosts).'), 403


@app.before_request
def stop_if_restore_is_stuck():
    """A restore that failed and could not be undone leaves files out of
    place. Opening, or worse creating, a practice over them would do harm."""
    failed = app.config.get('RESTORE_FAILED')
    if failed and failed.get('stuck') and request.endpoint != 'static':
        return render_template('restore_stuck.html', error=failed['error']), 503


# CSRF Protection - protects form submissions
# JSON API requests are exempt (protected by same-origin policy)
csrf = CSRFProtect(app)
app.config['WTF_CSRF_CHECK_DEFAULT'] = False  # We'll check manually for forms only

@app.before_request
def csrf_protect_forms():
    """Apply CSRF protection to form submissions, not JSON/fetch APIs."""
    if request.method in ['POST', 'PUT', 'DELETE', 'PATCH']:
        # Skip CSRF for JSON API requests only. JSON is not a CORS "simple"
        # content type, so a cross-origin JSON POST requires a preflight that
        # same-origin policy blocks — the exemption is safe.
        # The type itself, not a search for the words: "application/x-www-form-
        # urlencoded; application/json" is still a form.
        if request.mimetype == 'application/json':
            return
        # NOTE: multipart/form-data is deliberately NOT exempt (CODE_REVIEW M4).
        # Multipart IS a CORS "simple" type — a plain cross-origin <form> can
        # submit it with no preflight — so file-upload routes must carry a
        # token. All multipart submissions (templates with
        # enctype="multipart/form-data" and JS FormData uploads in
        # settings.js) include a csrf_token field.
        # For form submissions (urlencoded and multipart), validate CSRF
        csrf.protect()

# Session cookie configuration (explicit settings for cross-browser compatibility)
app.config['SESSION_COOKIE_NAME'] = 'edgecase_session'  # Unique name to avoid conflicts
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SECURE'] = False  # Set True if using HTTPS
app.config['PERMANENT_SESSION_LIFETIME'] = 86400  # 24 hours max cookie lifetime

# File upload limit (50MB)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024

@app.after_request
def add_security_headers(response):
    """Add security headers to all responses."""
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    # CSP: allow self for scripts/styles, inline for Jinja templates, data: for fonts
    # In desktop mode, also allow unsafe-eval for pywebview JS injection
    import os
    script_src = "'self' 'unsafe-inline'"
    if os.environ.get('EDGECASE_DESKTOP') == '1':
        script_src += " 'unsafe-eval'"
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; "
        f"script-src {script_src}; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "font-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'"
    )
    # Never let the browser keep a copy of anything but versioned static
    # assets: pages and PDFs carry client data, and a cached response also
    # replays stale headers (Safari re-served an old PDF response, headers
    # and all, after the server had changed — 2026-09-12).
    if not request.path.startswith('/static/'):
        response.headers['Cache-Control'] = 'no-store, max-age=0'
        response.headers['Pragma'] = 'no-cache'
    return response

# Database will be set after login
app.config['db'] = None

@app.teardown_appcontext
def close_db_connection(exception=None):
    """Close the request thread's DB connection under the dev server (CODE_REVIEW M16).

    Database.connect() keeps one SQLCipher connection per thread
    (threading.local), and Database.close() closes only the calling
    thread's connection. Two serving modes:

    - waitress (production: web/cli.py, desktop.py) uses a fixed thread
      pool, so connections are bounded and reused across requests. Closing
      per request there would re-run SQLCipher's expensive key derivation
      (~480k PBKDF2 iterations) on every request — so we leave pooling alone.
    - werkzeug dev server (web/cli.py --dev runs app.run(debug=True)) spawns
      a NEW thread per request, so each request's connection would leak until
      thread GC. Close it here; the KDF cost per request is acceptable in dev.
    """
    if app.debug:
        db = app.config.get('db')
        if db is not None:
            try:
                db.close()
            except Exception:
                pass  # never let teardown mask the real response/error

@app.teardown_request
def rollback_unfinished_transaction(exception=None):
    """Never let one request's unfinished writes ride into the next.

    Database.connect() hands every request on a worker thread the same
    connection. A handler that raises (or returns an error) after its
    first INSERT/UPDATE but before commit() leaves those writes pending in
    the connection's implicit transaction — and the NEXT request served by
    that thread commits them along with its own. Found 2026-11-11: a
    mark-sent that failed while copying the PDF left its "Statement
    Generated" entry pending, and an unrelated settings save committed it.

    A request that finished its work has committed, so a transaction still
    open here is by definition unfinished: roll it back. This is the net
    under every route; the per-route try/rollback blocks stay, since they
    also produce the right error response.
    """
    db = app.config.get('db')
    if db is None:
        return
    try:
        conn = getattr(db._local, 'conn', None)
        if conn is not None and conn.in_transaction:
            conn.rollback()
            print(f"[DB] Rolled back unfinished writes from "
                  f"{request.method} {request.path}")
    except Exception:
        pass  # never let teardown mask the real response/error


# Store restore result for display (if any)
if _restore_result and 'error' not in _restore_result:
    app.config['RESTORE_COMPLETED'] = _restore_result
elif _restore_result:
    app.config['RESTORE_FAILED'] = _restore_result

def init_all_blueprints(db):
    """Initialize all blueprints with database instance after login."""
    from web.blueprints.clients import init_blueprint as init_clients
    from web.blueprints.entries import init_blueprint as init_entries
    from web.blueprints.ledger import init_blueprint as init_ledger
    from web.blueprints.statements import init_blueprint as init_statements
    from web.blueprints.scheduler import init_blueprint as init_scheduler
    from web.blueprints.types import init_blueprint as init_types
    from web.blueprints.settings import init_blueprint as init_settings
    from web.blueprints.links import init_blueprint as init_links
    from web.blueprints.backups import init_blueprint as init_backups
    from web.blueprints.ai import init_blueprint as init_ai
    from web.blueprints.airlock import init_blueprint as init_airlock
    
    init_clients(db)
    init_entries(db)
    init_ledger(db)
    init_statements(db)
    init_scheduler(db)
    init_types(db)
    init_settings(db)
    init_links(db)
    init_backups(db)
    init_ai(db)
    init_airlock(db)

# Ensure data directory exists
from core.config import DATA_DIR
DATA_DIR.mkdir(exist_ok=True)

# Register blueprints (but don't initialize with db yet - that happens after login)
app.register_blueprint(auth_bp)
app.register_blueprint(settings_bp)
app.register_blueprint(types_bp)
app.register_blueprint(links_bp)
app.register_blueprint(clients_bp)
app.register_blueprint(entries_bp)
app.register_blueprint(ledger_bp)
app.register_blueprint(scheduler_bp)
app.register_blueprint(statements_bp, url_prefix='/statements')
app.register_blueprint(backups_bp)
app.register_blueprint(ai_bp)
app.register_blueprint(airlock_bp)

from datetime import datetime         

@app.template_filter('timestamp_to_date')
def timestamp_to_date(timestamp):
    """Convert Unix timestamp to readable date."""
    if not timestamp:
        return '-'
    return datetime.fromtimestamp(timestamp).strftime('%Y-%m-%d')

@app.template_filter('earlier_text')
def earlier_text_filter(edit):
    from core.db.edit_history import earlier_text
    return earlier_text(edit)

@app.template_filter('close_tags')
def close_tags(html_string):
    """Ensure all HTML tags are properly closed to prevent DOM poisoning.

    Templates emit edit-history descriptions as
    `{{ ... | close_tags | safe }}`. The only real HTML allowed in that
    string is the <del>/<strong> diff markup produced by
    web.utils.generate_content_diff, which HTML-escapes user content
    before adding those tags (CODE_REVIEW M17) — so counting the literal
    generated tags here is safe: user-typed "<strong>" arrives as
    "&lt;strong&gt;" and is not counted or rendered as a tag.
    """
    if not html_string:
        return html_string

    # Escape everything that is not one of the generated diff tags. Most of
    # a description is plain values written straight in, and until
    # 2026-11-11 those reached the page unescaped (core.db.edit_history).
    from core.db.edit_history import sanitize_history_html
    html_string = sanitize_history_html(html_string)

    # Count unclosed tags
    open_strong = html_string.count('<strong>') - html_string.count('</strong>')
    open_del = html_string.count('<del>') - html_string.count('</del>')
    
    # Close any unclosed tags
    result = html_string
    for _ in range(max(0, open_strong)):
        result += '</strong>'
    for _ in range(max(0, open_del)):
        result += '</del>'
    
    return result

@app.errorhandler(413)
def file_too_large(e):
    """Handle file upload exceeding MAX_CONTENT_LENGTH."""
    # Check if this is an AJAX request
    if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': False, 'error': 'File too large. Maximum size is 50MB.'}), 413
    # For regular form submissions, flash and redirect back
    from flask import flash
    flash('File too large. Maximum size is 50MB.', 'error')
    return redirect(request.referrer or url_for('clients.index'))

@app.before_request
def require_login():
    """Redirect to login if not authenticated or session expired."""
    # Update desktop heartbeat on any request
    heartbeat_func = app.config.get('HEARTBEAT_CALLBACK')
    if heartbeat_func:
        heartbeat_func()
    
    # Allow access to login page, static files, and session status endpoints without auth
    # auth.recover / auth.recover_reset are unauthenticated by necessity: they
    # are the route for someone who cannot log in. They are gated instead by
    # the recovery key itself, plus the same rate limiter as /login.
    # auth.restore_* are the disaster-recovery routes for someone whose
    # database is GONE — the one person a login gate would lock out. They
    # are gated inside the blueprint instead: dead once a database exists,
    # and protected by a recovery CSRF token.
    allowed_endpoints = ['auth.login', 'auth.logout', 'auth.migrate_stream',
                         'auth.rotate_stream',
                         'auth.recover', 'auth.recover_reset',
                         'auth.restore_page', 'auth.restore_search',
                         'auth.restore_scan', 'auth.restore_browse',
                         'auth.restore_prepare',
                         'static', 'session_status', 'keepalive', 'heartbeat']
    if request.endpoint in allowed_endpoints:
        return
    
    # Helper to check if this is an API/AJAX request expecting JSON
    def is_api_request():
        # Check if request accepts JSON
        if request.accept_mimetypes.best == 'application/json':
            return True
        # Check if request has JSON content-type
        if request.content_type and 'application/json' in request.content_type:
            return True
        # Check if it's an API route
        if request.path.startswith('/api/'):
            return True
        return False
    
    # Check if database is connected (user is logged in)
    db = app.config.get('db')
    if not db:
        if is_api_request():
            return jsonify({'success': False, 'error': 'session_expired', 'message': 'Please log in again'}), 401
        return redirect(url_for('auth.login'))

    # The unlocked database is app-global, so it cannot by itself prove
    # *this* client logged in — without this check, any cookieless request
    # (another device in LAN mode, or any local process) gets full access
    # the moment anyone is logged in anywhere. The cookie must carry the
    # marker set at login AND belong to the current unlock: a cookie from
    # an earlier one is not logged in (web/session_state.py).
    from web import session_state
    # The desktop shell fetching a file for the system viewer / Downloads
    # folder: no cookie, but a single-use ticket it minted in-process.
    if session_state.redeem_desktop_ticket():
        return
    if not session_state.session_is_current():
        if is_api_request():
            return jsonify({'success': False, 'error': 'not_authenticated', 'message': 'Please log in'}), 401
        return redirect(url_for('auth.login'))

    now = time.time()
    if session_state.session_expired(db, now):
        if session_state.another_session_active(db, now):
            # This session sat idle while another is in use (the iPad left
            # open, work continuing on the Mac). End this one only: closing
            # the database would discard whatever is unsaved in the other.
            session_state.forget_session()
        else:
            # Session expired - claim the db, then run backup. Claiming
            # under the same lock /logout uses means a second request
            # arriving after the timeout (two tabs on wake, parallel
            # fetches) finds nothing and cannot start a concurrent backup
            # check; it just falls through to the login redirect below.
            from web.blueprints.auth import _logout_claim_lock
            with _logout_claim_lock:
                claimed = app.config.get('db')
                app.config['db'] = None
            if claimed:
                print("[Timeout] Session expired, running backup check...")
                try:
                    from web.cli import _run_shutdown_backup
                    _run_shutdown_backup(claimed, label="Timeout")
                except Exception as e:
                    print(f"[Timeout] Backup error: {e}")
                claimed.close()
                from core.encryption import forget_keys
                forget_keys()
            session_state.forget_session()

        if is_api_request():
            return jsonify({'success': False, 'error': 'session_expired', 'message': 'Session timed out. Please log in again'}), 401
        return redirect(url_for('auth.login', timeout=1))

    # Update last activity timestamp
    session_state.touch(now)
    if session_state.timeout_seconds(db) is None:  # "Never" option
        return

    # Check for restore completion message (show once)
    if 'restore_shown' not in session:
        restore_info = app.config.pop('RESTORE_COMPLETED', None)
        if restore_info:
            session['restore_shown'] = True
            session['restore_message'] = f"Restored from backup: {restore_info['original_date'][:10]}"


# Requests that change something but must work while a restore waits: getting
# in and out, and choosing, changing or cancelling the restore itself.
_ALLOWED_DURING_RESTORE = {
    'auth.login', 'auth.logout', 'auth.recover', 'auth.recover_reset',
    'auth.restore_search', 'auth.restore_scan', 'auth.restore_browse',
    'auth.restore_prepare', 'backups.prepare_restore', 'backups.cancel_restore',
    'session_status', 'keepalive', 'heartbeat', 'static',
}


@app.before_request
def refuse_changes_during_restore():
    """See web/restore_gate.py. Runs after require_login."""
    from web import restore_gate
    from web.blueprints.auth import is_first_run
    if request.method in ('GET', 'HEAD', 'OPTIONS'):
        return
    if request.endpoint in _ALLOWED_DURING_RESTORE and not (
            request.endpoint == 'auth.login' and is_first_run()):
        return
    if restore_gate.begin_change():
        g.change_running = True
        return
    if request.path.startswith('/api/') or request.is_json or (
            request.headers.get('X-Requested-With') == 'XMLHttpRequest'):
        return jsonify({'success': False, 'error': restore_gate.MESSAGE}), 409
    # Pages are never cached (add_security_headers), so Back would open an
    # empty form. Anything long enough to miss is handed back here.
    typed = [value for name, value in request.form.items()
             if len(value) > 30 and name != 'csrf_token' and 'password' not in name]
    return render_template('restore_waiting.html', typed=typed), 409


@app.teardown_request
def change_finished(exception=None):
    if g.pop('change_running', False):
        from web import restore_gate
        restore_gate.end_change()


# ============================================================================
# SESSION TIMEOUT WARNING API
# ============================================================================

@app.route('/api/session-status')
def session_status():
    """Return session timeout status for frontend warning system."""
    from web import session_state
    db = app.config.get('db')
    if not db or not session_state.session_is_current():
        return jsonify({'logged_in': False})
    
    try:
        timeout_minutes = int(db.get_setting('session_timeout', '30'))
    except (ValueError, TypeError):
        timeout_minutes = 30
    
    # If timeout is 0 ("Never"), no warning needed
    if timeout_minutes == 0:
        return jsonify({
            'logged_in': True,
            'timeout_minutes': 0,
            'seconds_remaining': None,
            'warning_needed': False
        })
    
    last_activity = session.get('last_activity', time.time())
    elapsed = time.time() - last_activity
    timeout_seconds = timeout_minutes * 60
    seconds_remaining = max(0, timeout_seconds - elapsed)
    
    # Warning thresholds (proportional to timeout):
    # 15 min -> warn at 2 min (120s)
    # 30 min -> warn at 3 min (180s)
    # 60+ min -> warn at 5 min (300s)
    if timeout_minutes <= 15:
        warning_threshold = 135
    elif timeout_minutes <= 30:
        warning_threshold = 195
    else:
        warning_threshold = 315
    
    return jsonify({
        'logged_in': True,
        'timeout_minutes': timeout_minutes,
        'seconds_remaining': int(seconds_remaining),
        'warning_threshold': warning_threshold,
        'warning_needed': seconds_remaining <= warning_threshold and seconds_remaining > 0
    })


@app.route('/api/keepalive', methods=['POST'])
def keepalive():
    """Extend session when user clicks 'Stay Logged In'."""
    from web import session_state
    db = app.config.get('db')
    if not db or not session_state.session_is_current():
        return jsonify({'success': False, 'error': 'Not logged in'}), 401

    # This endpoint is exempt from require_login (the warning modal must be
    # able to reach it), so it has to apply the timeout itself: a session
    # that has already expired stays expired. Without this, one keepalive
    # brought a two-hour-idle session back with no password.
    if session_state.session_expired(db):
        return jsonify({'success': False, 'error': 'session_expired'}), 401

    session_state.touch()
    return jsonify({'success': True})


@app.route('/api/heartbeat')
def heartbeat():
    """Simple endpoint to check if server is running."""
    return jsonify({'ok': True})


# ============================================================================
# RESTORE MESSAGE API
# ============================================================================

@app.route('/api/restore-message')
def get_restore_message():
    """Get and clear any pending restore completion message."""
    message = session.pop('restore_message', None)
    return jsonify({'message': message})


# Note: This file should not be run directly. Use main.py or `python -m edgecase`
# The CLI uses Waitress for production serving with proper security settings.
