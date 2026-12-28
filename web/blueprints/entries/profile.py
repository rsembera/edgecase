"""Profile entry route.

Extracted from the entries.py split (Step B-I).
"""
from datetime import datetime
import time

from flask import render_template, request, redirect, url_for
from web.blueprints.entries.common import entries_bp, get_db, safe_float, safe_money, safe_int
from web.blueprints.entries.saving import SaveRefused, check_revision, describe, revision


def _with_client_fields(db, client, profile):
    """The profile entry together with what its form shows from the client
    record, so both are compared and logged as one."""
    provider = db.get_client_provider(client['id'])
    return {
        **(profile or {'class': 'profile'}),
        'client_name': ' '.join(p for p in (
            client['first_name'], client.get('middle_name'), client['last_name']) if p),
        'file_number': client['file_number'],
        'provider_id': provider['id'] if provider else None,
        'on_waitlist': 1 if client.get('waitlisted_at') else 0,
        'waitlist_note': client.get('waitlist_note'),
    }


_TEXT_FIELDS = (
    'date_of_birth', 'address', 'email', 'phone', 'home_phone', 'work_phone',
    'text_number', 'preferred_contact', 'emergency_contact_name',
    'emergency_contact_phone', 'emergency_contact_relationship',
    'referral_source', 'additional_info', 'meeting_link',
    'guardian1_name', 'guardian1_email', 'guardian1_phone', 'guardian1_address',
    'guardian2_name', 'guardian2_email', 'guardian2_phone', 'guardian2_address')


def _guardian_shares(form):
    """Who pays what, in percent. One guardian pays everything, whatever the
    hidden percentage field holds; two must add up to 100."""
    first = safe_float(form.get('guardian1_amount'), 0)
    second = safe_float(form.get('guardian2_amount'), 0)
    if not form.get('is_minor'):
        return first, second
    if not (form.get('has_guardian2') and form.get('guardian2_name')):
        return 100, 0
    if round(first + second, 2) != 100:
        raise SaveRefused(
            f"The guardians' percentages add up to {first + second:g}%. "
            f"They must add up to 100%.")
    return first, second


def _save_profile(db, client_id, form):
    """Save the profile form: the profile entry, the client's name and file
    number, the insurer and the wait list, together or not at all."""
    client = db.get_client(client_id)
    profile = db.get_profile_entry(client_id)
    before = _with_client_fields(db, client, profile)

    data = {field: form.get(field, '') for field in _TEXT_FIELDS}
    share1, share2 = _guardian_shares(form)
    data.update({
        'description': f"{form.get('first_name')} {form.get('last_name')} - Profile",
        'content': form.get('gender', ''),
        'ok_to_leave_message': form.get('ok_to_leave_message', 'yes'),
        'session_base': safe_money(form.get('session_base')),
        'session_tax_rate': safe_float(form.get('session_tax_rate')),
        'session_total': safe_money(form.get('session_total')),
        'default_session_duration': safe_int(form.get('default_session_duration')),
        'is_minor': 1 if form.get('is_minor') else 0,
        'guardian1_pays_percent': share1,
        'has_guardian2': 1 if form.get('has_guardian2') else 0,
        'guardian2_pays_percent': share2,
    })

    names = {'first_name': form.get('first_name'),
             'middle_name': form.get('middle_name', '') or None,
             'last_name': form.get('last_name')}
    file_number = (form.get('file_number') or '').strip()
    if not file_number:
        raise SaveRefused("A file number is required.")
    if file_number != client['file_number'] and db.file_number_exists(
            file_number, for_client=client_id):
        raise SaveRefused(
            f"File number '{file_number}' belongs, or once belonged, to another "
            f"client. Please choose a different one.")

    # Wait list. The fields are only rendered for Inactive clients, and
    # waitlist_present marks a form that actually carried them: an unticked
    # checkbox and a form without the section look the same otherwise, and
    # the second must not take anyone off the list.
    waitlist_posted = (bool(db.get_client_type(client['type_id']).get('is_system_locked'))
                       and 'waitlist_present' in form)
    on_list, wait_note = before['on_waitlist'], before['waitlist_note']
    if waitlist_posted:
        on_list = 1 if form.get('on_waitlist') else 0
        wait_note = (form.get('waitlist_note') or '').strip() if on_list else ''

    after = {**data, 'file_number': file_number,
             'client_name': ' '.join(p for p in names.values() if p),
             'on_waitlist': on_list}
    if on_list:     # coming off the list clears the note; one line says both
        after['waitlist_note'] = wait_note
    provider_id = form.get('provider_id') or None
    provider_changed = ('provider_id' in form
                        and str(provider_id or '') != str(before['provider_id'] or ''))

    lines, previous = describe('profile', before, after)
    if lines or provider_changed or not profile:
        check_revision(before if profile else None, form.get('revision'))

    if not profile:
        # Not locked when created: a profile is meant to be filled in over
        # time. It locks at the first change, and history starts there.
        db.add_entry({'client_id': client_id, 'class': 'profile', **data})
    else:
        if not profile.get('locked'):
            db.lock_entry(profile['id'])
        if lines:
            db.add_to_edit_history(profile['id'], '; '.join(lines), previous)
            db.update_entry(profile['id'], data, allow_locked=True)

    changed = {field: value for field, value in names.items()
               if (value or None) != (client.get(field) or None)}
    if file_number != client['file_number']:
        changed['file_number'] = file_number
    if changed:
        db.update_client(client_id, changed)
    # An absent field means "no change"; an empty one means "no insurer"
    if 'provider_id' in form:
        db.set_client_provider(client_id, provider_id)
    if waitlist_posted:
        db.set_client_waitlist(client_id, bool(on_list), wait_note)


@entries_bp.route('/client/<int:client_id>/profile', methods=['GET', 'POST'])
def edit_profile(client_id):
    """Create or edit client profile entry."""
    db = get_db()
    client = db.get_client(client_id)
    if not client:
        return "Client not found", 404
    
    client['type'] = db.get_client_type(client['type_id'])
    
    # Get existing profile if it exists
    profile = db.get_profile_entry(client_id)
    
    if request.method == 'POST':
        with db.transaction():
            _save_profile(db, client_id, request.form)
        return redirect(url_for('clients.client_file', client_id=client_id))
    
    # GET request - show form
    all_types = db.get_all_client_types()
    insurance_providers = db.get_insurance_providers()
    current_provider = db.get_client_provider(client_id)
    
    # Get edit history if profile exists and is locked
    is_locked = db.is_entry_locked(profile['id']) if profile else False
    edit_history = db.get_edit_history(profile['id']) if is_locked else []
    
    # Calculate retention info for Inactive clients
    retention_info = None
    if client['type']['name'] == 'Inactive' and client.get('retention_days'):
        # Get last contact (most recent entry, or fall back to modified_at)
        conn = db.connect()
        cursor = conn.cursor()
        cursor.execute("SELECT MAX(created_at) FROM entries WHERE client_id = ?", (client_id,))
        result = cursor.fetchone()
        last_contact = result[0] if result and result[0] else client['modified_at']
        
        retention_days = client['retention_days']
        retain_until = last_contact + (retention_days * 24 * 60 * 60)
        
        retention_info = {
            'retention_days': retention_days,
            'last_contact': datetime.fromtimestamp(last_contact).strftime('%B %d, %Y'),
            'retain_until': datetime.fromtimestamp(retain_until).strftime('%B %d, %Y'),
            'is_due': int(time.time()) >= retain_until
        }
    
    return render_template('entry_forms/profile.html',
                         client=client,
                         profile=profile,
                         revision=revision(_with_client_fields(db, client, profile)
                                           if profile else None),
                         all_types=all_types,
                         is_locked=is_locked,
                         edit_history=edit_history,
                         insurance_providers=insurance_providers,
                         current_provider=current_provider,
                         retention_info=retention_info,
                         waitlisted_since=(
                             datetime.fromtimestamp(client['waitlisted_at']).strftime('%B %d, %Y')
                             if client.get('waitlisted_at') else None))
