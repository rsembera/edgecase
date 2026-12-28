"""Communication entry routes.

Extracted from the entries.py split (Step B-I).
"""
from datetime import datetime

from flask import render_template, request, redirect, url_for
from web.utils import parse_date_from_form, get_today_date_parts
from web.blueprints.entries.common import entries_bp, get_db
from web.blueprints.entries.saving import create_entry, revision, save_entry


def _communication_from_form(form, _old=None):
    return {
        'description': form['description'],
        'comm_recipient': form['recipient'],
        'comm_type': form['comm_type'],
        'comm_date': parse_date_from_form(form),
        'comm_time': form.get('comm_time', ''),
        'content': form['content'],
    }


@entries_bp.route('/client/<int:client_id>/communication', methods=['GET', 'POST'])
def create_communication(client_id):
    """Create new communication entry."""
    db = get_db()
    client = db.get_client(client_id)
    if not client:
        return "Client not found", 404
    
    client_type = db.get_client_type(client['type_id'])
    
    if request.method == 'POST':
        data = _communication_from_form(request.form)
        with db.transaction():
            create_entry(db, {'client_id': client_id, 'class': 'communication', **data}, files=request.files.getlist('files[]'))
        return redirect(url_for('clients.client_file', client_id=client_id))
    
    # GET - show form
    date_parts = get_today_date_parts()

    return render_template('entry_forms/communication.html',
                        client=client,
                        client_type=client_type,
                        **date_parts,
                        is_edit=False)


@entries_bp.route('/client/<int:client_id>/communication/<int:entry_id>', methods=['GET', 'POST'])
def edit_communication(client_id, entry_id):
    """Edit existing communication entry."""
    db = get_db()
    client = db.get_client(client_id)
    if not client:
        return "Client not found", 404
    
    client_type = db.get_client_type(client['type_id'])
    communication = db.get_entry(entry_id)
    
    # Verify entry belongs to this client (CODE_REVIEW M6)
    if not communication or communication['class'] != 'communication' or communication['client_id'] != client_id:
        return "Communication not found", 404
    
    # Redirect to redacted view if this entry has been redacted
    if communication.get('is_redacted'):
        return redirect(url_for('entries.view_redacted_entry', 
                                client_id=client_id, entry_id=entry_id))
    
    if request.method == 'POST':
        with db.transaction():
            communication = db.get_entry(entry_id)
            save_entry(db, communication, _communication_from_form(request.form, communication),
                       files=request.files.getlist('files[]'), client_id=client_id)
        return redirect(url_for('clients.client_file', client_id=client_id))
    
    # GET - show form with existing data
    
    # Get all communications for this client (ordered by date, then by ID)
    all_communications = db.get_client_entries(client_id, 'communication')
    # Filter out communications without dates
    dated_communications = [c for c in all_communications if c.get('comm_date')]
    # Sort by date (newest first) to match Client File display
    dated_communications.sort(key=lambda c: (c['comm_date'], c['created_at']), reverse=True)
    
    # Find current communication index
    current_index = None
    for i, c in enumerate(dated_communications):
        if c['id'] == entry_id:
            current_index = i
            break
    
    # Determine prev/next communication IDs
    # Since sorted newest-first (reverse=True):
    # - "Previous" (older) is at higher index (further down the list)
    # - "Next" (newer) is at lower index (further up the list)
    prev_comm_id = dated_communications[current_index + 1]['id'] if current_index is not None and current_index < len(dated_communications) - 1 else None
    next_comm_id = dated_communications[current_index - 1]['id'] if current_index and current_index > 0 else None
    
    # Parse communication date into year, month, day for dropdowns
    comm_year = None
    comm_month = None
    comm_day = None
    if communication.get('comm_date'):
        comm_dt = datetime.fromtimestamp(communication['comm_date'])
        comm_year = comm_dt.year
        comm_month = comm_dt.month
        comm_day = comm_dt.day
    
    # Get lock status and edit history
    is_locked = db.is_entry_locked(entry_id)
    edit_history = db.get_edit_history(entry_id) if is_locked else []
    
    # Get attachments for this entry
    attachments = db.get_attachments(entry_id)
    
    return render_template('entry_forms/communication.html',
                        client=client,
                        client_type=client_type,
                        entry=communication,
                        revision=revision(communication),
                        attachments=attachments, 
                        comm_year=comm_year,
                        comm_month=comm_month,
                        comm_day=comm_day,
                        comm_time=communication.get('comm_time', ''),
                        description=communication.get('description', ''),
                        comm_recipient=communication.get('comm_recipient', ''),
                        comm_type=communication.get('comm_type', ''),
                        content=communication.get('content', ''),
                        is_edit=True,
                        is_locked=is_locked,
                        edit_history=edit_history,
                        prev_comm_id=prev_comm_id,
                        next_comm_id=next_comm_id)
