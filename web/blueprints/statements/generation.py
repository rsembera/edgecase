"""Statement generation: find unbilled entries and create statements.

Extracted from the statements.py blueprint split.
"""
from flask import request, jsonify
from datetime import datetime
import calendar
import json
import time
from core.money import dec, money_float, to_cents
from core.billing import (compute_statement_totals, entry_fee, item_shares_problem,
                          payer_lines, split_guardian_amounts)
from web.blueprints.statements.common import statements_bp, get_db


def _apply_credit(db, cursor, client_id, guardian_number, portion_id,
                  amount_due, statement_total, statement_tax, now):
    """Spend any credit this payer holds against a just-created portion.

    Carry-forward already pulls prior DEBITS onto the next statement
    without asking; a credit is the same thing with the opposite sign, and
    carrying only what the client owes would be asymmetric in the
    practitioner's favour. So credit is applied automatically — and shown
    as its own line on the PDF, never silently.

    Runs on the generation cursor, so a credit cannot be spent twice even
    by two statements generated in the same batch.
    """
    consumed = db.consume_credit(cursor, client_id, guardian_number,
                                 portion_id, amount_due, now,
                                 statement_tax=statement_tax,
                                 statement_total=statement_total)
    if to_cents(consumed) > 0:
        # Status stays 'ready': the statement still has to be sent, even
        # when credit covers all of it. mark-sent settles it on the way out.
        cursor.execute("""
            UPDATE statement_portions SET amount_paid = ? WHERE id = ?
        """, (money_float(consumed), portion_id))
    return consumed


@statements_bp.route('/find-unbilled', methods=['GET'])
def find_unbilled():
    """Find all clients with unbilled entries in date range."""
    db = get_db()
    
    start_date = request.args.get('start')
    end_date = request.args.get('end')
    
    if not start_date or not end_date:
        return jsonify({'success': False, 'error': 'Date range required'}), 400
    
    # Convert to timestamps (with day clamping for invalid dates like Nov 31)
    
    start_parts = start_date.split('-')
    start_year, start_month, start_day = int(start_parts[0]), int(start_parts[1]), int(start_parts[2])
    start_day = min(start_day, calendar.monthrange(start_year, start_month)[1])
    start_ts = int(datetime(start_year, start_month, start_day).timestamp())
    
    end_parts = end_date.split('-')
    end_year, end_month, end_day = int(end_parts[0]), int(end_parts[1]), int(end_parts[2])
    end_day = min(end_day, calendar.monthrange(end_year, end_month)[1])
    end_ts = int(datetime(end_year, end_month, end_day, 23, 59, 59).timestamp())

    if end_ts < start_ts:
        # An empty result here would read as "nothing to bill" when the
        # range simply excludes everything. Same check in generate().
        return jsonify({'success': False,
                        'error': 'The To date is before the From date.'}), 400
    
    conn = db.connect()
    cursor = conn.cursor()
    
    # Find billable entries (sessions, absences, items) that aren't linked to a statement
    # and fall within the date range
    # Exclude consultations (fee=0) and pro bono sessions
    #
    # Inactive clients ARE included (decided 2026-11-11). They used to be
    # filtered out here, so the last sessions of a client made Inactive
    # before month-end billing never appeared — not in this list and not in
    # the "earlier unbilled" notice — while the client file and the home
    # page went on showing the amount. They are marked in the list instead.
    cursor.execute("""
        SELECT 
            e.id,
            e.client_id,
            e.class,
            e.description,
            e.fee,
            e.base_price,
            e.base_fee,
            e.session_date,
            e.absence_date,
            e.item_date,
            c.file_number,
            c.first_name,
            c.middle_name,
            c.last_name,
            ct.is_system_locked AS is_inactive
        FROM entries e
        JOIN clients c ON e.client_id = c.id
        JOIN client_types ct ON c.type_id = ct.id
        WHERE e.class IN ('session', 'absence', 'item')
        AND e.statement_id IS NULL
        AND e.locked = 1
        AND (
            (e.class = 'session' AND e.session_date BETWEEN ? AND ? AND e.fee > 0)
            OR (e.class = 'absence' AND e.absence_date BETWEEN ? AND ? AND (e.fee > 0 OR e.base_fee > 0))
            OR (e.class = 'item' AND e.item_date BETWEEN ? AND ? AND (e.fee != 0 OR e.base_price != 0))
        )
        ORDER BY c.last_name, c.first_name, e.client_id
    """, (start_ts, end_ts, start_ts, end_ts, start_ts, end_ts))
    
    columns = [col[0] for col in cursor.description]
    rows = cursor.fetchall()
    
    # Group by client
    clients = {}
    for row in rows:
        entry = dict(zip(columns, row))
        client_id = entry['client_id']
        
        if client_id not in clients:
            name_parts = [entry['first_name']]
            if entry['middle_name']:
                name_parts.append(entry['middle_name'])
            name_parts.append(entry['last_name'])
            
            clients[client_id] = {
                'id': client_id, 
                'file_number': entry['file_number'],
                'name': ' '.join(name_parts),
                'inactive': bool(entry['is_inactive']),
                'entries': [],
                'unbilled_total': dec(0)
            }
        
        fee = entry_fee(entry)          # exactly what the statement will bill
        
        clients[client_id]['entries'].append({
            'id': entry['id'],
            'class': entry['class'],
            'description': entry['description'],
            'fee': money_float(fee)
        })
        clients[client_id]['unbilled_total'] += fee
    
    # Stragglers: unbilled fee-bearing entries dated BEFORE the range start.
    # Same predicate, earlier dates. Reported, never auto-included: an old
    # unbilled entry may be unbilled on purpose (fee under discussion, pro
    # bono pending), and widening the range is a billing decision that stays
    # with the practitioner. The generator just refuses to be silently
    # incomplete about it.
    cursor.execute("""
        SELECT COUNT(*) AS n,
               MIN(CASE e.class
                   WHEN 'session' THEN e.session_date
                   WHEN 'absence' THEN e.absence_date
                   ELSE e.item_date END) AS earliest
        FROM entries e
        JOIN clients c ON e.client_id = c.id
        JOIN client_types ct ON c.type_id = ct.id
        WHERE e.class IN ('session', 'absence', 'item')
        AND e.statement_id IS NULL
        AND e.locked = 1
        AND (
            (e.class = 'session' AND e.session_date < ? AND e.fee > 0)
            OR (e.class = 'absence' AND e.absence_date < ? AND (e.fee > 0 OR e.base_fee > 0))
            OR (e.class = 'item' AND e.item_date < ? AND (e.fee != 0 OR e.base_price != 0))
        )
    """, (start_ts, start_ts, start_ts))
    n_before, earliest_ts = cursor.fetchone()
    earlier_unbilled = None
    if n_before:
        earlier_unbilled = {
            'count': n_before,
            'earliest': datetime.fromtimestamp(earliest_ts).strftime('%Y-%m-%d'),
        }

    for found in clients.values():
        found['unbilled_total'] = money_float(found['unbilled_total'])

    return jsonify({
        'success': True,
        'clients': list(clients.values()),
        'earlier_unbilled': earlier_unbilled
    })


@statements_bp.route('/generate', methods=['POST'])
def generate_statements():
    """Generate statements for selected clients."""
    db = get_db()
    
    data = request.get_json()
    if not data:
        return jsonify({'success': False, 'error': 'Invalid request data'}), 400
    
    client_ids = data.get('client_ids', [])
    start_date = data.get('start_date')
    end_date = data.get('end_date')
    
    if not client_ids:
        return jsonify({'success': False, 'error': 'No clients selected'}), 400
    
    # Validate and convert date strings
    try:
        start_parts = start_date.split('-')
        start_year, start_month, start_day = int(start_parts[0]), int(start_parts[1]), int(start_parts[2])
        start_day = min(start_day, calendar.monthrange(start_year, start_month)[1])
        start_ts = int(datetime(start_year, start_month, start_day).timestamp())
        
        end_parts = end_date.split('-')
        end_year, end_month, end_day = int(end_parts[0]), int(end_parts[1]), int(end_parts[2])
        end_day = min(end_day, calendar.monthrange(end_year, end_month)[1])
        end_ts = int(datetime(end_year, end_month, end_day, 23, 59, 59).timestamp())
    except (ValueError, IndexError, TypeError, AttributeError) as e:
        return jsonify({'success': False, 'error': f'Invalid date format: {e}'}), 400

    if end_ts < start_ts:
        return jsonify({'success': False,
                        'error': 'The To date is before the From date.'}), 400
    
    now = int(time.time())
    conn = db.connect()
    cursor = conn.cursor()
    
    generated = []
    skipped = []
    
    for client_id in client_ids:
        # Get client info
        cursor.execute("""
            SELECT c.*, ct.name as type_name
            FROM clients c
            JOIN client_types ct ON c.type_id = ct.id
            WHERE c.id = ?
        """, (client_id,))
        client_row = cursor.fetchone()
        if not client_row:
            continue
        client_cols = [col[0] for col in cursor.description]
        client = dict(zip(client_cols, client_row))
        name_parts = [client['first_name']]
        if client['middle_name']:
            name_parts.append(client['middle_name'])
        name_parts.append(client['last_name'])
        client_name = ' '.join(name_parts)
        
        # Get client's profile for guardian info
        cursor.execute("""
            SELECT * FROM entries 
            WHERE client_id = ? AND class = 'profile'
            ORDER BY created_at DESC LIMIT 1
        """, (client_id,))
        profile_row = cursor.fetchone()
        profile = None
        if profile_row:
            profile_cols = [col[0] for col in cursor.description]
            profile = dict(zip(profile_cols, profile_row))
        
        # Get unbilled entries for this client in date range
        cursor.execute("""
            SELECT id, class, description, fee, base_price, base_fee, tax_rate,
                   session_date, absence_date, item_date,
                   guardian1_amount, guardian2_amount
            FROM entries
            WHERE client_id = ?
            AND class IN ('session', 'absence', 'item')
            AND statement_id IS NULL
            AND locked = 1
            AND (
                (class = 'session' AND session_date BETWEEN ? AND ? AND fee > 0)
                OR (class = 'absence' AND absence_date BETWEEN ? AND ? AND (fee > 0 OR base_fee > 0))
                OR (class = 'item' AND item_date BETWEEN ? AND ? AND (fee != 0 OR base_price != 0))
            )
        """, (client_id, start_ts, end_ts, start_ts, end_ts, start_ts, end_ts))
        
        entry_rows = cursor.fetchall()
        if not entry_rows:
            continue
        
        entry_cols = [col[0] for col in cursor.description]
        entries = [dict(zip(entry_cols, row)) for row in entry_rows]
        
        # Calculate total and total tax (Decimal arithmetic — see core/billing.py)
        total, total_tax = compute_statement_totals(entries)

        # A period whose credits outweigh its charges produces no statement.
        # The item form invites credit lines ("Use negative amounts for
        # credits"), and normally they simply reduce the period's total —
        # but with too few charges to absorb one, the statement total goes
        # negative, and a document telling the client THEY are owed money
        # is not something to send. The entries stay unbilled, so the
        # credit carries forward to the next period that can absorb it.
        # Zero is allowed through: it documents that a credit exactly
        # offset the charges, and marks those entries settled.
        if to_cents(total) < 0:
            skipped.append({
                'client_id': client_id,
                'name': client_name,
                'total': money_float(total),
            })
            continue

        # The same rule, applied PER PAYER. On a guardian split the
        # statement total can stay positive while ONE guardian's share nets
        # negative — explicit per-item assignments make this easy (sessions
        # to guardian 1, a credit item to guardian 2). A negative portion
        # has no sane life downstream: credit application skips it, and
        # mark-sent's "amount_paid >= amount_due" test settles it on the
        # spot, evaporating money that payer is genuinely owed. So the
        # statement is not generated; the entries stay unbilled until a
        # period whose charges can absorb the credit, exactly as above.
        # The split is computed ONCE here and reused at insertion, so the
        # check and the insert can never disagree.
        split_portions = None
        if profile and profile.get('is_minor') and profile.get('guardian1_name'):
            split_portions = split_guardian_amounts(entries, profile, total)
            # An item repriced before 2026-12-28 can hold shares that no
            # longer add up to its price. Bill nobody a wrong amount.
            if sum((to_cents(amt) for _, amt in split_portions), 0) != to_cents(total):
                conn.rollback()
                wrong = [e['description'] for e in entries if e['class'] == 'item'
                         and item_shares_problem(entry_fee(e), e['guardian1_amount'],
                                                 e['guardian2_amount'])]
                return jsonify({'success': False, 'error': (
                    f"No statements were generated. For {client_name}, the "
                    f"guardians' shares don't add up to the price of: "
                    f"{', '.join(wrong) or 'an item'}. Open the item, correct "
                    f"the split, and try again.")}), 400
            negative = [amt for _, amt in split_portions if to_cents(amt) < 0]
            if negative:
                skipped.append({
                    'client_id': client_id,
                    'name': client_name,
                    'total': money_float(min(negative)),
                })
                continue
        
        # Create statement description (use already-clamped values)
        start_dt = datetime(start_year, start_month, start_day)
        end_dt = datetime(end_year, end_month, end_day)
        description = f"Statement {start_dt.strftime('%B %Y')}"
        if start_dt.month != end_dt.month:
            description = f"Statement {start_dt.strftime('%B')} - {end_dt.strftime('%B %Y')}"
        
        # Create Statement entry
        cursor.execute("""
            INSERT INTO entries (
                client_id, class, created_at, modified_at,
                description, statement_total, statement_tax_total
            ) VALUES (?, 'statement', ?, ?, ?, ?, ?)
        """, (client_id, now, now, description,
              money_float(total), money_float(total_tax)))
        
        statement_id = cursor.lastrowid
        
        # Mark entries as billed
        entry_ids = [e['id'] for e in entries]
        cursor.execute(f"""
            UPDATE entries SET statement_id = ?
            WHERE id IN ({','.join('?' * len(entry_ids))})
        """, [statement_id] + entry_ids)
        
        # Create statement portions
        # Check if minor with guardian billing
        if split_portions is not None:
            # Guardian split logic lives in core/billing.py:
            # explicit per-item amounts honored; percentage pool split with
            # the exact remainder to guardian 2; single guardian (H3) pays
            # the full statement amount. Computed above (negative-portion
            # check) and reused here.
            lines = payer_lines(entries, profile)
            for guardian_number, amount in split_portions:
                cursor.execute("""
                    INSERT INTO statement_portions (
                        statement_entry_id, client_id, guardian_number,
                        amount_due, amount_paid, status, created_at, line_shares
                    ) VALUES (?, ?, ?, ?, 0, 'ready', ?, ?)
                """, (statement_id, client_id, guardian_number,
                      money_float(amount), now,
                      json.dumps({e['id']: [str(fee), str(base)] for e, (fee, base)
                                  in zip(entries, lines[guardian_number], strict=True)})))
                _apply_credit(db, cursor, client_id, guardian_number,
                              cursor.lastrowid, amount, total, total_tax, now)
        else:
            # Single portion for client
            cursor.execute("""
                INSERT INTO statement_portions (
                    statement_entry_id, client_id, guardian_number,
                    amount_due, amount_paid, status, created_at
                ) VALUES (?, ?, NULL, ?, 0, 'ready', ?)
            """, (statement_id, client_id, money_float(total), now))
            _apply_credit(db, cursor, client_id, None, cursor.lastrowid,
                          total, total, total_tax, now)

        generated.append({
            'client_id': client_id,
            'statement_id': statement_id,
            'total': money_float(total)
        })
    
    try:
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'error': f'Database error: {str(e)}'}), 500
    
    # Count total portions created (M9: guard the empty case — an
    # `IN ()` query raises OperationalError before reaching the ternary)
    if generated:
        cursor.execute("""
            SELECT COUNT(*) FROM statement_portions
            WHERE statement_entry_id IN ({})
        """.format(','.join('?' * len(generated))), [g['statement_id'] for g in generated])
        portion_count = cursor.fetchone()[0]
    else:
        portion_count = 0
    
    return jsonify({
        'success': True,
        'generated': generated,
        'count': len(generated),
        'portion_count': portion_count,
        'skipped': skipped,
    })
