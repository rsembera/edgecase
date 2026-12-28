"""The one way an entry form is saved.

Every entry type used to save itself: read the old row, decide what goes in
the history, write that, lock, write the change, add the files, each step
committed on its own and each route remembering its own list of fields. They
had drifted apart (outside review, 2026-12-28): a failed save left a history
line for an edit that never happened, some fields changed with no history at
all, and an older copy of a form silently undid a newer save.

A route now says what the form means, and save_entry does the rest inside
one transaction: refuse an out-of-date form, record every changed field with
its earlier value, lock, write, attach the files. All of it or none of it.
"""
import hashlib
import json
from datetime import datetime

import sqlcipher3 as sqlite3
from flask import render_template, request

from core.money import format_currency
from web.blueprints.entries.common import entries_bp, get_db
from web.utils import AttachmentError, generate_content_diff, save_uploaded_files


# ---------------------------------------------------------------------------
# What each entry type's history covers: (column, label, kind[, word for empty])
# A column that is saved but missing here still gets a line (see describe).
# ---------------------------------------------------------------------------

_DESCRIPTION = ('description', 'Description', 'text')
_CONTENT = ('content', 'Content', 'text')

FIELDS = {
    'session': [
        ('session_date', 'Date', 'date'),
        ('session_time', 'Time', 'plain'),
        ('modality', 'Modality', 'plain'),
        ('format', 'Format', 'plain'),
        ('service', 'Service', 'plain', 'Not Set'),
        ('duration', 'Duration', 'minutes'),
        ('base_fee', 'Base Fee', 'money'),
        ('tax_rate', 'Tax Rate', 'percent'),
        ('fee', 'Total Fee', 'money'),
        ('is_consultation', 'Consultation', 'switch'),
        ('is_pro_bono', 'Pro Bono', 'switch'),
        ('mood', 'Mood', 'plain', 'Not Assessed'),
        ('affect', 'Affect', 'plain', 'Not Assessed'),
        ('risk_assessment', 'Risk', 'plain', 'Not Assessed'),
        ('content', 'Notes', 'text'),
    ],
    'absence': [
        _DESCRIPTION,
        ('absence_date', 'Date', 'date'),
        ('absence_time', 'Time', 'plain'),
        ('format', 'Format', 'plain'),
        ('base_fee', 'Base Price', 'money'),
        ('tax_rate', 'Tax Rate', 'percent'),
        ('fee', 'Total Fee', 'money'),
        _CONTENT,
    ],
    'item': [
        _DESCRIPTION,
        ('item_date', 'Date', 'date'),
        ('item_time', 'Time', 'plain'),
        ('base_price', 'Base Price', 'money'),
        ('tax_rate', 'Tax Rate', 'percent'),
        ('fee', 'Total Fee', 'money'),
        ('guardian1_amount', 'Guardian 1 Share', 'share'),
        ('guardian2_amount', 'Guardian 2 Share', 'share'),
        _CONTENT,
    ],
    'communication': [
        _DESCRIPTION,
        ('comm_recipient', 'Recipient', 'plain'),
        ('comm_type', 'Type', 'plain'),
        ('comm_date', 'Date', 'date'),
        ('comm_time', 'Time', 'plain'),
        _CONTENT,
    ],
    'upload': [
        _DESCRIPTION,
        ('upload_date', 'Date', 'date'),
        ('upload_time', 'Time', 'plain'),
        _CONTENT,
    ],
    'profile': [
        # Kept on the client record, logged with the profile
        ('client_name', 'Client Name', 'plain'),
        ('file_number', 'Client File Number', 'plain'),
        ('email', 'Email', 'short'),
        ('phone', 'Cell Phone', 'short'),
        ('home_phone', 'Home Phone', 'short'),
        ('work_phone', 'Work Phone', 'short'),
        ('emergency_contact_name', 'Emergency Contact', 'short'),
        ('emergency_contact_phone', 'Emergency Phone', 'short'),
        ('emergency_contact_relationship', 'Emergency Relationship', 'short'),
        ('referral_source', 'Referral Source', 'short'),
        ('meeting_link', 'Meeting Link', 'short'),
        ('guardian1_name', 'Guardian 1 Name', 'short'),
        ('guardian1_email', 'Guardian 1 Email', 'short'),
        ('guardian1_phone', 'Guardian 1 Phone', 'short'),
        ('guardian2_name', 'Guardian 2 Name', 'short'),
        ('guardian2_email', 'Guardian 2 Email', 'short'),
        ('guardian2_phone', 'Guardian 2 Phone', 'short'),
        ('date_of_birth', 'Date of Birth', 'plain'),
        ('content', 'Gender', 'plain'),
        ('text_number', 'Text Number', 'plain'),
        ('preferred_contact', 'Preferred Contact', 'plain'),
        ('ok_to_leave_message', 'Leave Message', 'plain'),
        ('address', 'Address', 'text'),
        ('additional_info', 'Additional Info', 'text'),
        ('session_base', 'Session Fee Base', 'share_none'),
        ('session_tax_rate', 'Session Fee Tax', 'percent_none'),
        ('session_total', 'Session Fee Total', 'share_none'),
        ('default_session_duration', 'Default Duration', 'minutes_spaced'),
        ('guardian1_address', 'Guardian 1 Address', 'text'),
        ('guardian2_address', 'Guardian 2 Address', 'text'),
        ('is_minor', 'Minor Status', 'yes'),
        ('has_guardian2', 'Has Second Guardian', 'yes'),
        ('guardian1_pays_percent', 'Guardian 1 Pays', 'whole_percent'),
        ('guardian2_pays_percent', 'Guardian 2 Pays', 'whole_percent'),
        ('on_waitlist', 'Wait List', 'list'),
        ('waitlist_note', 'Wait List Note', 'short'),
    ],
}

# Saved, but not something a person changes: derived from other fields, or
# the row's own bookkeeping.
_DERIVED = {
    'session': {'description', 'session_number'},
    'profile': {'description', 'first_name', 'middle_name', 'last_name', 'provider_id'},
}
_BOOKKEEPING = {'client_id', 'class', 'created_at', 'modified_at'}

# Kinds where nothing and zero are the same answer
_ZERO_IS_EMPTY = {'money', 'percent', 'switch', 'yes', 'whole_percent', 'list'}
_NUMBERS = _ZERO_IS_EMPTY | {'share', 'share_none', 'percent_none',
                             'minutes', 'minutes_spaced'}


def _money(value):
    return format_currency(value, get_db().get_setting('currency', 'CAD'),
                           thousands=False)


def _same_as(value, kind):
    """A value reduced to what makes it different from another one."""
    if value is None or value == '':
        return 0 if kind in _ZERO_IS_EMPTY else None
    if kind == 'date':
        # The day is what a form holds; old rows may carry a time as well
        return datetime.fromtimestamp(value).strftime('%Y-%m-%d')
    if kind in _NUMBERS:
        try:
            return round(float(value), 4)
        except (TypeError, ValueError):
            return value
    # Browsers send CRLF; some older rows hold LF
    return str(value).replace('\r\n', '\n').strip() or None


def _shown(value, kind, empty):
    if value is None or value == '':
        return empty
    if kind == 'date':
        return datetime.fromtimestamp(value).strftime('%Y-%m-%d')
    if kind in ('money', 'share', 'share_none'):
        return _money(float(value))
    if kind in ('percent', 'percent_none'):
        return f"{float(value):.2f}%"
    if kind == 'whole_percent':
        return f"{float(value):g}%"
    if kind == 'minutes':
        return f"{value}min"
    if kind == 'minutes_spaced':
        return f"{value} min"
    return str(value)


def _line(label, kind, old, new, empty):
    if kind == 'switch':
        return f"{label}: {'Enabled' if new else 'Disabled'}"
    if kind == 'yes':
        return f"{label}: {'Yes' if new else 'No'}"
    if kind == 'list':
        return f"{label}: {'Added' if new else 'Removed'}"
    if kind in ('text', 'short'):
        old, new = (old or '').strip(), (new or '').strip()
        if not new:
            return f"{label}: Cleared"
        if not old:
            return f"{label}: Added"
        if kind == 'text':
            return f"{label}: {generate_content_diff(old, new, 500 if len(old) > 150 else 300)}"
    return f"{label}: {_shown(old, kind, empty)} → {_shown(new, kind, empty)}"


def describe(entry_class, old, new):
    """Compare a saved entry with what a form would make of it.

    Returns (lines, previous): the history text for each changed field, and
    the earlier value of each, complete.
    """
    lines, previous = [], []
    known = set()
    for column, label, kind, *empty in FIELDS[entry_class]:
        known.add(column)
        if column not in new or _same_as(old.get(column), kind) == _same_as(new[column], kind):
            continue
        blank = empty[0] if empty else ('By percentage' if kind == 'share' else
                                        '0%' if kind == 'whole_percent' else 'None')
        lines.append(_line(label, kind, old.get(column), new[column], blank))
        previous.append({'field': column, 'label': label, 'value': old.get(column)})
    # The list above is easy to forget when a form gains a field. The change
    # is still recorded, just less nicely.
    ignored = known | _DERIVED.get(entry_class, set()) | _BOOKKEEPING
    for column in sorted(set(new) - ignored):
        if (old.get(column) or None) != (new[column] or None):
            lines.append(f"{column.replace('_', ' ').capitalize()}: "
                         f"{old.get(column)} → {new[column]}")
            previous.append({'field': column, 'label': column, 'value': old.get(column)})
    return lines, previous


# ---------------------------------------------------------------------------
# Out-of-date forms
# ---------------------------------------------------------------------------

def revision(entry):
    """A fingerprint of what an entry's form shows, sent with the form and
    compared when it is saved.

    Made from the fields themselves, so every way of changing an entry
    counts, and changes that don't touch the form (a session renumbered, a
    file removed) don't. Whether it is locked or billed counts too: both
    change what the form is allowed to do.
    """
    if not entry:
        return 'new'
    kinds = {column: kind for column, _label, kind, *_ in FIELDS[entry['class']]}
    state = {column: _same_as(entry.get(column), kind) for column, kind in kinds.items()}
    state['locked'] = bool(entry.get('locked'))
    state['billed'] = entry.get('statement_id')
    state['redacted'] = bool(entry.get('is_redacted'))
    if entry['class'] == 'profile':
        state['provider_id'] = entry.get('provider_id')
    return hashlib.sha256(json.dumps(state, sort_keys=True, default=str)
                          .encode()).hexdigest()[:20]


class EditConflict(Exception):
    """The entry was changed elsewhere after this form was opened."""


class SaveRefused(Exception):
    """The form can't be saved as it is. Carries the sentence to show."""


def check_revision(entry, sent):
    """`sent` is None for a caller that has no form (there is no older copy
    to protect against). Every edit form sends one; a test makes sure."""
    if sent is not None and sent != revision(entry):
        raise EditConflict()


def save_entry(db, entry, data, draft=False, files=None, client_id=None):
    """Apply a form to an entry. Call inside db.transaction(), with `entry`
    read inside it. Returns True if anything was saved."""
    entry_id = entry['id']
    locked = bool(entry.get('locked'))
    lines, previous = describe(entry['class'], entry, data)

    if lines:   # an older copy that would change nothing is a double click
        check_revision(entry, request.form.get('revision'))

    if lines or not locked:
        if locked:
            db.add_to_edit_history(entry_id, '; '.join(lines), previous)
        db.update_entry(entry_id, data, allow_locked=True)
        if not locked and not draft:
            db.lock_entry(entry_id)
    # else: nothing changed on a locked entry. Writing would move its
    # modified date past the last recorded change.

    added = save_uploaded_files(files, request.form.getlist('file_descriptions[]'),
                                entry_id, db, client_id)
    if added and locked:
        db.add_to_edit_history(entry_id, f"Added files: {', '.join(added)}")
    return bool(lines or added or not locked)


def create_entry(db, data, draft=False, files=None):
    """Create an entry with its files, locked unless it is a draft. Call
    inside db.transaction()."""
    entry_id = db.add_entry(data)
    save_uploaded_files(files, request.form.getlist('file_descriptions[]'),
                        entry_id, db, data['client_id'])
    if not draft:
        db.lock_entry(entry_id)
    return entry_id


# ---------------------------------------------------------------------------
# Nothing was saved: say so, and hand back what was typed
# ---------------------------------------------------------------------------

def not_saved(title, message, status, open_current=False):
    """Pages are never cached, so Back would open an empty form. Anything
    long enough to miss is shown here to copy."""
    typed = [value for name, value in request.form.items()
             if len(value) > 30 and name not in ('csrf_token', 'revision')]
    return render_template('not_saved.html', title=title, message=message, typed=typed,
                           files=any(f.filename for f in request.files.getlist('files[]')),
                           current=request.path if open_current else None), status


@entries_bp.errorhandler(EditConflict)
def edit_conflict(_error):
    return not_saved(
        "This was changed somewhere else",
        "A newer version was saved after you opened this copy, maybe by you in "
        "another window or on another device. Your changes weren't saved, so the "
        "newer version is safe.", 409, open_current=True)


@entries_bp.errorhandler(SaveRefused)
def save_refused(error):
    return not_saved("That wasn't saved", str(error), 400, open_current=True)


@entries_bp.errorhandler(AttachmentError)
def attachment_failed(error):
    return not_saved("That wasn't saved", f"{error} Nothing else was changed.", 500,
                     open_current=True)


@entries_bp.errorhandler(sqlite3.Error)
def database_failed(error):
    if request.method == 'GET':
        raise error
    print(f"[Entries] {request.method} {request.path} failed: {error}")
    return not_saved("That wasn't saved",
                     f"The database refused the change ({error}). Nothing was "
                     f"changed.", 500, open_current=True)
