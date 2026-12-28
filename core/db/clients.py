"""Client records — core CRUD, search, and the per-client lookups (profile,
last session date, file-number existence).

Extracted from core/database.py (Step 3). Relies on self.connect() from the
base Database class.
"""
import time

import sqlcipher3 as sqlite3
from typing import Any, Dict, List, Optional
from datetime import datetime, timedelta
from decimal import Decimal

from core.money import dec, quantize_cents


class ClientMixin:

    
    def add_client(self, client_data: Dict[str, Any]) -> int:
        """Add new client."""
        conn = self.connect()
        cursor = conn.cursor()
        
        now = int(time.time())
        
        cursor.execute("""
            INSERT INTO clients (
                file_number, first_name, middle_name, last_name, type_id,
                session_offset, created_at, modified_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            client_data['file_number'],
            client_data['first_name'],
            client_data.get('middle_name', ''),
            client_data['last_name'],
            client_data['type_id'],
            client_data.get('session_offset', 0),
            now,
            now
        ))
        
        client_id = cursor.lastrowid
        self.commit()
        
        return client_id
    
    def file_number_exists(self, file_number: str,
                           for_client: Optional[int] = None) -> bool:
        """Is a file number in use, or was it ever, by another client?

        `for_client` is a client being renumbered, who may keep their number
        or go back to one of their own.
        """
        conn = self.connect()
        cursor = conn.cursor()
        me = for_client if for_client is not None else -1
        cursor.execute("SELECT 1 FROM clients WHERE file_number = ? AND id != ?",
                       (file_number, me))
        if cursor.fetchone() is not None:
            return True
        # A number a client has left behind is theirs for good. Their
        # payments are in the ledger under it.
        cursor.execute("SELECT 1 FROM retired_file_numbers "
                       "WHERE file_number = ? AND client_id != ?", (file_number, me))
        if cursor.fetchone() is not None:
            return True
        # Renumbered before 2026-12-28, when nothing was kept: a payment
        # recorded under this number belongs to someone else.
        cursor.execute("""
            SELECT 1 FROM entries e
            JOIN payment_allocations a ON a.entry_id = e.id
            WHERE e.class = 'income' AND e.source = ? AND a.client_id != ?
            LIMIT 1
        """, (file_number, me))
        if cursor.fetchone() is not None:
            return True
        # A file number retired with a disposed client stays retired: the
        # ledger still carries that client's payments under it, and reusing
        # it would put them on the new client's Payment Record.
        cursor.execute("SELECT 1 FROM archived_clients WHERE file_number = ?",
                       (file_number,))
        return cursor.fetchone() is not None

    def get_client(self, client_id: int) -> Optional[Dict[str, Any]]:
        """Get client by ID."""
        conn = self.connect()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM clients WHERE id = ?", (client_id,))
        row = cursor.fetchone()
        
        return dict(row) if row else None
    
    def get_all_clients(self, type_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Get all clients, optionally filtered by type."""
        conn = self.connect()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        if type_id:
            cursor.execute(
                "SELECT * FROM clients WHERE type_id = ? AND is_deleted = 0 ORDER BY file_number",
                (type_id,)
            )
        else:
            cursor.execute("SELECT * FROM clients WHERE is_deleted = 0 ORDER BY file_number")
        
        rows = cursor.fetchall()
        
        return [dict(row) for row in rows]

    # Allowed column names for dynamic UPDATE queries (security: prevents SQL injection via column names)
    ALLOWED_CLIENT_COLUMNS = frozenset({
        'file_number', 'first_name', 'middle_name', 'last_name', 'type_id',
        'session_offset', 'retention_days', 'is_deleted', 'modified_at',
        'waitlisted_at', 'waitlist_note'
    })

    ALLOWED_ENTRY_COLUMNS = frozenset({
        # Common fields
        'client_id', 'class', 'description', 'content',
        # Profile fields
        'email', 'phone', 'home_phone', 'work_phone', 'text_number', 'address',
        'date_of_birth', 'preferred_contact', 'ok_to_leave_message',
        'emergency_contact_name', 'emergency_contact_phone', 'emergency_contact_relationship',
        'referral_source', 'additional_info', 'meeting_link',
        'session_base', 'session_tax_rate', 'session_total', 'default_session_duration',
        'is_minor', 'guardian1_name', 'guardian1_email', 'guardian1_phone', 'guardian1_address',
        'guardian1_pays_percent', 'has_guardian2', 'guardian2_name', 'guardian2_email',
        'guardian2_phone', 'guardian2_address', 'guardian2_pays_percent',
        # Session fields
        'modality', 'format', 'session_number', 'service', 'session_date', 'session_time',
        'duration', 'base_fee', 'tax_rate', 'fee', 'is_consultation', 'is_pro_bono',
        'mood', 'affect', 'risk_assessment',
        # Communication fields
        'comm_recipient', 'comm_type', 'comm_date', 'comm_time',
        # Absence fields
        'absence_date', 'absence_time',
        # Item fields
        'item_date', 'item_time', 'base_price', 'guardian1_amount', 'guardian2_amount',
        # Upload fields
        'upload_date', 'upload_time',
        # Ledger fields
        'ledger_date', 'ledger_type', 'source', 'payee_id', 'category_id',
        'base_amount', 'tax_amount', 'total_amount', 'statement_id',
        # Statement fields
        'statement_total', 'statement_tax_total', 'payment_status', 'payment_notes',
        'date_sent', 'date_paid', 'is_void',
        # Edit tracking
        'edit_history', 'locked', 'locked_at',
        # Redaction
        'is_redacted', 'redacted_at', 'redaction_reason',
        # Metadata
        'modified_at'
    })

    # Columns where '' is semantically wrong — they're INTEGER or REAL in the
    # schema, so SQLite stores '' as TEXT, which sorts above all numbers,
    # breaks BETWEEN/range filters and ORDER BY, and causes IS NULL checks to
    # silently fail (e.g. `if statement_id is not None` returns True for ''
    # entries). add_entry coerces '' → None for these so SQLite stores NULL.
    # See CODE_REVIEW.md H5.
    TYPED_ENTRY_COLUMNS = frozenset({
        # Integer date/time columns
        'session_date', 'comm_date', 'absence_date', 'item_date',
        'upload_date', 'ledger_date', 'date_sent', 'date_paid',
        'locked_at', 'redacted_at', 'date_of_birth',
        # Other integer columns
        'session_number', 'duration', 'default_session_duration',
        'payee_id', 'category_id', 'statement_id',
        'guardian1_pays_percent', 'guardian2_pays_percent',
        # Boolean (stored as INTEGER) columns
        'is_minor', 'has_guardian2', 'is_consultation', 'is_pro_bono',
        'is_void', 'locked', 'is_redacted',
        # Real (money/percentage) columns
        'base_fee', 'tax_rate', 'fee', 'base_price',
        'base_amount', 'tax_amount', 'total_amount',
        'statement_total', 'statement_tax_total',
        'session_base', 'session_tax_rate', 'session_total',
        'guardian1_amount', 'guardian2_amount',
    })

    def file_numbers_of(self, client_id: int) -> List[str]:
        """A client's file number, followed by any they had before."""
        cursor = self.connect().cursor()
        cursor.execute("SELECT file_number FROM clients WHERE id = ?", (client_id,))
        numbers = [row[0] for row in cursor.fetchall()]
        cursor.execute("SELECT file_number FROM retired_file_numbers "
                       "WHERE client_id = ? ORDER BY retired_at", (client_id,))
        return numbers + [row[0] for row in cursor.fetchall() if row[0] not in numbers]

    def client_ledger_filters(self, client_id: int):
        """SQL picking one client's rows out of the ledger, for the Payment
        Record and its preview: ((income sql, params), (refund sql, params)).
        `e` is the entries table.

        Who a payment belongs to is read from its allocations, or from the
        statement it paid. The payor text is only a fallback for rows that
        have neither (typed into the ledger by hand). It used to count on
        its own, so a second client given a renumbered client's old file
        number got their payments on the record as well.
        """
        numbers = self.file_numbers_of(client_id)
        marks = ','.join('?' * len(numbers))
        mine = ("(SELECT id FROM entries WHERE class = 'statement' "
                "AND client_id = ?)")
        unowned = ("e.statement_id IS NULL AND NOT EXISTS "
                   "(SELECT 1 FROM payment_allocations x WHERE x.entry_id = e.id)")
        income = (f"(EXISTS (SELECT 1 FROM payment_allocations a "
                  f"WHERE a.entry_id = e.id AND a.client_id = ?) "
                  f"OR e.statement_id IN {mine} "
                  f"OR ({unowned} AND e.source IN ({marks})))",
                  (client_id, client_id, *numbers))
        # Until 2.1, writing off a statement as uncollectible booked an expense
        # against it. No money went back to the client.
        refund = (f"((e.statement_id IN {mine} "
                  f"AND COALESCE(e.description, '') != 'Uncollectible') OR (e.statement_id IS NULL "
                  f"AND e.payee_id IN (SELECT id FROM payees WHERE name IN ({marks}))))",
                  (client_id, *numbers))
        return income, refund

    def update_client(self, client_id: int, client_data: Dict[str, Any]) -> bool:
        """Update client."""
        conn = self.connect()
        cursor = conn.cursor()

        now = int(time.time())

        if client_data.get('file_number'):
            cursor.execute("""
                INSERT OR IGNORE INTO retired_file_numbers
                SELECT file_number, id, ? FROM clients
                WHERE id = ? AND file_number != ?
            """, (now, client_id, client_data['file_number']))
            cursor.execute("DELETE FROM retired_file_numbers "
                           "WHERE client_id = ? AND file_number = ?",
                           (client_id, client_data['file_number']))

        # The wait list only exists for Inactive clients. Any type change to
        # something else drops the client off it, here rather than in the
        # route, so no path can leave a hidden tick on an Active file.
        if client_data.get('type_id') is not None \
                and not self._is_inactive_type(client_data['type_id']):
            client_data = dict(client_data,
                               waitlisted_at=None, waitlist_note=None)

        # Build UPDATE statement dynamically based on provided fields
        set_clauses = []
        values = []

        for key, value in client_data.items():
            if key != 'id':
                # Validate column name against whitelist
                if key not in self.ALLOWED_CLIENT_COLUMNS:
                    raise ValueError(f"Invalid column name: {key}")
                set_clauses.append(f"{key} = ?")
                values.append(value)
        
        set_clauses.append("modified_at = ?")
        values.append(now)
        values.append(client_id)
        
        cursor.execute(f"""
            UPDATE clients 
            SET {', '.join(set_clauses)}
            WHERE id = ?
        """, values)
        
        self.commit()
        
        return True
    
    # ------------------------------------------------------------------
    # WAIT LIST
    # ------------------------------------------------------------------

    def _is_inactive_type(self, type_id) -> bool:
        """True if type_id is the seeded Inactive workflow type.

        Matched on is_system_locked, not the name — same rule as the
        retention sweep (core/db/retention.py).
        """
        cursor = self.connect().cursor()
        cursor.execute("SELECT is_system_locked FROM client_types WHERE id = ?",
                       (type_id,))
        row = cursor.fetchone()
        return bool(row and row[0])

    def set_client_waitlist(self, client_id: int, on_list: bool,
                            note: Optional[str] = None) -> bool:
        """Put a client on the wait list, update their note, or take them off.

        Only Inactive clients can be on the list; returns False (and changes
        nothing) for anyone else. The date is stamped once, when the client
        joins, and kept on later saves so editing the note never costs them
        their place in line.
        """
        client = self.get_client(client_id)
        if not client or client.get('is_deleted'):
            return False

        conn = self.connect()
        cursor = conn.cursor()
        now = int(time.time())

        if not on_list:
            cursor.execute("""
                UPDATE clients
                SET waitlisted_at = NULL, waitlist_note = NULL, modified_at = ?
                WHERE id = ?
            """, (now, client_id))
            self.commit()
            return True

        if not self._is_inactive_type(client['type_id']):
            return False

        cursor.execute("""
            UPDATE clients
            SET waitlisted_at = COALESCE(waitlisted_at, ?),
                waitlist_note = ?, modified_at = ?
            WHERE id = ?
        """, (now, (note or '').strip() or None, now, client_id))
        self.commit()
        return True

    def get_waitlist(self) -> List[Dict[str, Any]]:
        """Clients on the wait list, longest-waiting first, with contact
        details from their profile."""
        conn = self.connect()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("""
            SELECT c.id, c.file_number, c.first_name, c.middle_name,
                   c.last_name, c.waitlisted_at, c.waitlist_note,
                   (SELECT phone FROM entries
                    WHERE client_id = c.id AND class = 'profile'
                    LIMIT 1) AS phone,
                   (SELECT email FROM entries
                    WHERE client_id = c.id AND class = 'profile'
                    LIMIT 1) AS email
            FROM clients c
            JOIN client_types ct ON c.type_id = ct.id
            WHERE c.waitlisted_at IS NOT NULL
              AND c.is_deleted = 0
              AND ct.is_system_locked = 1
            ORDER BY c.waitlisted_at ASC, c.id ASC
        """)
        return [dict(row) for row in cursor.fetchall()]

    def search_clients(self, search_term: str) -> List[Dict[str, Any]]:
        """Search clients by name, file number, email, or phone."""
        conn = self.connect()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Escape LIKE wildcards (% and _) and the escape character itself so
        # a search for e.g. '100%' matches literally instead of acting as a
        # wildcard (CODE_REVIEW.md L14).
        escaped_term = (search_term
                        .replace('\\', '\\\\')
                        .replace('%', '\\%')
                        .replace('_', '\\_'))

        # Search in client table and profile entries
        cursor.execute("""
            SELECT DISTINCT c.* FROM clients c
            LEFT JOIN entries e ON c.id = e.client_id AND e.class = 'profile'
            WHERE c.is_deleted = 0 AND (
                c.file_number LIKE ? ESCAPE '\\' OR
                c.first_name LIKE ? ESCAPE '\\' OR
                c.last_name LIKE ? ESCAPE '\\' OR
                e.email LIKE ? ESCAPE '\\' OR
                e.phone LIKE ? ESCAPE '\\'
            )
            ORDER BY c.file_number
        """, (f'%{escaped_term}%',) * 5)
        
        rows = cursor.fetchall()
        
        return [dict(row) for row in rows]
    
    def get_last_session_date(self, client_id: int) -> int:
        """Get timestamp of client's most recent session."""
        conn = self.connect()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT session_date FROM entries
            WHERE client_id = ? AND class = 'session'
            ORDER BY session_date DESC
            LIMIT 1
        """, (client_id,))
        
        row = cursor.fetchone()
        
        return row[0] if row else 0
    
    def get_payment_status(self, client_id: int) -> str:
        """Get client's payment status based on statement_portions.
        
        Returns:
            'paid' (green) - No outstanding portions, or all paid/written_off
            'pending' (yellow) - Has sent/partial portions, none overdue
            'overdue' (red) - Has sent portions 30+ days old
        """
        conn = self.connect()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        # Get all non-paid, non-written-off portions for this client
        cursor.execute("""
            SELECT status, date_sent 
            FROM statement_portions 
            WHERE client_id = ? AND status NOT IN ('paid', 'written_off')
        """, (client_id,))
        
        portions = cursor.fetchall()
        
        # No outstanding portions = paid/current
        if not portions:
            return 'paid'
        
        # Check for overdue (sent more than 30 days ago)
        thirty_days_ago = int((datetime.now() - timedelta(days=30)).timestamp())
        
        for portion in portions:
            status = portion['status']
            date_sent = portion['date_sent']
            
            # If sent and date_sent is 30+ days ago, it's overdue
            if status in ('sent', 'partial') and date_sent and date_sent < thirty_days_ago:
                return 'overdue'
        
        # Has outstanding portions but none overdue = pending
        return 'pending'


    def count_pending_invoices(self) -> int:
        """Count statement portions that aren't fully paid or written off.
        
        Returns count of portions with status not in ('paid', 'written_off')
        """
        conn = self.connect()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT COUNT(*) 
            FROM statement_portions 
            WHERE status NOT IN ('paid', 'written_off')
        """)
        
        return cursor.fetchone()[0]

    def get_unbilled_total(self, client_id: int) -> Decimal:
        """Total owing for this client's billable, locked, not-yet-billed entries.

        Mirrors the statement generator's find_unbilled predicate and fee
        resolution exactly (sessions/absences/items that are locked and have no
        statement_id, excluding consultations, pro bono, and zero-fee), but
        scoped to a single client with no date bound. This is the "what a
        statement would bill right now" figure. Unlike the bulk generation
        picker, it does NOT exclude Inactive clients — on an individual file you
        still want to see what an inactive client owes. Drafts (locked = 0) are
        excluded, since they aren't billable yet.
        """
        conn = self.connect()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT class, fee, base_fee, base_price
            FROM entries
            WHERE client_id = ?
            AND class IN ('session', 'absence', 'item')
            AND statement_id IS NULL
            AND locked = 1
            AND (
                (class = 'session' AND fee > 0)
                OR (class = 'absence' AND (fee > 0 OR base_fee > 0))
                OR (class = 'item' AND (fee != 0 OR base_price != 0))
            )
        """, (client_id,))

        total = dec(0)
        for row in cursor.fetchall():
            # Same fee resolution as find_unbilled: prefer fee, fall back to
            # base_price (items) / base_fee (absences).
            fee = row['fee']
            if not fee:
                if row['class'] == 'item':
                    fee = row['base_price'] or 0
                elif row['class'] == 'absence':
                    fee = row['base_fee'] or 0
                else:
                    fee = 0
            total += dec(fee)

        return quantize_cents(total)

    def get_unbilled_total_all(self) -> Decimal:
        """get_unbilled_total summed over every (non-deleted) client, in
        one query. Same predicate and fee resolution; used by the home
        page, which used to call the per-client version once per client."""
        conn = self.connect()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT e.class, e.fee, e.base_fee, e.base_price
            FROM entries e
            JOIN clients c ON c.id = e.client_id
            WHERE c.is_deleted = 0
            AND e.class IN ('session', 'absence', 'item')
            AND e.statement_id IS NULL
            AND e.locked = 1
            AND (
                (e.class = 'session' AND e.fee > 0)
                OR (e.class = 'absence' AND (e.fee > 0 OR e.base_fee > 0))
                OR (e.class = 'item' AND (e.fee != 0 OR e.base_price != 0))
            )
        """)
        total = dec(0)
        for entry_class, fee, base_fee, base_price in cursor.fetchall():
            if not fee:
                if entry_class == 'item':
                    fee = base_price or 0
                elif entry_class == 'absence':
                    fee = base_fee or 0
                else:
                    fee = 0
            total += dec(fee)
        return quantize_cents(total)

    def count_sessions_between(self, start_ts: int, end_ts: int) -> int:
        """Sessions (not consultations) dated in the range, across all
        non-deleted clients. Sessions with no date are simply not counted."""
        cursor = self.connect().cursor()
        cursor.execute("""
            SELECT COUNT(*)
            FROM entries e
            JOIN clients c ON c.id = e.client_id
            WHERE c.is_deleted = 0
            AND e.class = 'session'
            AND COALESCE(e.is_consultation, 0) = 0
            AND COALESCE(e.is_redacted, 0) = 0
            AND e.session_date BETWEEN ? AND ?
        """, (start_ts, end_ts))
        return cursor.fetchone()[0]

    def get_outstanding_balance(self, client_id: int) -> Decimal:
        """Total still owing on this client's generated statement portions.

        Sum of (amount_due - amount_paid) over statement_portions that are not
        fully paid or written off — includes 'ready' (generated but not yet
        sent), 'sent', and 'partial'. Exact Decimal arithmetic via core.money.
        This is separate from get_unbilled_total: work that has been billed but
        not yet paid, vs. work not yet billed.
        """
        conn = self.connect()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT amount_due, amount_paid
            FROM statement_portions
            WHERE client_id = ?
            AND status NOT IN ('paid', 'written_off')
        """, (client_id,))

        total = dec(0)
        for row in cursor.fetchall():
            total += dec(row['amount_due']) - dec(row['amount_paid'] or 0)

        return quantize_cents(total)

    def get_prior_outstanding(self, client_id: int,
                              exclude_statement_entry_id: int,
                              guardian_number: Optional[int]) -> Decimal:
        """Balance still owing on statements BILLED BEFORE the given one.

        Sum of (amount_due - amount_paid) over this client's OTHER statement
        portions with status 'sent' or 'partial', scoped to the same payer
        (guardian_number, NULL-safe via IS). Used by the statement PDF's
        "Previous balance" line, so the scoping rules matter:

        - The current statement's own portion is excluded (it IS the
          "current charges").
        - 'ready' portions are excluded: a statement the client has never
          received is not a "previous balance" they've been ignoring —
          in particular, two statements generated in the same batch must
          not list each other.
        - 'paid'/'written_off' are excluded as settled.
        - Guardian scoping means each guardian's PDF shows only THEIR
          prior balance on a split statement.

        Display-only: nothing here changes amount_due or how payments and
        write-offs apply (each statement still settles separately).
        """
        conn = self.connect()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT amount_due, amount_paid
            FROM statement_portions
            WHERE client_id = ?
            AND statement_entry_id != ?
            AND guardian_number IS ?
            AND status IN ('sent', 'partial')
        """, (client_id, exclude_statement_entry_id, guardian_number))

        total = dec(0)
        for row in cursor.fetchall():
            total += dec(row['amount_due']) - dec(row['amount_paid'] or 0)

        return quantize_cents(total)

    def get_profile_entry(self, client_id: int) -> Optional[Dict[str, Any]]:
        """Get client's profile entry."""
        conn = self.connect()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT * FROM entries
            WHERE client_id = ? AND class = 'profile'
            LIMIT 1
        """, (client_id,))
        
        row = cursor.fetchone()
        
        return dict(row) if row else None
