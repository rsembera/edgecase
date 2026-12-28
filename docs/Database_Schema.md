# EdgeCase Equalizer - Database Schema

**Purpose:** Complete database table definitions and design decisions  
**Last Updated:** September 27, 2026

---

## OVERVIEW

EdgeCase uses SQLite with SQLCipher encryption, containing 17 tables organized around an entry-based architecture. All client records (profiles, sessions, communications, etc.) are stored as entries in a unified table with class-specific fields.

**Database Location:** `~/Applications/edgecase/data/edgecase.db`

**Tables:**
1. clients - Client records
2. client_types - Status categories (Active, Inactive)
3. entries - Unified entry table (THE CORE)
4. link_groups - Couples/Family/Group therapy
5. client_links - Link group membership with fees
6. entry_links - Links between entries across clients
7. attachments - Encrypted file uploads
8. expense_categories - User-defined expense categories
9. payees - Expense payee names
10. income_payors - Income payor names
11. settings - Application settings
12. archived_clients - Retention system archives
13. statement_portions - Statement tracking
14. payment_allocations - Which statements a payment settled; credit on account
15. insurance_providers - Insurer networks the practitioner has joined
16. intake_invitations - AirLock online intake invitations
17. retired_file_numbers - Numbers a client had before being renumbered

---

## FEE ARCHITECTURE

Fees are defined in three places:

1. **Profile** – Individual session fees (`session_base`, `session_tax_rate`, `session_total`)
2. **Link groups** – Per-member fees for couples/family/group sessions
3. **Settings** – Consultation fee (practice-wide, applied when session is marked as consultation)

**Client types have NO fee fields** – they're purely for organization and workflow.

**Guardian billing** is separate from fee definition. It determines who pays (split percentages), not how much.

---

## TABLE DEFINITIONS

### 1. clients

Client records with basic identification.

```sql
CREATE TABLE clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_number TEXT UNIQUE NOT NULL,
    first_name TEXT NOT NULL,
    middle_name TEXT,
    last_name TEXT NOT NULL,
    type_id INTEGER NOT NULL,
    session_offset INTEGER DEFAULT 0,
    retention_days INTEGER,
    created_at INTEGER NOT NULL,
    modified_at INTEGER NOT NULL,
    is_deleted INTEGER DEFAULT 0,
    waitlisted_at INTEGER,          -- added by migration
    waitlist_note TEXT,             -- added by migration
    FOREIGN KEY (type_id) REFERENCES client_types(id)
);
```

**Key Fields:**
- `file_number`: Unique identifier (format depends on settings)
- `session_offset`: Starting session number for migrated clients
- `retention_days`: Set when moving to Inactive status (snapshots the type's retention_period)
- `is_deleted`: Soft delete flag (0 = active, 1 = deleted)
- `waitlisted_at`: When the client joined the wait list (NULL = not waiting). Flag and queue position in one; Inactive clients only, cleared by `update_client` when the type leaves Inactive
- `waitlist_note`: Short note shown on the Wait List page (e.g. availability)

---

### 2. client_types

Status categories for organization and workflow—NOT billing.

```sql
CREATE TABLE client_types (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    color TEXT NOT NULL,
    color_name TEXT,
    bubble_color TEXT,
    retention_period INTEGER,
    is_system INTEGER DEFAULT 0,
    is_system_locked INTEGER DEFAULT 0,
    created_at INTEGER NOT NULL,
    modified_at INTEGER NOT NULL
);
```

**Key Fields:**
- `name`: Type name (e.g., "Active", "Inactive")
- `color`: Hex color for client cards
- `bubble_color`: Light background for client cards
- `retention_period`: How long to keep records after becoming inactive (in days)
- `is_system_locked`: 1 for Inactive (can't delete or edit)

**Default Types:**
- Active (Seafoam #9FCFC0)
- Inactive (Warm Amber #D9C8A5, system-locked)

---

### 3. entries

**THE CORE TABLE** - Unified storage for all entry types.

```sql
CREATE TABLE entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER,
    class TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    modified_at INTEGER NOT NULL,
    
    -- Common fields
    description TEXT,
    content TEXT,
    
    -- Profile-specific fields
    email TEXT,
    phone TEXT,
    home_phone TEXT,
    work_phone TEXT,
    text_number TEXT,
    address TEXT,
    date_of_birth TEXT,
    preferred_contact TEXT,
    ok_to_leave_message TEXT,
    emergency_contact_name TEXT,
    emergency_contact_phone TEXT,
    emergency_contact_relationship TEXT,
    referral_source TEXT,
    additional_info TEXT,
    meeting_link TEXT,
    
    -- Profile session fee fields (individual session pricing)
    session_base REAL,
    session_tax_rate REAL,
    session_total REAL,
    default_session_duration INTEGER,
    
    -- Profile guardian/billing fields
    is_minor INTEGER DEFAULT 0,
    guardian1_name TEXT,
    guardian1_email TEXT,
    guardian1_phone TEXT,
    guardian1_address TEXT,
    guardian1_pays_percent INTEGER DEFAULT 100,
    has_guardian2 INTEGER DEFAULT 0,
    guardian2_name TEXT,
    guardian2_email TEXT,
    guardian2_phone TEXT,
    guardian2_address TEXT,
    guardian2_pays_percent INTEGER DEFAULT 0,
    
    -- Session-specific fields
    modality TEXT,
    format TEXT,
    session_number INTEGER,
    service TEXT,
    session_date INTEGER,
    session_time TEXT,
    duration INTEGER,
    base_fee REAL,
    tax_rate REAL,
    fee REAL,
    is_consultation INTEGER DEFAULT 0,
    is_pro_bono INTEGER DEFAULT 0,
    mood TEXT,
    affect TEXT,
    risk_assessment TEXT,
    
    -- Communication-specific fields
    comm_recipient TEXT,
    comm_type TEXT,
    comm_date INTEGER,
    comm_time TEXT,
    
    -- Absence-specific fields
    absence_date INTEGER,
    absence_time TEXT,
    
    -- Item-specific fields
    item_date INTEGER,
    item_time TEXT,
    base_price REAL,
    guardian1_amount REAL,
    guardian2_amount REAL,
    
    -- Upload-specific fields
    upload_date INTEGER,
    upload_time TEXT,
    
    -- Ledger-specific fields (Income/Expense entries)
    ledger_date INTEGER,
    ledger_type TEXT,
    source TEXT,
    payee_id INTEGER,
    category_id INTEGER,
    base_amount REAL,
    tax_amount REAL,
    total_amount REAL,
    statement_id INTEGER,
    
    -- Statement-specific fields
    statement_total REAL,
    statement_tax_total REAL,
    payment_status TEXT,
    payment_notes TEXT,
    date_sent INTEGER,
    date_paid INTEGER,
    is_void INTEGER DEFAULT 0,
    
    -- Edit tracking
    edit_history TEXT,
    locked INTEGER DEFAULT 0,
    locked_at INTEGER,
    
    -- Redaction (privacy protection)
    is_redacted INTEGER DEFAULT 0,
    redacted_at INTEGER,
    redaction_reason TEXT,
    
    FOREIGN KEY (client_id) REFERENCES clients(id)
);
```

**Entry Classes:**

**Client Entry Types (client_id NOT NULL):**
- `profile` - Client demographics, contact info, and session fees
- `session` - Therapy session notes
- `communication` - Emails, calls, administrative notes
- `absence` - Cancellations and no-shows with fees
- `item` - Billable items (books, letters, reports)
- `upload` - File attachments and documents
- `statement` - Generated invoice record

**Ledger Entry Types (client_id NULL, ledger_type set):**
- `income` - Payment received (ledger_type='income')
- `expense` - Business expenses (ledger_type='expense')

---

### 4. link_groups

Groups for couples/family/group therapy.

```sql
CREATE TABLE link_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    format TEXT,
    session_duration INTEGER,
    created_at INTEGER NOT NULL
);
```

**Key Fields:**
- `format`: 'couples', 'family', or 'group'
- `session_duration`: Default duration for sessions with this group

---

### 5. client_links

**Self-referential link pattern** - Each member gets own row with fees.

```sql
CREATE TABLE client_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id_1 INTEGER NOT NULL,
    client_id_2 INTEGER NOT NULL,
    group_id INTEGER,
    member_base_fee REAL,
    member_tax_rate REAL,
    member_total_fee REAL,
    created_at INTEGER NOT NULL,
    FOREIGN KEY (client_id_1) REFERENCES clients(id),
    FOREIGN KEY (client_id_2) REFERENCES clients(id),
    FOREIGN KEY (group_id) REFERENCES link_groups(id)
);
```

In the self-referential pattern, `client_id_1` and `client_id_2` are the same value. All members of a group share the same `group_id`.

---

### 6. entry_links

Links entries across client files (e.g., linked sessions for couples therapy).

```sql
CREATE TABLE entry_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id_1 INTEGER NOT NULL,
    entry_id_2 INTEGER NOT NULL,
    is_active INTEGER DEFAULT 1,
    FOREIGN KEY (entry_id_1) REFERENCES entries(id),
    FOREIGN KEY (entry_id_2) REFERENCES entries(id),
    UNIQUE(entry_id_1, entry_id_2)
);
```

---

### 7. attachments

Encrypted file uploads for entries.

```sql
CREATE TABLE attachments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    filename TEXT NOT NULL,
    description TEXT,
    filepath TEXT NOT NULL,
    filesize INTEGER,
    uploaded_at INTEGER NOT NULL,
    FOREIGN KEY (entry_id) REFERENCES entries(id)
);
```

**Storage Locations:**
- Client entries: `~/Applications/edgecase/attachments/{client_id}/{entry_id}/`
- Ledger entries: `~/Applications/edgecase/attachments/ledger/{entry_id}/`

---

### 8. expense_categories

User-defined expense categories for tax reporting.

```sql
CREATE TABLE expense_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    created_at INTEGER NOT NULL
);
```

---

### 9. payees

Expense payee names (for autocomplete).

```sql
CREATE TABLE payees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    created_at INTEGER NOT NULL
);
```

---

### 10. income_payors

Income payor names (for autocomplete).

```sql
CREATE TABLE income_payors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    created_at INTEGER NOT NULL
);
```

---

### 11. settings

Application configuration (key-value store).

```sql
CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    modified_at INTEGER NOT NULL
);
```

**Key Settings:**
- `file_number_format`: 'manual', 'date-initials', 'prefix-counter'
- `file_number_prefix`, `file_number_suffix`, `file_number_counter`
- `practice_name`, `therapist_name`, `credentials`
- `email`, `phone`, `address`, `website`
- `currency`: 'CAD', 'USD', 'EUR', 'GBP', etc.
- `consultation_base_price`, `consultation_tax_rate`, `consultation_fee`, `consultation_duration`
- `logo_filename`, `signature_filename`
- `calendar_method`, `calendar_name`
- `email_method`: 'mailto' or 'applescript'
- `statement_email_body`: Email body template
- `registration_info`, `payment_instructions`

---

### 12. archived_clients

Minimal info kept after retention deletion (audit trail).

```sql
CREATE TABLE archived_clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_number TEXT NOT NULL,
    full_name TEXT NOT NULL,
    first_contact INTEGER,
    last_contact INTEGER,
    retain_until INTEGER,
    deleted_at INTEGER NOT NULL
);
```

---

### 17. retired_file_numbers

File numbers a client had before being renumbered. They are never given to
anyone else, and the client's own hand-entered ledger rows are still found
under them (`file_number_exists`, `file_numbers_of`).

```sql
CREATE TABLE retired_file_numbers (
    file_number TEXT NOT NULL,
    client_id INTEGER NOT NULL,
    retired_at INTEGER NOT NULL,
    PRIMARY KEY (file_number, client_id)
);
```

`entries.edit_history` is JSON: `[{timestamp, description, previous}]`.
`previous` (since 2026-12-28) lists `{field, label, value}` for each changed
field, with its complete earlier value.

---

### 13. statement_portions

Tracks individual payment portions for statements.

```sql
CREATE TABLE statement_portions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    statement_entry_id INTEGER NOT NULL,
    client_id INTEGER NOT NULL,
    guardian_number INTEGER,
    amount_due REAL NOT NULL,
    amount_paid REAL DEFAULT 0,
    status TEXT DEFAULT 'ready',
    date_sent INTEGER,
    created_at INTEGER NOT NULL,
    write_off_reason TEXT,
    write_off_date INTEGER,
    write_off_note TEXT,
    line_shares TEXT,
    FOREIGN KEY (statement_entry_id) REFERENCES entries(id),
    FOREIGN KEY (client_id) REFERENCES clients(id)
);
```

**Key Fields:**
- `guardian_number`: NULL for client paying directly, 1 or 2 for guardian splits
- `amount_due`: Total amount for this portion
- `line_shares`: guardian portions only: what this guardian was billed for each
  line when the statement was generated, as JSON `{entry id: [fee, base]}`.
  The PDF prints these, so a later change to the split can't alter it. NULL on
  statements made before 2.1
- `amount_paid`: Running total of payments received — and of credit applied
  at generation time (see payment_allocations)
- `status`: 'ready', 'sent', 'partial', 'paid', 'written_off'

---

### 14. payment_allocations

The sub-ledger recording which statements a payment settled, and any part
of it held as credit. Added 2026-08-09; see
`docs/Payment_Allocation_Plan.md` and `core/db/allocations.py`.

```sql
CREATE TABLE payment_allocations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    portion_id INTEGER,
    client_id INTEGER NOT NULL,
    guardian_number INTEGER,
    amount REAL NOT NULL,
    tax_amount REAL,
    created_at INTEGER NOT NULL,
    is_credit INTEGER DEFAULT 0,
    FOREIGN KEY (entry_id) REFERENCES entries(id),
    FOREIGN KEY (portion_id) REFERENCES statement_portions(id),
    FOREIGN KEY (client_id) REFERENCES clients(id)
);
```

**Key Fields:**
- `entry_id`: the ledger entry this row claims part of. Named `entry_id`
  rather than `income_entry_id` because a refund would be an expense entry.
- `portion_id`: the statement portion settled, or NULL for an unallocated
  remainder held as **credit** on the client's account
- `client_id` / `guardian_number`: the payer scope. Carried here because an
  income entry knows its client only by `source` and its guardian not at
  all, and a credit must never cross payers.
- `amount`: may be negative (a refund allocation); rows for one entry sum to
  that entry's `total_amount`
- `tax_amount`: `prorata_tax` for THIS portion — computed per allocation,
  since two statements settled by one payment can have different tax rates
- `is_credit`: 1 when the row was created by SPENDING credit on a statement
  rather than by a payment arriving. Drives the PDF's "Credit applied" line.

**Invariant:** `SUM(amount) == entries.total_amount` for any entry written
by `record_payment`. Legacy entries that predate the table (or that the
backfill could not resolve) have no rows at all — which is why credit is
read from explicit NULL-portion rows and never derived as "total minus
allocations".

**Indexes:** `idx_alloc_entry`, `idx_alloc_portion`, `idx_alloc_credit`
(client_id, guardian_number).

**Note on `is_credit`:** added a day after the table, so
`_initialize_schema()` carries an idempotent `PRAGMA table_info` guard that
adds the column where it is missing.

---

### 15. insurance_providers

Insurer networks the practitioner has joined. The provider number is the
practitioner's, but which number prints on a document is a property of the
client, so assignment lives on `clients.provider_id` (nullable; added by an
idempotent `PRAGMA table_info` guard). See `core/db/providers.py`.

```sql
CREATE TABLE insurance_providers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    provider_number TEXT NOT NULL,
    number_format TEXT NOT NULL DEFAULT '{name} — Provider No. {number}',
    created_at INTEGER NOT NULL,
    modified_at INTEGER NOT NULL
);
```

**Key Fields:**
- `number_format`: the printed line as the insurer wants it, with `{name}`
  and `{number}` substituted

---

### 16. intake_invitations

AirLock invitations: a link token and PIN issued to a prospective client for
the online intake and/or consent forms. Added 2026-09-27; see
`docs/Intake_Service_Plan.md`, `core/db/airlock.py`, `core/airlock_crypto.py`.
Empty unless AirLock is used.

```sql
CREATE TABLE intake_invitations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER,
    display_name TEXT NOT NULL,
    email TEXT,
    token TEXT UNIQUE NOT NULL,
    token_hash TEXT UNIQUE NOT NULL,
    pin TEXT NOT NULL,
    required_forms TEXT NOT NULL,
    forms_done TEXT NOT NULL DEFAULT '',
    is_minor INTEGER NOT NULL DEFAULT 0,
    key_id TEXT NOT NULL,
    issued_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'issued',
    imported_at INTEGER,
    revoked_at INTEGER,
    FOREIGN KEY (client_id) REFERENCES clients(id)
);
```

**Key Fields:**
- `token` / `pin`: kept so the practitioner can re-read the link; the AirLock
  server only ever receives `token_hash` (SHA-256 of the token) and the PIN
- `required_forms` / `forms_done`: comma-separated subsets of
  `intake,consent`, always in that order
- `key_id`: the AirLock keypair the invitation was issued under; a retired
  keypair is kept until no open invitation references it
- `status`: `issued`, `partial`, `complete`, `imported` or `revoked`.
  **Expired is computed** from `expires_at` (see
  `invitation_effective_status`), never stored
- `client_id`: NULL until import creates the client

**Retention:** `archive_and_delete_client` deletes a client's invitations
before the client row (the foreign key would otherwise block disposal).

**AirLock keypairs** are not a table: they live in `settings` as
`airlock_keys` (JSON, private keys as PEM, inside SQLCipher: a P-256 block and,
since 2026-12-28, an ML-KEM-768 block after it) and
`airlock_active_key_id`.

---

## KEY DESIGN DECISIONS

### Statement System Architecture

**Why statement_portions table?**
- Separates billing tracking from entry data
- Handles guardian splits (2 portions per statement)
- Tracks payment status independently
- Easy to query outstanding statements

**Auto-Income Generation:**
When a payment is recorded (`record_payment`, one transaction):
1. Create ONE Income entry for the amount that actually arrived, on the
   date it arrived — a lump sum settling three statements is still one
   deposit and one ledger line
2. Write a payment_allocations row per statement portion settled, plus one
   NULL-portion row for any remainder held as credit
3. Update each statement_portions row (amount_paid, status)
4. Link the Income to the FIRST statement settled via statement_id, so
   everything that reads that field keeps working; payment_allocations is
   authoritative when present
5. Use file_number as source (privacy - not client name)

**Credit:**
An unallocated remainder is credit on the client's account, scoped to one
payer. Statement generation consumes it automatically — on the generation
cursor, inside the generation transaction, which is what stops two
statements in one batch from both spending it. The PDF shows it as an
explicit "Credit applied" line, and the originating Income entry is never
rewritten.

---

## MIGRATIONS

**Location:** `core/database.py` — `_initialize_schema()` (which runs `CREATE TABLE IF NOT EXISTS`, additive `CREATE INDEX IF NOT EXISTS` statements, and a `PRAGMA table_info` guard that adds `payment_allocations.is_credit` where missing, on every open) plus `_migrate_typed_empty_strings()` and `backfill_payment_allocations()`

**Philosophy:** Always additive, never destructive. Old data stays intact.

---

*For route information, see Route_Reference.md*  
*For design philosophy, see Architecture_Decisions.md*

*Last updated: August 9, 2026*
