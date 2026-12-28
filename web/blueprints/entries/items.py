"""Item entry routes.

Extracted from the entries.py split (Step B-I).
"""
from datetime import datetime

from flask import render_template, request, redirect, url_for
from core.billing import item_shares_problem
from web.utils import get_today_date_parts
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


def _item_from_form(form, old=None):
    data = {
        'description': form['description'],
        'item_time': form.get('item_time') or None,
        'content': form.get('content') or None,
    }
    if old and old.get('statement_id') is not None:
        # On a statement: what was billed stays as it was billed
        return {**data, **{field: old.get(field) for field in (
            'item_date', 'base_price', 'tax_rate', 'fee',
            'guardian1_amount', 'guardian2_amount')}}
    data.update({
        'item_date': _day(form.get('item_date'), 'item'),
        'base_price': safe_money(form.get('base_price'), 0),
        'tax_rate': safe_float(form.get('tax_rate'), 0),
        'fee': safe_money(form.get('fee'), 0),
    })
    if 'guardian1_amount' in form or 'guardian2_amount' in form:
        shares = [safe_money((form.get(f'guardian{n}_amount') or '').strip()) for n in (1, 2)]
        problem = item_shares_problem(data['fee'], *shares)
        if problem:
            raise SaveRefused(problem)
        data['guardian1_amount'], data['guardian2_amount'] = shares
    elif old and item_shares_problem(data['fee'], old.get('guardian1_amount'),
                                     old.get('guardian2_amount')):
        # The form has no split (there is one payer now), and the old one no
        # longer fits the price
        data['guardian1_amount'] = data['guardian2_amount'] = None
    return data


@entries_bp.route('/client/<int:client_id>/item', methods=['GET', 'POST'])
def create_item(client_id):
    """Create a new item entry for a client."""
    db = get_db()
    client = db.get_client(client_id)
    if not client:
        return "Client not found", 404
    
    client_type = db.get_client_type(client['type_id'])
    profile = db.get_profile_entry(client_id)
    
    if request.method == 'POST':
        data = _item_from_form(request.form)
        with db.transaction():
            create_entry(db, {'client_id': client_id, 'class': 'item', **data}, files=request.files.getlist('files[]'))
        return redirect(url_for('clients.client_file', client_id=client_id))
    
    # GET - show form
    date_parts = get_today_date_parts()

    return render_template('entry_forms/item.html',
                        client=client,
                        client_type=client_type,
                        profile=profile,
                        **date_parts,
                        is_edit=False)


@entries_bp.route('/client/<int:client_id>/item/<int:entry_id>', methods=['GET', 'POST'])
def edit_item(client_id, entry_id):
    """Edit existing item entry."""
    db = get_db()
    client = db.get_client(client_id)
    if not client:
        return "Client not found", 404
    
    client_type = db.get_client_type(client['type_id'])
    profile = db.get_profile_entry(client_id)
    item = db.get_entry(entry_id)
    
    # Verify entry belongs to this client (CODE_REVIEW M6)
    if not item or item['class'] != 'item' or item['client_id'] != client_id:
        return "Item not found", 404
    
    # Redirect to redacted view if this entry has been redacted
    if item.get('is_redacted'):
        return redirect(url_for('entries.view_redacted_entry', 
                                client_id=client_id, entry_id=entry_id))
    
    if request.method == 'POST':
        with db.transaction():
            item = db.get_entry(entry_id)
            save_entry(db, item, _item_from_form(request.form, item),
                       files=request.files.getlist('files[]'), client_id=client_id)
        return redirect(url_for('clients.client_file', client_id=client_id))
    
    # GET - show form with existing data
    # Convert timestamp back to date string
    item_date = datetime.fromtimestamp(item['item_date']).strftime('%Y-%m-%d') if item.get('item_date') else None
    
    # Get lock status and edit history
    is_locked = db.is_entry_locked(entry_id)
    edit_history = db.get_edit_history(entry_id) if is_locked else []
    
    # Get attachments
    attachments = db.get_attachments(entry_id)
    
    return render_template('entry_forms/item.html',
                         client=client,
                         client_type=client_type,
                         profile=profile,
                         entry=item,
                         revision=revision(item),
                         item_date=item_date,
                         is_edit=True,
                         is_locked=is_locked,
                         is_billed=item.get('statement_id') is not None,
                         edit_history=edit_history,
                         attachments=attachments)
