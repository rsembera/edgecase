"""Absence entry routes.

Extracted from the entries.py split (Step B-I).
"""
from datetime import datetime

from flask import render_template, request, redirect, url_for
from web.utils import get_link_group_fees
from web.blueprints.entries.common import entries_bp, get_db, safe_float, safe_money
from web.blueprints.entries.saving import SaveRefused, create_entry, revision, save_entry


def _day(text, what):
    """Midnight on a YYYY-MM-DD date, or None if it was left blank."""
    if not text:
        return None
    try:
        return int(datetime.strptime(text, '%Y-%m-%d').timestamp())
    except ValueError:
        # A malformed date is a mistake in the form, not a 500 (CODE_REVIEW L12)
        raise SaveRefused(f"Invalid date: please enter the {what} date as YYYY-MM-DD.")


def _absence_from_form(form, old=None):
    data = {
        'description': form['description'],
        'absence_time': form.get('absence_time', ''),
        'content': form.get('content', ''),
    }
    if old and old.get('statement_id') is not None:
        # On a statement: what was billed stays as it was billed
        return {**data, **{field: old.get(field) for field in (
            'format', 'absence_date', 'base_fee', 'tax_rate', 'fee')}}
    return {**data,
            'format': form.get('format', ''),
            'absence_date': _day(form.get('date'), 'absence'),
            'base_fee': safe_money(form.get('base_fee'), 0),
            'tax_rate': safe_float(form.get('tax_rate'), 0),
            'fee': safe_money(form.get('fee'), 0)}


@entries_bp.route('/client/<int:client_id>/absence', methods=['GET', 'POST'])
def create_absence(client_id):
    """Create a new absence entry for a client."""
    db = get_db()
    client = db.get_client(client_id)
    if not client:
        return "Client not found", 404
    
    client_type = db.get_client_type(client['type_id'])
    
    if request.method == 'POST':
        data = _absence_from_form(request.form)
        with db.transaction():
            create_entry(db, {'client_id': client_id, 'class': 'absence', **data})
        return redirect(url_for('clients.client_file', client_id=client_id))
    
    # GET - show form
    from datetime import date
    today = date.today().strftime('%Y-%m-%d')
    
    # Get profile for fee information
    profile = db.get_profile_entry(client_id)
    
    # Build profile fees dict
    if profile:
        profile_fees = {
            'base': profile.get('session_base') or 0,
            'tax': profile.get('session_tax_rate') or 0,
            'total': profile.get('session_total') or 0
        }
    else:
        profile_fees = {
            'base': 0,
            'tax': 0,
            'total': 0
        }
    
    # Get link group fees
    link_group_fees = get_link_group_fees(db, client_id)

    return render_template('entry_forms/absence.html',
                         client=client,
                         client_type=client_type,
                         today=today,
                         profile_fees=profile_fees,
                         link_group_fees=link_group_fees)


@entries_bp.route('/client/<int:client_id>/absence/<int:entry_id>', methods=['GET', 'POST'])
def edit_absence(client_id, entry_id):
    """Edit existing absence entry."""
    db = get_db()
    client = db.get_client(client_id)
    if not client:
        return "Client not found", 404
    
    client_type = db.get_client_type(client['type_id'])
    absence = db.get_entry(entry_id)
    
    # Verify entry belongs to this client (CODE_REVIEW M6)
    if not absence or absence['class'] != 'absence' or absence['client_id'] != client_id:
        return "Absence not found", 404
    
    # Redirect to redacted view if this entry has been redacted
    if absence.get('is_redacted'):
        return redirect(url_for('entries.view_redacted_entry', 
                                client_id=client_id, entry_id=entry_id))
    
    if request.method == 'POST':
        with db.transaction():
            absence = db.get_entry(entry_id)
            save_entry(db, absence, _absence_from_form(request.form, absence))
        return redirect(url_for('clients.client_file', client_id=client_id))
    
    # GET - show form with existing data
    # Convert timestamp back to date string
    absence_date = datetime.fromtimestamp(absence['absence_date']).strftime('%Y-%m-%d') if absence.get('absence_date') else None
    
    # Get lock status and edit history
    is_locked = db.is_entry_locked(entry_id)
    edit_history = db.get_edit_history(entry_id) if is_locked else []
    
    # Get profile for fee information
    profile = db.get_profile_entry(client_id)
    
    # Build profile fees dict
    if profile:
        profile_fees = {
            'base': profile.get('session_base') or 0,
            'tax': profile.get('session_tax_rate') or 0,
            'total': profile.get('session_total') or 0
        }
    else:
        profile_fees = {
            'base': 0,
            'tax': 0,
            'total': 0
        }
    
    # Get link group fees
    link_group_fees = get_link_group_fees(db, client_id)

    return render_template('entry_forms/absence.html',
                        client=client,
                        client_type=client_type,
                        entry=absence,
                        revision=revision(absence),
                        absence_date=absence_date,
                        is_edit=True,
                        is_locked=is_locked,
                        is_billed=absence.get('statement_id') is not None,
                        edit_history=edit_history,
                        profile_fees=profile_fees,
                        link_group_fees=link_group_fees)
