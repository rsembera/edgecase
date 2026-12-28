"""Session entry routes (create + edit, with numbering/amendment).

Extracted from the entries.py split (Step B-I).
"""
from datetime import datetime

import sqlcipher3 as sqlite3
from flask import render_template, request, redirect, url_for
from web.utils import parse_date_from_form, get_today_date_parts, get_link_group_fees
from web.blueprints.entries.common import (
    entries_bp, get_db, numbered_sessions, renumber_sessions, safe_float,
    safe_int, safe_money, session_description)
from web.blueprints.entries.saving import create_entry, revision, save_entry


def _is_draft(form):
    """A draft save, or AI Scribe, which works on drafts."""
    return form.get('save_draft') == '1' or form.get('ai_scribe') == '1'


def _session_from_form(form, old=None):
    """What a session form means, the same for a new session, a draft and an
    amendment. The no-charge rule used to be in one of the three."""
    billed = bool(old and old.get('statement_id') is not None)
    data = {
        'modality': form.get('modality'),
        'format': form.get('format'),
        'service': form.get('service') or None,
        'session_time': form.get('session_time') or None,
        'mood': form.get('mood') or None,
        'affect': form.get('affect') or None,
        'risk_assessment': form.get('risk_assessment') or None,
        'content': form.get('content') or None,
    }
    if billed:
        # On a statement: what was billed stays as it was billed
        data.update({field: old.get(field) for field in (
            'session_date', 'duration', 'base_fee', 'tax_rate', 'fee',
            'is_consultation', 'is_pro_bono', 'description')})
        return data

    consultation = 1 if form.get('is_consultation') else 0
    pro_bono = 1 if form.get('is_pro_bono') and not consultation else 0
    data.update({
        'session_date': parse_date_from_form(form),
        'duration': safe_int(form.get('duration')),
        'is_consultation': consultation,
        'is_pro_bono': pro_bono,
        # A consultation costs what the form says, which Settings fills in.
        # Until 2026-12-28 it was saved as free whatever the form showed.
        'base_fee': 0 if pro_bono else safe_money(form.get('base_fee')),
        'tax_rate': 0 if pro_bono else safe_float(form.get('tax_rate')),
        'fee': 0 if pro_bono else safe_money(form.get('fee')),
        'description': session_description(
            (old or {}).get('session_number') or 999, consultation, pro_bono),
    })
    return data


@entries_bp.route('/client/<int:client_id>/session', methods=['GET', 'POST'])
def create_session(client_id):
    """Create a new session entry for a client."""
    db = get_db()
    client = db.get_client(client_id)
    if not client:
        return "Client not found", 404
    
    client_type = db.get_client_type(client['type_id'])
    
    if request.method == 'POST':
        with db.transaction():
            # Numbered with the rest once it is in; 999 is never seen
            entry_id = create_entry(db, {
                'client_id': client_id, 'class': 'session',
                'session_number': None if request.form.get('is_consultation') else 999,
                **_session_from_form(request.form)}, draft=_is_draft(request.form))
            renumber_sessions(client_id)

        # Check if AI Scribe button was clicked - redirect there instead
        if request.form.get('ai_scribe'):
            return redirect(url_for('ai.scribe_page', entry_id=entry_id))

        return redirect(url_for('clients.client_file', client_id=client_id))
    
    # GET - show form
    date_parts = get_today_date_parts()

    # Calculate preview session number
    all_sessions = db.get_client_entries(client_id, 'session')
    dated_sessions = numbered_sessions(all_sessions)

    offset = client.get('session_offset', 0)
    today_timestamp = int(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    sessions_before_today = sum(1 for s in dated_sessions if s['session_date'] <= today_timestamp)
    preview_session_number = sessions_before_today + offset + 1

    prev_session_id = None
    next_session_id = None

    # Prepare fee sources
    profile = db.get_profile_entry(client_id)
    profile_override = None
    if profile and profile.get('session_total'):
        profile_override = {
            'base': profile['session_base'],
            'tax': profile['session_tax_rate'],
            'total': profile['session_total']
        }

    if profile:
        profile_fees = {
            'base': profile.get('session_base') or 0,
            'tax': profile.get('session_tax_rate') or 0,
            'total': profile.get('session_total') or 0,
            'duration': profile.get('default_session_duration') or 50
        }
    else:
        profile_fees = {
            'base': 0,
            'tax': 0,
            'total': 0,
            'duration': 50
        }
        
    link_group_fees = get_link_group_fees(db, client_id, include_duration=True)

    conn = db.connect()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Consultations are excluded: their service is auto-set to "Consultation",
    # which must not carry forward into a billable session.
    cursor.execute("""
        SELECT service FROM entries
        WHERE client_id = ? AND class = 'session' AND service IS NOT NULL
          AND COALESCE(is_consultation, 0) = 0
        ORDER BY session_date DESC, created_at DESC
        LIMIT 1
    """, (client_id,))
    
    last_service_row = cursor.fetchone()
    last_service = last_service_row['service'] if last_service_row else None
    

    return render_template('entry_forms/session.html',
                        client=client,
                        client_type=client_type,
                        profile_override=profile_override,
                        profile_fees=profile_fees,
                        link_group_fees=link_group_fees,
                        last_service=last_service,
                        **date_parts,
                        next_session_number=preview_session_number,
                        is_edit=False,
                        prev_session_id=prev_session_id,
                        next_session_id=next_session_id)


@entries_bp.route('/client/<int:client_id>/session/<int:entry_id>', methods=['GET', 'POST'])
def edit_session(client_id, entry_id):
    """Edit an existing session entry."""
    db = get_db()
    
    # Get client info
    client = db.get_client(client_id)
    if not client:
        return "Client not found", 404
    
    # Get client type for defaults
    client_type = db.get_client_type(client['type_id'])
    
    # Get existing session entry
    session_entry = db.get_entry(entry_id)
    
    # Verify entry belongs to this client (CODE_REVIEW M6)
    if not session_entry or session_entry['class'] != 'session' or session_entry['client_id'] != client_id:
        return "Session not found", 404
    
    # Redirect to redacted view if this entry has been redacted
    if session_entry.get('is_redacted'):
        return redirect(url_for('entries.view_redacted_entry', 
                                client_id=client_id, entry_id=entry_id))
    
    if request.method == 'POST':
        with db.transaction():
            session_entry = db.get_entry(entry_id)
            # Draft and AI Scribe saves exist only for UNLOCKED drafts. The form
            # hides both buttons once an entry is locked, but a stale tab still
            # has them, and honouring the flag there rewrote a locked note with
            # no amendment trail. On a locked entry the save is an amendment.
            was_locked = bool(session_entry.get('locked'))
            data = _session_from_form(request.form, session_entry)
            if data['is_consultation']:
                data['session_number'] = None
            save_entry(db, session_entry, data,
                       draft=_is_draft(request.form) and not was_locked)
            # The date, or whether it is a consultation, may have changed
            renumber_sessions(client_id)

        if request.form.get('ai_scribe') and not was_locked:
            return redirect(url_for('ai.scribe_page', entry_id=entry_id))

        return redirect(url_for('clients.client_file', client_id=client_id))
    
    # GET request - show form with existing data
    
    # Get all sessions for this client (ordered by date, then by ID)
    all_sessions = db.get_client_entries(client_id, 'session')
    # Filter out sessions without dates
    dated_sessions = [s for s in all_sessions if s.get('session_date')]
    # Sort by date (oldest first), then by ID for stable ordering when dates match
    dated_sessions.sort(key=lambda s: (s['session_date'], s['id']))
    
    # Find current session index
    current_index = None
    for i, s in enumerate(dated_sessions):
        if s['id'] == entry_id:
            current_index = i
            break
    
    # Determine prev/next session IDs (prev = older, next = newer)
    prev_session_id = dated_sessions[current_index - 1]['id'] if current_index is not None and current_index > 0 else None
    next_session_id = dated_sessions[current_index + 1]['id'] if current_index is not None and current_index < len(dated_sessions) - 1 else None
    
    # Parse session date into year, month, day for dropdowns
    session_year = None
    session_month = None
    session_day = None
    if session_entry.get('session_date'):
        session_dt = datetime.fromtimestamp(session_entry['session_date'])
        session_year = session_dt.year
        session_month = session_dt.month
        session_day = session_dt.day
    
    # Prepare fee sources for JavaScript (same as create_session)
    # 1. Profile Override (if exists)
    profile = db.get_profile_entry(client_id)
    profile_override = None
    if profile and profile.get('session_total'):
        profile_override = {
            'base': profile['session_base'],
            'tax': profile['session_tax_rate'],
            'total': profile['session_total']
        }

    # 2. Get individual session fees from Profile
    if profile:
        profile_fees = {
            'base': profile.get('session_base') or 0,
            'tax': profile.get('session_tax_rate') or 0,
            'total': profile.get('session_total') or 0,
            'duration': profile.get('default_session_duration') or 50
        }
    else:
        profile_fees = {
            'base': 0,
            'tax': 0,
            'total': 0,
            'duration': 50
        }
    
    # 3. Link Groups (by format)
    link_group_fees = get_link_group_fees(db, client_id, include_duration=True)

    # Check if entry is locked
    is_locked = db.is_entry_locked(entry_id)
    
    # Get edit history if locked
    edit_history = db.get_edit_history(entry_id) if is_locked else []
    
    return render_template('entry_forms/session.html',
                         client=client,
                         client_type=client_type,
                         session=session_entry,
                         revision=revision(session_entry),
                         profile_override=profile_override,
                         profile_fees=profile_fees,
                         link_group_fees=link_group_fees,
                         session_year=session_year,
                         session_month=session_month,
                         session_day=session_day,
                         is_edit=True,
                         is_locked=is_locked,
                         is_billed=session_entry.get('statement_id') is not None,
                         edit_history=edit_history,
                         prev_session_id=prev_session_id,
                         next_session_id=next_session_id)
