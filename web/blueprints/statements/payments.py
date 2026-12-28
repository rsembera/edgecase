"""Payment + write-off routes (and the ledger category/payee helpers they use).

Extracted from the statements.py blueprint split.
"""
from flask import request, jsonify
from datetime import datetime
import calendar
import time
from core.money import dec, format_currency, quantize_cents, money_float, to_cents
from core.billing import apply_payment, propose_allocation
from web.blueprints.statements.common import statements_bp, get_db


def _get_or_create_category(cursor, name, now):
    """Get the id of an expense category by name, creating it if missing.

    Shared by the refund and write-off paths (CODE_REVIEW.md M13).
    """
    cursor.execute("SELECT id FROM expense_categories WHERE name = ?", (name,))
    cat_row = cursor.fetchone()
    if cat_row:
        return cat_row[0]
    cursor.execute("""
        INSERT INTO expense_categories (name, created_at)
        VALUES (?, ?)
    """, (name, now))
    return cursor.lastrowid


def _get_or_create_payee(cursor, name, now):
    """Get the id of a payee by name, creating it if missing.

    Shared by the refund and write-off paths (CODE_REVIEW.md M13).
    """
    cursor.execute("SELECT id FROM payees WHERE name = ?", (name,))
    payee_row = cursor.fetchone()
    if payee_row:
        return payee_row[0]
    cursor.execute("""
        INSERT INTO payees (name, created_at)
        VALUES (?, ?)
    """, (name, now))
    return cursor.lastrowid


def _payer_scope(cursor, portion_id):
    """Resolve the payer (client + guardian) a statement portion belongs to.

    Payment is recorded against a PAYER, not a statement — but the UI's
    entry point is a row in the outstanding list, which knows a portion.
    This turns the one into the other.
    """
    cursor.execute("""
        SELECT sp.client_id, sp.guardian_number,
               c.file_number, c.first_name, c.middle_name, c.last_name
        FROM statement_portions sp
        JOIN clients c ON sp.client_id = c.id
        WHERE sp.id = ?
    """, (portion_id,))
    row = cursor.fetchone()
    if not row:
        return None

    columns = [col[0] for col in cursor.description]
    scope = dict(zip(columns, row))

    name_parts = [scope['first_name']]
    if scope['middle_name']:
        name_parts.append(scope['middle_name'])
    name_parts.append(scope['last_name'])
    scope['client_name'] = ' '.join(name_parts)

    guardian = scope['guardian_number']
    scope['payer_label'] = f"Guardian {guardian}" if guardian else None
    return scope


def _midnight(ts):
    """Local midnight of the day `ts` falls in.

    Every writer of entries.ledger_date normalizes through here or through
    web.utils.parse_date_from_form, so the column means one thing.
    """
    d = datetime.fromtimestamp(ts)
    return int(datetime(d.year, d.month, d.day).timestamp())


def _parse_payment_date(date_str):
    """'YYYY-MM-DD' -> midnight timestamp. None/empty -> today's midnight.

    Midnight rather than the time of entry: the ledger date is the day the
    money arrived, and the financial report's range filter runs to
    23:59:59, so any time within the day falls in the same period.
    """
    if not date_str:
        return _midnight(int(time.time()))
    parts = str(date_str).split('-')
    year, month, day = int(parts[0]), int(parts[1]), int(parts[2])
    day = min(day, calendar.monthrange(year, month)[1])
    return int(datetime(year, month, day).timestamp())


@statements_bp.route('/payment-proposal', methods=['GET'])
def payment_proposal():
    """Open portions for a payer, with a proposed oldest-first split.

    Called on opening the payment modal and again whenever the amount
    changes, so the oldest-first arithmetic has exactly one home
    (core/billing.propose_allocation) instead of a second copy in
    JavaScript that could drift from it.

    `amount` omitted proposes against everything outstanding.
    """
    db = get_db()

    portion_id = request.args.get('portion_id', type=int)
    if not portion_id:
        return jsonify({'success': False, 'error': 'portion_id required'}), 400

    conn = db.connect()
    cursor = conn.cursor()

    scope = _payer_scope(cursor, portion_id)
    if not scope:
        return jsonify({'success': False, 'error': 'Portion not found'}), 404

    portions = db.get_client_outstanding_portions(
        scope['client_id'], scope['guardian_number'])

    total_owing = quantize_cents(
        sum((p['amount_owing'] for p in portions), dec(0)))

    requested = request.args.get('amount', type=float)
    amount = total_owing if requested is None else quantize_cents(requested)

    proposed, remainder = propose_allocation(portions, amount)
    proposed_by_id = {pid: value for pid, value in proposed}

    rows = []
    for portion in portions:
        rows.append({
            'portion_id': portion['id'],
            'description': portion['statement_description'],
            'date': datetime.fromtimestamp(
                portion['statement_date']).strftime('%Y-%m-%d'),
            'amount_due': money_float(portion['amount_due']),
            'amount_paid': money_float(portion['amount_paid']),
            'amount_owing': money_float(portion['amount_owing']),
            'proposed': money_float(
                proposed_by_id.get(portion['id'], dec(0))),
        })

    return jsonify({
        'success': True,
        'client_id': scope['client_id'],
        'client_name': scope['client_name'],
        'file_number': scope['file_number'],
        'guardian_number': scope['guardian_number'],
        'payer_label': scope['payer_label'],
        'total_owing': money_float(total_owing),
        'amount': money_float(amount),
        'credit': money_float(
            db.get_client_credit(scope['client_id'], scope['guardian_number'])),
        'portions': rows,
        'unallocated': money_float(remainder),
    })


@statements_bp.route('/record-payment', methods=['POST'])
def record_payment():
    """Record ONE payment against one payer, settling one or more statements.

    The deposit is one financial event: one income entry for the amount
    that actually arrived, on the date it arrived. Which statements it
    settles is a receivables fact, carried by payment_allocations — so a
    $300 transfer covering July and August produces one ledger line that
    maps onto one bank line, not two invented halves.

    Everything here is one transaction: the entry, every allocation row,
    and every portion's amount_paid/status move together or not at all.
    """
    db = get_db()

    data = request.get_json() or {}
    portion_id = data.get('portion_id')          # any portion of the payer
    payment_amount = data.get('payment_amount')
    allocations = data.get('allocations')
    notes = (data.get('notes') or '').strip()

    if not portion_id or payment_amount is None:
        return jsonify({'success': False, 'error': 'Missing required fields'}), 400

    try:
        payment_amount = quantize_cents(payment_amount)
    except Exception:
        return jsonify({'success': False, 'error': 'Invalid payment amount'}), 400

    if to_cents(payment_amount) <= 0:
        return jsonify({'success': False,
                        'error': 'Payment amount must be positive'}), 400

    try:
        ledger_date = _parse_payment_date(data.get('payment_date'))
    except (ValueError, IndexError, TypeError):
        return jsonify({'success': False, 'error': 'Invalid payment date'}), 400

    conn = db.connect()
    cursor = conn.cursor()

    scope = _payer_scope(cursor, portion_id)
    if not scope:
        return jsonify({'success': False, 'error': 'Portion not found'}), 404

    open_portions = db.get_client_outstanding_portions(
        scope['client_id'], scope['guardian_number'])
    by_id = {p['id']: p for p in open_portions}

    # Absent an explicit split, propose one — a single-statement payment is
    # the degenerate case of the same operation, not a separate path.
    if allocations is None:
        proposed, _ = propose_allocation(open_portions, payment_amount)
        allocations = [{'portion_id': pid, 'amount': money_float(value)}
                       for pid, value in proposed if to_cents(value) > 0]

    # ---- validate before writing anything -------------------------------
    cleaned = []
    allocated_total = dec(0)
    seen = set()

    for allocation in allocations:
        target_id = allocation.get('portion_id')
        try:
            amount = quantize_cents(allocation.get('amount'))
        except Exception:
            return jsonify({'success': False,
                            'error': 'Invalid allocation amount'}), 400

        if to_cents(amount) == 0:
            continue
        if to_cents(amount) < 0:
            return jsonify({'success': False,
                            'error': 'Allocation amounts cannot be negative'}), 400
        if target_id in seen:
            return jsonify({'success': False,
                            'error': 'Duplicate allocation for one statement'}), 400
        seen.add(target_id)

        portion = by_id.get(target_id)
        if not portion:
            # Wrong client, wrong guardian, or not open: guardian scoping is
            # load-bearing here — one payer's money must never settle
            # another's portion.
            return jsonify({
                'success': False,
                'error': 'Statement is not open for this payer'}), 400

        if to_cents(amount) > to_cents(portion['amount_owing']):
            # amount_paid must never exceed amount_due; every outstanding
            # calculation downstream depends on it.
            return jsonify({
                'success': False,
                'error': 'Allocation exceeds the amount outstanding on a '
                         'statement'}), 400

        cleaned.append((portion, amount))
        allocated_total += amount

    if to_cents(allocated_total) > to_cents(payment_amount):
        return jsonify({'success': False,
                        'error': 'Allocations exceed the payment amount'}), 400

    remainder = quantize_cents(payment_amount - allocated_total)

    # ---- write ----------------------------------------------------------
    now = int(time.time())

    description = "Client Payment"
    if scope['guardian_number']:
        description += f" (Guardian {scope['guardian_number']})"

    # Tax is pro-rated PER allocation: the statements settled by one
    # payment can carry different tax rates. The entry's tax_amount is the
    # sum of those, not one call against the payment total.
    taxes = {portion['id']: db.allocation_tax(cursor, portion['id'], amount,
                                              portion['statement_tax_total'],
                                              portion['statement_total'])
             for portion, amount in cleaned}
    tax_total = sum(taxes.values(), dec(0))

    # entries.statement_id stays populated for the first (or only)
    # statement settled, so everything that reads it keeps working;
    # payment_allocations is authoritative when present.
    primary_statement_id = cleaned[0][0]['statement_entry_id'] if cleaned else None

    try:
        cursor.execute("""
            INSERT INTO entries (
                client_id, class, ledger_type, created_at, modified_at,
                description, content, ledger_date, source, total_amount,
                tax_amount, statement_id
            ) VALUES (?, 'income', 'income', ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            None, now, now, description, notes if notes else None,
            ledger_date, scope['file_number'], money_float(payment_amount),
            money_float(tax_total), primary_statement_id
        ))
        entry_id = cursor.lastrowid

        results = []
        for portion, amount in cleaned:
            new_amount_paid, amount_owing, new_status = apply_payment(
                portion['amount_due'], portion['amount_paid'], amount)

            cursor.execute("""
                UPDATE statement_portions
                SET amount_paid = ?, status = ?
                WHERE id = ?
            """, (money_float(new_amount_paid), new_status, portion['id']))

            db.insert_allocation(
                cursor, entry_id, portion['id'], scope['client_id'],
                scope['guardian_number'], amount, taxes[portion['id']], now)

            results.append({
                'portion_id': portion['id'],
                'amount': money_float(amount),
                'status': new_status,
                'amount_owing': money_float(amount_owing),
            })

        # Anything left over is held as credit rather than forced onto the
        # last statement. The NULL-portion row keeps the invariant
        # SUM(allocations) == entry.total_amount true.
        if to_cents(remainder) > 0:
            db.insert_allocation(
                cursor, entry_id, None, scope['client_id'],
                scope['guardian_number'], remainder, None, now)

        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False,
                        'error': f'Database error: {str(e)}'}), 500

    return jsonify({
        'success': True,
        'entry_id': entry_id,
        'allocations': results,
        'credit': money_float(remainder),
    })


@statements_bp.route('/reverse-payment', methods=['POST'])
def reverse_payment():
    """Reverse a recorded payment, reopening the affected statement portions.

    Unwinds everything record_payment did: deletes allocation rows,
    recalculates each affected portion's amount_paid and status, deletes
    attachments, and deletes the income entry itself. One transaction.

    Refuses if credit from this payment has already been consumed by a
    later statement (is_credit=1 rows for this entry_id), because
    unwinding the credit would leave that statement's portion with an
    amount_paid that exceeds what was actually received.
    """
    import shutil
    from core.config import ATTACHMENTS_DIR

    db = get_db()
    data = request.get_json() or {}
    entry_id = data.get('entry_id')

    if not entry_id:
        return jsonify({'success': False, 'error': 'entry_id required'}), 400

    conn = db.connect()
    cursor = conn.cursor()

    # ---- validate the entry ------------------------------------------------
    cursor.execute("""
        SELECT id, class, ledger_type, total_amount, description
        FROM entries WHERE id = ?
    """, (entry_id,))
    entry = cursor.fetchone()

    if not entry:
        return jsonify({'success': False, 'error': 'Entry not found'}), 404

    columns = [col[0] for col in cursor.description]
    entry = dict(zip(columns, entry))

    if entry['class'] != 'income' or entry['ledger_type'] != 'income':
        return jsonify({'success': False,
                        'error': 'Only income entries can be reversed'}), 400

    # ---- get allocations ---------------------------------------------------
    cursor.execute("""
        SELECT id, portion_id, amount, is_credit
        FROM payment_allocations WHERE entry_id = ?
    """, (entry_id,))
    alloc_rows = cursor.fetchall()
    alloc_cols = [col[0] for col in cursor.description]
    allocations = [dict(zip(alloc_cols, row)) for row in alloc_rows]

    if not allocations:
        # No allocations — this is a manual income entry or an unresolved
        # legacy entry. Let the existing delete path handle it.
        return jsonify({'success': False,
                        'error': 'This entry has no payment allocations. '
                                 'Use Delete Entry instead.'}), 400

    # ---- check for consumed credit -----------------------------------------
    consumed = [a for a in allocations if a['is_credit']]
    if consumed:
        # Name the statement(s) that consumed the credit so the error
        # tells Richard which one to deal with first.
        consuming_ids = {a['portion_id'] for a in consumed if a['portion_id']}
        stmt_descriptions = []
        for cid in consuming_ids:
            cursor.execute("""
                SELECT e.description FROM entries e
                JOIN statement_portions sp ON sp.statement_entry_id = e.id
                WHERE sp.id = ?
            """, (cid,))
            row = cursor.fetchone()
            if row:
                stmt_descriptions.append(row[0])
        stmt_label = ', '.join(stmt_descriptions) if stmt_descriptions else 'a later statement'
        return jsonify({
            'success': False,
            'error': f'Cannot reverse: credit from this payment has already '
                     f'been applied to {stmt_label}.'
        }), 409

    # ---- unwind portions ---------------------------------------------------
    portion_allocs = [a for a in allocations if a['portion_id'] is not None]

    try:
        reversed_portions = []
        for alloc in portion_allocs:
            cursor.execute("""
                SELECT id, amount_due, amount_paid, date_sent
                FROM statement_portions WHERE id = ?
            """, (alloc['portion_id'],))
            portion_row = cursor.fetchone()
            if not portion_row:
                continue

            p_cols = [col[0] for col in cursor.description]
            portion = dict(zip(p_cols, portion_row))

            new_paid = quantize_cents(
                dec(portion['amount_paid']) - dec(alloc['amount']))
            # Floor at zero: a rounding edge or a legacy backfill mismatch
            # should not produce a negative amount_paid.
            if to_cents(new_paid) < 0:
                new_paid = dec(0)

            # record_payment only writes against 'sent' or 'partial'
            # portions, so anything this route touches was sent.
            if to_cents(new_paid) == 0:
                new_status = 'sent'
            else:
                new_status = 'partial'

            cursor.execute("""
                UPDATE statement_portions
                SET amount_paid = ?, status = ?
                WHERE id = ?
            """, (money_float(new_paid), new_status, portion['id']))

            reversed_portions.append({
                'portion_id': portion['id'],
                'new_status': new_status,
            })

        # ---- delete allocations --------------------------------------------
        cursor.execute(
            "DELETE FROM payment_allocations WHERE entry_id = ?",
            (entry_id,))

        # ---- delete attachments --------------------------------------------
        cursor.execute(
            "DELETE FROM attachments WHERE entry_id = ?", (entry_id,))

        # ---- delete the income entry ---------------------------------------
        cursor.execute("DELETE FROM entries WHERE id = ?", (entry_id,))

        conn.commit()

        # Files only after the commit, so a failed reversal cannot leave the
        # payment in place with its attachments gone.
        upload_dir = ATTACHMENTS_DIR / 'ledger' / str(entry_id)
        if upload_dir.exists():
            shutil.rmtree(upload_dir, ignore_errors=True)
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False,
                        'error': f'Database error: {str(e)}'}), 500

    return jsonify({
        'success': True,
        'reversed_portions': reversed_portions,
    })


@statements_bp.route('/write-off', methods=['POST'])
def write_off_statement():
    """Write off a statement portion."""
    db = get_db()
    
    data = request.get_json(silent=True) or {}
    portion_id = data.get('portion_id')
    reason = data.get('reason')  # 'uncollectible', 'waived', 'billing_error', 'other'
    note = data.get('note', '')
    
    if not portion_id or not reason:
        return jsonify({'success': False, 'error': 'Missing required fields'}), 400
    
    conn = db.connect()
    cursor = conn.cursor()
    
    now = int(time.time())
    
    # Get portion and client info
    cursor.execute("""
        SELECT sp.*, c.file_number, c.first_name, c.middle_name, c.last_name, c.id as client_id,
               e.description as statement_description
        FROM statement_portions sp
        JOIN clients c ON sp.client_id = c.id
        JOIN entries e ON sp.statement_entry_id = e.id
        WHERE sp.id = ?
    """, (portion_id,))
    
    row = cursor.fetchone()
    if not row:
        return jsonify({'success': False, 'error': 'Statement portion not found'}), 404
    
    columns = [col[0] for col in cursor.description]
    portion = dict(zip(columns, row))

    # Only something still open can be written off. Without this a second
    # click (or a stale page) wrote the same portion off again — and for
    # "uncollectible" booked a second Bad Debt expense for money that was
    # only owed once.
    if portion['status'] not in ('ready', 'sent', 'partial'):
        return jsonify({
            'success': False,
            'error': 'This statement has already been '
                     + ('written off.' if portion['status'] == 'written_off'
                        else 'settled.')}), 409
    
    # Build client name
    name_parts = [portion['first_name']]
    if portion['middle_name']:
        name_parts.append(portion['middle_name'])
    name_parts.append(portion['last_name'])
    client_name = ' '.join(name_parts)

    amount_owing = quantize_cents(
        dec(portion['amount_due']) - dec(portion['amount_paid']))

    # A billing error cancels the statement and its sessions are billed again,
    # so whatever has been paid on it goes back to the client's credit. It
    # used to stay on the cancelled statement, and the client was charged the
    # full amount a second time.
    returned = dec(0)
    if reason == 'billing_error' and to_cents(portion['amount_paid']) > 0:
        returned = db.return_to_credit(cursor, portion_id)
        if to_cents(returned) != to_cents(portion['amount_paid']):
            conn.rollback()
            return jsonify({
                'success': False,
                'error': "Part of what was paid on this statement can't be traced "
                         "to a payment, so it can't be moved to the client's "
                         "credit. Nothing was changed."}), 409
        cursor.execute("UPDATE statement_portions SET amount_paid = 0 WHERE id = ?",
                       (portion_id,))
        amount_owing = quantize_cents(dec(portion['amount_due']))
    
    # Update statement_portions with write-off info
    cursor.execute("""
        UPDATE statement_portions
        SET status = 'written_off',
            write_off_reason = ?,
            write_off_date = ?,
            write_off_note = ?
        WHERE id = ?
    """, (reason, now, note if note else None, portion_id))
    
    # If billing error, unlink the billed entries so they can be edited and
    # re-billed. Two limits on that:
    #  - Only the session/absence/item lines. Payments recorded against the
    #    statement carry its id too, and are not "billed entries".
    #  - On a guardian split, only once EVERY portion of the statement has
    #    been written off as a billing error. Unlinking while the other
    #    guardian's portion still stands would put the same sessions on a
    #    second statement while the first is still being collected.
    if reason == 'billing_error':
        cursor.execute("""
            SELECT COUNT(*) FROM statement_portions
            WHERE statement_entry_id = ?
            AND NOT (status = 'written_off' AND write_off_reason = 'billing_error')
        """, (portion['statement_entry_id'],))
        if cursor.fetchone()[0] == 0:
            cursor.execute("""
                UPDATE entries
                SET statement_id = NULL
                WHERE statement_id = ?
                AND class IN ('session', 'absence', 'item')
            """, (portion['statement_entry_id'],))
    
    # Build description for Communication entry
    reason_labels = {
        'uncollectible': 'Uncollectible',
        'waived': 'Waived',
        'billing_error': 'Billing Error',
        'other': 'Other'
    }
    reason_label = reason_labels.get(reason, reason)
    
    comm_description = f"Statement Written Off - {reason_label}"
    
    # Build content for Communication entry
    content_parts = [
        f"**Statement:** {portion['statement_description']}",
        "**Amount Written Off:** " + format_currency(
            amount_owing, db.get_setting('currency', 'CAD'), thousands=False),
        f"**Reason:** {reason_label}"
    ]
    if to_cents(returned) > 0:
        content_parts.append("**Returned to Credit:** " + format_currency(
            returned, db.get_setting('currency', 'CAD'), thousands=False))
    if note:
        content_parts.append(f"**Note:** {note}")
    
    comm_content = '\n\n'.join(content_parts)
    
    # Format current time for comm_time
    now_dt = datetime.fromtimestamp(now)
    comm_time = now_dt.strftime('%I:%M %p').lstrip('0')
    
    # Create Communication entry in client file
    cursor.execute("""
        INSERT INTO entries (
            client_id, class, created_at, modified_at,
            description, content, comm_recipient, comm_type,
            comm_date, comm_time, locked, locked_at
        ) VALUES (?, 'communication', ?, ?, ?, ?, 'internal_note', 'administrative', ?, ?, 1, ?)
    """, (
        portion['client_id'],
        now,
        now,
        comm_description,
        comm_content,
        now,
        comm_time,
        now
    ))
    
    # If uncollectible, create Bad Debt expense entry
    if reason == 'uncollectible':
        # Check if "Bad Debt" category exists, create if not
        category_id = _get_or_create_category(cursor, 'Bad Debt', now)

        # Check if payee with file number exists, create if not
        payee_id = _get_or_create_payee(cursor, portion['file_number'], now)

        # Create expense entry
        expense_description = "Uncollectible"
        expense_content = f"Written off statement for {client_name}"
        if portion['guardian_number']:
            expense_content += f" (Guardian {portion['guardian_number']})"
        
        cursor.execute("""
            INSERT INTO entries (
                client_id, class, ledger_type, created_at, modified_at,
                description, content, ledger_date, category_id, payee_id,
                total_amount, tax_amount, statement_id
            ) VALUES (?, 'expense', 'expense', ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
        """, (
            None,
            now,
            now,
            expense_description,
            expense_content,
            _midnight(now),
            category_id,
            payee_id,
            money_float(amount_owing),
            portion['statement_entry_id']
        ))
    
    conn.commit()
    
    return jsonify({'success': True, 'returned_to_credit': money_float(returned)})
