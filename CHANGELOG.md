# EdgeCase Equalizer - Changelog

### 2026-12-28 — History rewritten to remove a password

- The testing database's password was in an old testing checklist. It is out of
  the files and out of the history. **Every commit ID after 2026-03-08 changed,
  release tags included;** the references in these docs were updated to match.
  The contents of the releases did not change. MailRepo had the same password in
  old session notes and was rewritten too.
- A git hook on the build machines (`~/.config/git/hooks`) now refuses to commit
  or push a password, a key or a token, in any repository.

### 2026-12-28 — Outside review, part 6: AirLock (security half)

Reviewed separately by Fable (another Claude model, starting cold, running the
code) and Gemini (reading it). No High findings. The table is in
`docs/Outside_Review_2026-12.md`; the server's fixes are in its repository.

- **A form opens only with the key its invitation was issued under.** Both
  reviewers found this. EdgeCase tried every key it held, so someone who could
  write to the server's database could have moved a new link to an old key
  without the post-quantum half, unnoticed.
- **What is imported is what was reviewed.** Import fetches the forms again; if
  they differ from the ones on the screen, nothing is imported.
- **Attachments, saved statements and imported forms are encrypted before they
  are written to disk.** They were written readable and encrypted a moment
  later, which can leave the readable copy in the disk's free space.
- Old AirLock keys are deleted once nothing can need them.
- A client's name could run as script on Manage Links, and one with an
  apostrophe (D'Arcy) broke its Delete button.
- The AirLock admin key no longer follows a redirect to another address; an
  impossible date from the server no longer crashes the review; a name made of
  invisible characters is not a name; a form post can't avoid the CSRF check by
  mentioning JSON in its type.

Tests: `tests/test_airlock_security_review.py`.

### 2026-12-28 — Outside review, part 5: AirLock (functional half, by ChatGPT)

Thirteen findings, all reproduced here and all fixed. ChatGPT declined the
security half; that review is separate. Changes to the server itself are in
the AirLock repository.

- **Replacing or closing an invitation no longer deletes forms that had
  already arrived.** If the client finished and EdgeCase hadn't checked since,
  a new invitation closed the old one, and the next check deleted its forms
  unseen. EdgeCase now looks on the server first, and won't replace an expired
  invitation if it can't.
- **Names print whatever alphabet they are in, on every PDF.** The PDFs' font
  has only Western European letters, so Wałęsa, Đặng or 林美玲 came out as
  black boxes, on signed consents too. DejaVu Sans is bundled
  (`pdf/fonts/`, 740 KB); Chinese, Japanese and Korean use a font from the
  computer (`pdf/unicode_fonts.py`). Copies already filed are not redone.
- A long intake answer with many lines could not be imported at all: it was
  taller than a page.
- Each PDF shows when that form arrived, not when the later of the two did.
- "Please don't text me" clears a preference for text messages on file. The
  review screen says so.
- Consent wording too long for the client's browser to send back is refused
  when it is saved, with the length that fits.
- Rejecting the second guardian's name no longer leaves a blank second
  guardian. A failed write no longer leaves a partial file behind.

Tests: `tests/test_airlock_outside_review.py`.

### 2026-12-28 — Outside review, part 4: billing (by ChatGPT, running the code)

Fourteen defects and one design question, reported against `3e4bafc`. Five
were already fixed by the first pass below; the rest are fixed here, the
design question included.

- **A guardian's statement keeps the split it was made with.** Its PDF read
  the split from the profile as it was now, so changing 60/40 to 20/80
  changed what an existing statement asked for, but not what EdgeCase
  expected. Each guardian's share of every line is saved when the statement
  is generated (new column `statement_portions.line_shares`). Statements made
  earlier don't have it and still follow the profile.
- **Going from two guardians to one** no longer leaves an item's old split on
  the PDF, which asked for $30 of a $100 bill.
- **A guardian with a 0% share no longer blocks a billing-error correction.**
  The sessions stayed on the cancelled statement and were never billed again.
- **Reversing a payment leaves a written-off statement written off.** It
  reopened the statement for the full amount.
- **Tax is rounded properly in the forms:** $100.50 plus 13% is $113.57, not
  $113.56. Only fees with tax were affected.
- Ticking Consultation on an existing session before the page had finished
  loading saved it as free.
- Year-to-date and month-to-date figures on the Ledger page leave out entries
  dated ahead.
- Old items and absences with a base price and no total print the amount they
  are billed at, not $0.
- Guardians' base and tax columns add up to the cent, an equal credit cancels
  a charge for both, and a guardian's payment carries the tax on that
  guardian's own statement.
- Bad Debt entries booked by earlier versions are not shown as refunds on a
  client's Payment Record.

Each guardian's share is now worked out in one place, `payer_lines()` in
`core/billing.py`; the statement and its PDF each had their own version.

Tests: `tests/test_outside_review_billing_2.py`, the reviewer's 36 plus ours.

### 2026-12-28 — Installing from source works again

- **Following the README gave an app that would not start:** Flask-WTF was
  missing from `pyproject.toml`. `requests` was missing from the AI extra.
  A new test checks every import against the declared dependencies.
- The README no longer asks for SQLCipher headers, which the ready-made
  database package doesn't need, and says how to update.
- One AirLock test handed Node more text than Linux allows on a command line.
  It uses stdin now. The app was not affected.

### 2026-12-28 — Uncollectible write-offs no longer book a Bad Debt expense

- EdgeCase counts income when a client pays, so an unpaid fee was never in it.
  The expense took the same money off a second time and made net income too
  low. The write-off, its reason and the note in the client's file stay.
- **Expenses already booked are left alone.** Look for "Bad Debt" in the
  ledger before using a report for taxes.

### 2026-12-28 — Outside review, part 4: billing (first pass, by Gemini)

Read, not run, by Gemini: ten claims. Each was tried here before anything
changed. Six are defects and are fixed, two cannot happen through the forms,
one was wrong, and one (Bad Debt) was Richard's to decide; see above. The table is in
`docs/Outside_Review_2026-12.md`.

- **Writing a statement off as a billing error no longer loses what was paid
  on it.** A part payment, or credit already applied, stayed on the cancelled
  statement, and the corrected one charged the full amount again. It goes
  back to the client's credit now, and the next statement uses it. **If you
  have ever used "Billing Error" on a statement that had money on it, check
  that client's balance.**
- **A credit item with tax on it reduces the tax.** The statement recorded
  too much tax, and its PDF totalled more than the client owed: $63.00 for
  $56.50. Items without tax were always right.
- **Tax collected adds up to the statement's tax exactly**, however many
  payments or guardians it takes. It could be a cent out.
- A statement can be sent only once; a second click or an old page filed a
  second permanent "Statement Sent" entry.
- Find Unbilled adds up in cents, with the same fee rule as the statement.

Tests: `tests/test_outside_review_billing.py`.

### 2026-12-28 — Session form: a wrong "Source: Client Type" label

- The fee section said its fee came from the client type until a format was
  picked, and always on a saved session. Client types have had no fees since
  before 1.0. It is blank now until EdgeCase fills a fee in.
- `tools/gen_site_reference.py` writes the redesigned website's reference
  pages, and includes columns added after a table was first created.

### 2026-12-28 — Client export: files on Items were missing

Found while checking the website's documentation against the app. Neither
outside nor inside reviews had noticed.

- **Files attached to an Item (a letter, a report, a receipt) are now in the
  client export**, and in its count. They were left out without a word, so a
  file transferred to another practitioner was incomplete. If you have sent
  an export for a client with files on Items, check whether they were needed.
- Guardians' addresses are in the profile section.
- The two near-identical copies of the attachment code became one, used by
  every entry type that takes files. Items were missed because they had
  neither copy.

Tests: `tests/test_outside_review_privacy.py`.

### 2026-12-28 — AirLock forms get post-quantum encryption

Built from `docs/AirLock_PQ_Plan.md`, with the matching change in the AirLock
server. **Update the AirLock server before EdgeCase.**

- **Intake and consent forms are encrypted to a hybrid key**, P-256 and
  ML-KEM-768 together. Someone who copies an encrypted form today cannot
  open it later by breaking P-256 with a quantum computer.
- **Links already sent keep working.** They stay on the older key, which
  EdgeCase keeps. The next invitation makes the new key by itself.
- **An AirLock server that hasn't been updated is named as the problem.**
  EdgeCase says the server needs updating and creates no invitation.
- How EdgeCase encrypts its own database, attachments and backups does not
  change; that was never at risk in this way.

Tests: both kinds of key throughout `tests/test_airlock.py`; the form page's
own code, a hundred fresh keys between the two ML-KEM libraries, and an old
link beside a new one in Chromium in
`tests/test_airlock_server_integration.py`.

### 2026-12-28 — Outside review, part 3: privacy

Two defects (`docs/Outside_Review_2026-12.md`), both reproduced and fixed.

- **No dollar amounts on an attendance report with fees turned off.** With
  payment status on, a line under the table still gave the statement's
  billed, paid and owing amounts. It now appears only when fees are
  included; the Paid/Owing labels stay.
- **The export page names every file that goes into the PDF.** It used to
  count only files on Uploads and miss those on Communications, where
  EdgeCase files copies of statements. The count and the PDF now use the
  same selection (`select_entries`). Files that can't be put in the PDF are
  marked, and the summary disappears when the choices change.
- **Each guardian's statement has its own filename**, with `guardian1` or
  `guardian2` in it. Both used to download under the same name.

Tests: `tests/test_outside_review_privacy.py`.

### 2026-12-28 — Outside review, part 2: editing and locked entries

The same reviewer on editing (`docs/Outside_Review_2026-12.md`): nineteen
defects, eleven of them High, and one design concern. All reproduced with
the reviewer's tests, all fixed. All but one were already in 2.0.4.

**Saving**

- **Every entry form is saved one way, all or nothing** (findings 2, 3, 4):
  `web/blueprints/entries/saving.py` on top of `db.transaction()`. The
  change, its history, the lock and its files go in together. Ledger
  entries and their files too.
- **An older copy of a form cannot undo a newer save** (1), whether it is a
  second window, another device or AI Scribe. The save is refused and what
  was typed is shown, ready to copy.
- **Every changed field is recorded** (13), and **the history keeps the
  complete earlier text**, shown under "Notes before this change" and
  included in client exports. The line made for reading is still shortened.
- **AirLock's import records what it replaced.** Found while fixing the
  above: it named the fields and lost their earlier values.
- A file chosen in the second row is no longer dropped when the first row
  is empty (11).

**Fees**

- **A consultation costs what the form shows** (9). Settings always offered
  a consultation fee, but every consultation was saved as free. **If you
  don't charge for consultations, check that the fee in Settings is 0.**
- **Pro bono is free however it is saved** (10), and its fee fields can't be
  typed in.
- **Guardians' shares must add up to the item's price** (6), checked on
  save and again before a statement is made. **A 0% or $0 share is kept as
  zero** (7, 8). One guardian always pays 100% (16).
- **A payment belongs to the client it was allocated to** (5), not to
  whoever holds that file number now. A number that once belonged to a
  client is never given to another.

**Smaller**

- Opening a saved consultation no longer resets its length (12). A meeting
  link entered on a first profile is saved (14). An empty item note stays
  empty instead of becoming "None" (15). A refused profile save keeps the
  leave-page warning (17). Redacted sessions no longer count (18), and a
  session turned into a consultation loses its number (19).

Tests: `tests/test_outside_review_editing.py`.

### 2026-12-28 — Outside review, part 1: backup and restore

An independent review by ChatGPT of the backup and restore code at
`105e7ff` (`docs/Outside_Review_2026-12.md`): sixteen defects, six of them
High, and one design disagreement. All were reproduced with the reviewer's
own tests and all are fixed. The released 2.0.5 has them too.

**Restoring**

- **Changes are refused while a restore waits for the restart** (finding
  1). Anything saved after "Restore prepared" was in neither the restored
  practice nor the safety backup, so it vanished from every copy. From the
  moment a restore is chosen until EdgeCase restarts or the restore is
  cancelled, nothing can be saved; every page says so, and a refused form
  shows the text that was typed (`web/restore_gate.py`). A save already
  under way is waited for.
- **A restore is all or nothing** (2). The live files are moved aside, not
  deleted, until every restored file is in place, and a journal records
  it. A failure is undone at once and a crash at the next start; the
  restore stays prepared and is tried again, and the login page says so.
  If it cannot be undone, EdgeCase stops and says where the files are.
- **A backup with no database is never offered or restored** (4).
- **Attachments, logo and signature match the backup exactly**, an empty
  set included (8). Backups made before today may lack a logo they should
  have held, so for those an existing logo is kept.
- **Preparing a restore is complete or absent** (9): a full disk leaves no
  partial copy, and a damaged marker no longer stops EdgeCase starting.
- **Reset Database cancels a prepared restore first** (7), which used to
  bring the old practice back.

**Making backups**

- **A chain is checked before it is added to** (3). With a file missing or
  unreadable, the next backup is a full one.
- **An unreadable attachments folder stops the backup** (5) instead of
  being recorded as "these files were deleted".
- **What is hashed is what was zipped** (6): the database is copied while
  no other write can finish, and the zip and hashes are made from that.
- **A folder stamped by another application is refused**, and a folder's
  older backups stay in its catalogue after the local one is lost (10).
- **Each chain has an id of its own** (15), and each backup names the one
  it follows (D1), so a missing link is seen even without the manifest.
  Older backups cannot say, and are still offered with the existing
  warning that their order was worked out from their dates.

**Afterwards**

- **Old backups go only once a newer chain has been read through and
  works** (3). Old safety backups are pruned even when there is just one
  chain, but not while a restore is waiting or unopened (16).
- **Back Up Now and the automatic backup share one follow-up step**
  (`follow_up_backup`; 11, 13). A failed post-backup command is owed until
  it succeeds, and is retried at the end of the next session whatever the
  backup frequency. Two problems at once are both reported.
- **Every manifest update is locked** (12), and **looking at a damaged
  backup no longer deletes it** (14).

Found while fixing these: deleting the newest backup left the next one
comparing itself with the deleted one, so what only that backup held was in
none. The next backup is now a full one. (No page offers this today.)

Tests: `tests/test_outside_review_backup.py`, including a restore stopped
dead at each file operation in turn. Existing pruning tests used three-byte
stand-ins for backups and now use real zips.

### 2026-12-27 — EdgeCase checked against the twelve backup rules

Every rule in `docs/Backup_Rules.md` was checked against EdgeCase's own
code, since the next release is the last installer. Nine were met. Three
were not, all low-risk, all fixed:

- **Rule 3 — deleting backups deletes only backups.** Pruning and the
  delete button removed whatever path a manifest entry named. EdgeCase's
  manifest never leaves the machine, so this needed a damaged or
  hand-edited manifest to matter; now nothing is deleted unless it is named
  like an EdgeCase backup (`_remove_backup_file`). A bogus entry is dropped
  from the manifest and the file it named is left alone.
- **Rule 7 — a failure after the backup is reported.** Back Up Now printed
  a pruning failure to the console and told the page nothing. The page now
  shows it, together with a post-backup command failure if both happen.
- **Rule 2 — a manifest found in a backup folder never decides.** A
  sidecar manifest whose entries were not entries (damaged or altered)
  stopped disaster recovery from that folder with "Could not read that
  folder", although the backups beside it were intact. Recovery now falls
  back to reading the zip files, as it already did for a manifest that
  was not valid JSON.

Where each rule is pinned: 1 and 9 `test_restore_path_safety.py`; 2, 3, 4,
5 (settings) and 7 `test_backup_rules.py` (18 tests, 13 red against the old
code); 5 and 8 `test_backup_retention.py`; 6 `test_post_backup_command.py`;
10 the broken-chain tests in `test_edgecase.py`; 11
`test_backup_verify_v2.py`; 12 `test_review_backup_and_reset.py`.

One thing noticed and left alone: finishing a restore copies any file in
the backup's `assets/` folder whose name starts `logo.` or `signature.`,
whatever its extension. It lands only in `assets/` and nothing runs it.

### 2026-12-27 — Rules every backup system must obey

Docs only. `docs/Backup_Rules.md`: twelve rules for the backup systems of
EdgeCase, MailRepo, Hermanubis, Libram and Daybook, drawn from this
month's faults (pruning that one path skipped, a post-backup failure
reported as completed, a backup's file list deleting outside the restore,
and a manifest adopted unchecked in Libram, fixed there the same day). The
five apps' backup code has drifted too far to share as a library; the
decision for now is to check the same rule in all five whenever one is
fixed.

### 2026-12-27 — Security: a backup's file list could delete files outside the restore

**Restoring from an altered backup could delete any file the user can
delete.** Each incremental backup carries a list of files deleted since
the previous one. Staging a restore joined every listed path to the
staging folder and deleted it, with no check: an absolute path, or one
climbing out with `..`, reached anywhere on the machine. Reproduced
against the old code: one altered incremental deleted a file outside the
install and the live database. It needs someone able to write to the
backup folder (a cloud account, for instance) and then a restore from
that backup; backups carry no integrity protection, so the list is only
as trustworthy as the folder.

Found while comparing EdgeCase's backup code with MailRepo's and
Hermanubis's for the shared-library survey: MailRepo closed this in its
September 2026 security review and Hermanubis checks it. EdgeCase never
got the fix, and the 2026-11-11 review here missed it.

- Every backup in the chain has its list checked before anything is
  touched (`_checked_deleted_files`). A list that is not a plain list of
  relative paths inside the backup refuses the restore with
  `UnsafeBackupError`: no safety backup is made, nothing is staged, no
  restore is left pending, and the message names the file and says to
  choose another restore point.
- Only files are removed from staging, never folders.
- Recovering from a folder: a file name in that folder's own manifest is
  reduced to its name, so the manifest cannot point the restore at a zip
  somewhere else.

What a backup zip *contains* was already safe: Python's extraction strips
absolute and climbing paths, and finishing a restore copies only the
database, the key files, the attachments folder and practice assets.

`tests/test_restore_path_safety.py` (14 tests; 11 red against the old
code, the other three pin that honest backups restore as before).

### 2026-12-26 — Library updates for known security problems

GitHub's vulnerability alerts, switched on today, listed about 135 problems,
nearly all in three libraries: Pillow 12.0.0 → 13.0.0, pypdf 6.6.2 → 7.4.2
and `cryptography` 46.0.3 → 51.0.1. Also Flask 3.1.3, Werkzeug 3.1.9,
requests 2.34.2, Pygments 2.21.1 and pytest 9.2.0. The realistic exposure was
a malicious image or PDF attachment included in an export or report. No
change to how anything is encrypted.

Checked with made-up data: files encrypted under v1 and v3 keying with the
old libraries open with the new ones, the password and recovery key both
unlock, and a client export with image and PDF attachments and a client
report are pixel-identical before and after. Two report tests read the PDF
text by line, which pypdf 7 splits differently; they now read the end of
each row. Pillow is declared in `pyproject.toml`, since `core/airlock_config`
imports it directly.

Still open: `diskcache` (unsafe pickle loading) and one Pillow problem
(ImageMath) have no fixed version. diskcache comes with the AI stack, and
EdgeCase does not use ImageMath.

### 2026-12-23 — Brief for an outside review before the next release

Docs only. `docs/Outside_Review_Brief.md`: scope, ground rules and what
counts as a finding, for a review by a model other than the one that wrote
the code (Richard's idea, for an outside perspective). The next release
carries everything on `main` since 2.0.4, so the review comes first.

### 2026-12-03 — Plan: post-quantum AirLock envelopes

Docs only, nothing built. `docs/AirLock_PQ_Plan.md`: envelope v2 combines
the existing P-256 exchange with ML-KEM-768 so submissions waiting on
Sentinel resist "harvest now, decrypt later". Transit is already
post-quantum (Sentinel negotiates `X25519MLKEM768`), and submissions live
at most 30 days on the server, so this is not urgent. Needs `cryptography`
46.0.3 → 51.0.0 (ML-KEM verified working from the stock wheel) and a
vendored `noble-post-quantum` on the form page. Cutover follows the
existing key rotation, so there's no flag day.

### 2026-11-29 — Automatic backups prune old backups

**The retention setting was applied only by Back Up Now.** Found when
Richard asked whether pruning was working: the automatic backup at logout,
timeout and exit — how nearly every backup is made — never called the
pruning, so with any setting but "Forever" old backups were kept
indefinitely. Production held 456 backup files in an unbroken run of weekly
chains from 2026-03-11. The same fault was found and fixed in MailRepo's
November review (its finding 17) and was not carried over; the November 11
review here read this code and missed it.

- Both paths that make a backup now call one function,
  `utils.backup.prune_after_backup`, straight after a new backup.
- A pruning failure never fails the backup or stops the post-backup
  command; it is kept and shown at the next login.
- The pruning rules are unchanged, and had no tests until now: a chain goes
  only when every backup in it is older than the period, the newest chain
  is always kept, each file is deleted from the folder it was written to,
  old safety backups go too, and a file the manifest does not list is never
  touched.

`tests/test_backup_retention.py` (16 tests; the two that pin the bug are
red against the old code).

**Not cleaned up:** three backup files the manifest does not list
(`incr_2026-01-12_133454.zip` and `incr_2026-09-04_103827.zip` in the
backup folder, `full_2025-12-30_105307.zip` in `backups/`). Pruning goes by
the manifest, so these stay until removed by hand.

### 2026-11-28 — A failed post-backup command says so, and is tried again

**"Post-backup command completed" was printed after the command had
failed.** Reported from production: the server was stopped with Ctrl+C
while the post-backup rsync to the home server was still running; rsync
printed "error … (code 255)" and the next line said the command had
completed. (That day's copy had in fact arrived — checked against the local
backup byte for byte — but only because the interrupt landed after the
data was across.) The command's exit status was never looked at, on the
logout path or on Back Up Now, so an off-site copy that really failed
passed unnoticed; the desktop app has no console to read at all.

- The result is checked (`utils.backup.run_post_backup_command`): a non-zero
  exit, a timeout, a signal or a command that cannot start is a failure,
  and the console says `Post-backup command FAILED (exit code 255)`.
- A failure is kept and shown at the next login, like a failed automatic
  backup. Back Up Now reports it on the page.
- The command is run again at the end of the next session even when there
  is nothing new to back up, since whatever it does is still owed; a
  success clears the warning. Removing the command drops the retry.

`tests/test_post_backup_command.py` (12 tests; the four that pin the bug are
red against the old code).

### 2026-11-21 — AI Scribe: long notes go through in sections

**A long session note came back cut off mid-sentence ("Result Is
Incomplete").** Reported from production. The model's working room on a
16 GB Mac is 4096 tokens, and it has to hold the instructions, the note and
the rewritten note together — about 1,400 words of note for Proofread, less
for Write Up and Expand. The message itself dates from the November 11
review; before it, the same note would have lost its ending silently.

A note that does not fit is now split at paragraph breaks into sections of
similar size, each section goes through with the unchanged prompts, and the
results are streamed back joined by the note's own breaks. If a paragraph is
itself too long it is divided at line breaks, then sentences. A note that
fits goes through in one pass exactly as before. If a section is still cut
short, the Scribe stops there and says so rather than carrying on and
burying the gap mid-note. One-pass limits on a 16 GB machine, measured with
the real tokenizer: Proofread ~1,400 words, Write Up ~1,100, Expand ~850,
Condense ~1,500.

Doubling the model's context instead was tried and dropped: see
Architecture Decisions. New: `ai/sections.py`, `context_size()` and
`count_tokens()` in `ai/assistant.py`. `tests/test_scribe_sections.py` (12
tests, stand-in model; the route tests red against the old route).

**Not yet tried on the real model:** how Write Up and Expand read across a
section seam (the model sees one section at a time).

### 2026-11-16 — Stat cards no longer jump into place on the main view

**Returning to the main view, the stat cards showed in their default order
and then jumped to the user's order.** The dragged order is kept in the
browser's localStorage and was applied by `main_view.js` once the whole page
and all its scripts had loaded — and, on the main view, only after the
time-format request had come back — so the default order was painted first.
The order is now applied by a small inline script directly after the cards
(`components/_card_order.html`), while the page is still being parsed, on
both the main view and the Ledger. A saved order that cannot be read now
leaves the default order instead of stopping the rest of the page's start-up.
Dragging and saving are unchanged, and existing saved orders carry over.

Regression test `tests/test_card_order_first_paint.py` (browser): with every
external script withheld, the cards are still in the saved order. Red against
the old code on both pages.

### 2026-11-11 — AirLock review: form page, phone numbers, forms gone from the server

A review of the AirLock server (`edgecase-airlock`) and its form page ahead
of the next client. No security findings; the fixes are about a client
getting stuck. Server side: edgecase-airlock `70dcc1d`, deployed.

**A form sent again after a lost reply was told the link was dead.** If a
form reached the server but the reply did not reach the phone, the retry
answered "This link is no longer active… contact your therapist" and
disabled Send, although the form was stored. The server now answers a
resend with what is left to do, and the page moves on. A finished link that
is reopened says the forms were received. Both only after the PIN.

**Only spaces counted as an answer.** A first name, last name, guardian
name or typed signature of spaces passed the page and was sent; import then
refused it, with the link already used. The page now refuses it.

**A second guardian added and then removed could block Send silently.**
Something invalid typed in the second guardian's fields stayed in force
after the box was unticked. Hidden fields are now switched off.

**Phone numbers up to 15 digits** (was 12), the longest there is, on the
AirLock page, AirLock import (`PHONE_MAX_DIGITS`), the Client Profile and
the practice's number in Settings. A German or Chinese mobile is 13.

**The Client Profile rewrote phone numbers it did not understand.**
`formatPhoneNumber()` in `web/static/js/profile.js` runs on every phone
field when the Profile opens. It kept digits only, so a number imported
with an extension ("(613) 555-0100 x12") became "613555010012", and a
leading + was dropped; saving the Profile then stored that. Extensions and
the + are now kept, and an extension can be typed. Found while raising the
limit. tests/test_profile_phone_format.py (node).

**An invitation whose forms had left the server could not be cleared.** The
server deletes forms not imported within 30 days. The invitation stayed
under "Ready to review", where Review answered only "nothing ready to
review". Review now opens, says the forms are gone, and offers Discard.

Tests: five browser tests in tests/test_airlock_server_integration.py,
tests/test_airlock_routes.py, tests/test_airlock_import.py; each shown red
first.

### 2026-11-11 — Client file: the New menu stays on screen

The New menu in a client file opened above its button whenever it did not
fit below, even when there was no room above either, so its top items could
be cut off (a short file in a short window was enough). It now does what
the main view's menus do and moves the page: it opens below if it fits,
above if only that fits, and otherwise scrolls just far enough to show the
whole menu: up when the page can scroll up that far, down when it cannot.
`keepDropdownOnScreen()` in `web/static/js/client_file.js`;
tests/test_client_file_dropdown.py runs it under node (skipped where node
is not installed).

### 2026-11-11 — 2.0.5: desktop app could not open or download files

**View PDF, Download attachment and every other file open in the desktop
app returned the login page instead of the file.** `desktop.py` fetches
files for the system viewer and the Downloads folder with a plain Python
request, which has no session cookie; since sessions became per-client
(2026-06-09) that request has been redirected to login, and the login
page's HTML was what got saved or opened. Every desktop build from 2.0.0
to 2.0.4 is affected. Running EdgeCase in a browser was never affected.

The shell now authorises each fetch with a ticket it mints in-process:
single-use, 30 seconds, GET-only, loopback-only (`web/session_state.py`).
Redirects are no longer followed. `requests` is now declared in the Mac
packaging manifest. Confirmed against real servers on scratch data: the
2.0.4 code returns the login page for both fetches, this returns the PDF.
tests/test_desktop_ticket.py.

**The Mac build now requires macOS 27** (2.0.4 ran on 26). A bundle's
real minimum is whatever the build Mac's Python was compiled for, and the
build Mac is on 27. `setup_app.py` now declares that figure instead of a
hard-coded 10.15, and `packaging/check_macos_floor.sh` measures the built
app against it, so the label is honest. The Linux package is unaffected.

**The Mac bundle no longer includes the build machine's `assets/` folder.**
`setup_app.py` listed it as a resource, and the installed app never reads
a bundled copy. 2.0.5 is built from a clean checkout, `assets` is no longer
a resource, and a test keeps practice-data directories out of the manifest.

This release carries only these fixes. The rest of the 2026-11-11 code
review, and the Wait List, follow in 2.0.6 once they have been lived with.

Released 2026-11-11 from branch `hotfix-2.0.5` (tag `v2.0.5`). The same
fixes are on `main` as part of the review fixes below, which are not yet
released.

### 2026-11-11 — Code review fixes

A full read-through of the codebase (findings list: project doc
`claude/Code_Review_2026-11-11.md`). Each fix below has a regression test
shown red against the previous code.

- **Unfinished writes no longer leak into the next request.** Each worker
  thread reuses one database connection, so a handler that failed between
  its first write and its commit left those writes pending, and the next
  request on that thread committed them (reproduced: a mark-sent that
  failed copying the PDF left an orphan "Statement Generated" entry that
  an unrelated settings save then committed). `web/app.py` now rolls back
  any transaction still open when a request ends. A full-suite run with
  the net logging showed no route that relied on the old behaviour.
  tests/test_request_rollback.py.

- **Session rules** (new `web/session_state.py`). Three holes, one
  design. (1) `/api/keepalive` never checked expiry, so one call revived a
  session that had been idle for hours, with no password; it now refuses
  an expired session. (2) `GET /logout` needed no cookie, so any request
  at all (another device in LAN mode, a link on a web page) closed the
  database on whoever was working; logout now locks the practice only for
  a session that is actually logged in. (3) A stale cookie on a second
  device hit the timeout branch and closed the database under the active
  one. Each unlock from a locked state now mints an epoch carried in the
  cookie, so a cookie from an earlier unlock is simply not logged in; and
  when a session times out while another is in active use, only the idle
  one is ended. A second login while unlocked joins the current epoch, so
  two devices still work side by side. tests/test_session_rules.py (four
  red before).

- **A locked session can no longer be rewritten without an amendment
  entry.** The edit route skipped the edit history whenever the form
  posted Save Draft or AI Scribe — buttons the form hides once an entry is
  locked, but a stale tab still has. On a locked entry the flag is now
  ignored and the save is logged like any other amendment.
- **Edit-history values are escaped when shown.** Descriptions render
  with `|safe` so the diff markup works, but most of a description is
  plain values written straight in ("Emergency Contact: old → new"), and
  those reached the page as live HTML — including values typed into an
  AirLock intake form by someone outside the practice. One sanitizer
  (`core.db.edit_history.sanitize_history_html`) now escapes everything
  except the generated `<del>`/`<strong>` tags, at render time, so history
  already stored is covered too. The client export PDF uses the same
  function.
- **Redaction removes the edit history and attached files** as well as
  the content. The history held word-level diffs of the text being
  removed, and attachments on the entry were left in place. The
  confirmation dialog says so.
  tests/test_review_records_integrity.py (five red before).

- **The logo and signature now travel with the practice.** Uploads are
  stored as `<32 hex>.<ext>`, but backup, restore, the encryption upgrade
  and key rotation each still matched only the old fixed names (`logo.*`,
  `signature.*`). Every logo and signature uploaded since the rename was
  therefore absent from backups, and was never re-encrypted by an upgrade
  — on a migrated install they stayed Fernet blobs keyed to the password
  itself, readable only until the master password next changed, at which
  point statements would have printed without them (the PDF code swallows
  the decrypt error). One rule, `core.config.is_practice_asset`, now
  serves all four. At login, any logo/signature still in the old format is
  re-encrypted under the current file key
  (`core.encryption.upgrade_legacy_file`); one the current password no
  longer opens is reported and left alone. A new upload also removes the
  file it replaces. tests/test_practice_assets.py (four red before).

- **Desktop app: View PDF and Download attachment fetch the file again.**
  `desktop.py` fetches files for the system viewer and the Downloads
  folder with a plain Python request, which has no session cookie. Since
  sessions became per-client (2026-06-09) that request was redirected to
  the login page, and the login page's HTML was what got saved or opened.
  The shell now authorises each fetch with a ticket it mints in-process:
  single-use, 30 seconds, GET-only, loopback-only. Redirects are no longer
  followed. Request-level tests only (tests/test_desktop_ticket.py) —
  **needs a click-through in the packaged app before the next release.**
- **A failed automatic backup is no longer silent.** The backup that runs
  at logout, timeout and window close only printed its error, and the
  "Automatic Backup Failed" modal on the home page was never fed by
  anything. The failure is now kept in the manifest and shown once at each
  login until a backup succeeds.
- **A new backup folder starts with a full backup.** After switching
  folders the new one received only incrementals until the next weekly
  full, and could not be restored from on its own.
- **Reset Database removes the key files.** `.keyinfo`, `.salt`,
  `.secret_key` and the rest of the crypto state were left behind, so
  setting up again with a different password failed ("Invalid master
  password") and the old password and recovery key still worked. Reset
  also releases the database handle. tests/test_review_backup_and_reset.py
  (four red before).

- **`requests` is declared in the Mac packaging manifest.** `desktop.py`
  and the AI model download import it inside functions, and nothing in the
  suite had imported it, so the manifest test never noticed it was
  missing from `setup_app.py`. The new desktop test surfaced it (and
  briefly left `main` red in d435c3c — the gate was chained with `;`
  instead of `&&`).

- **Write-off is guarded.** A portion can be written off only while it is
  open; a second click used to succeed and, for "uncollectible", book a
  second Bad Debt expense. A "billing error" write-off now unlinks only
  the session/absence/item lines (it was also clearing the link on payment
  entries), and on a guardian split only once every portion of the
  statement has been written off as a billing error — otherwise the same
  sessions could be re-billed while the other guardian's share was still
  being collected.
- **Retention counts years as calendar years.** The type form stores N
  years as N × 365 days, which falls short by the leap days: "10 years"
  from 2016-11-11 came due on 2026-11-09. A whole number of 365-day years
  is now applied as calendar years (Feb 29 rolls forward to Mar 1); other
  periods are still a plain count of days.
- **Home page.** "Sessions this month" loaded every session row in the
  practice, notes included, on every visit (about a second at 12,000
  sessions), and a single undated session made the page return a 500. It
  is one COUNT now, and the unbilled total is one query instead of one per
  client.
- **Inactive clients appear in Find Unbilled** (decided 2026-11-11),
  marked "Inactive". They were filtered out, so the last sessions of a
  client made Inactive before billing never surfaced there or in the
  "earlier unbilled" notice, while the client file went on showing the
  amount. tests/test_review_billing_and_retention.py (nine red before).

- **Smaller fixes** (tests/test_review_small_fixes.py, ten red before):
  - A Profile save with no date of birth no longer logs "Date of Birth:
    None → None" every time.
  - A blank consultation duration in Settings no longer makes the schedule
    page return a 500 for every client.
  - Renaming a client type to a name already in use shows the "already
    exists" message instead of a 500; a blank retention value is 0.
  - Item edits round fee and guardian amounts to cents, as creation does.
  - **Uploads lock on save** like every other entry type (decided
    2026-11-11), so later edits are recorded. An upload from before this
    locks at its next save.
  - The allocation backfill no longer prints a "skipped" line at every
    launch for payments whose statement went with a disposed client.
  - Cached keys (and the password strings they were filed under) are
    dropped when the practice is locked: logout, timeout, window close.
  - Ledger entry delete and payment reversal remove attachment files only
    after the database commit.
  - A disposed client's file number is not reissued; the ledger still
    carries their payments under it.
  - `.ics` notes no longer carry a bare carriage return per line.
  - A client export with an impossible date is refused instead of silently
    dropping the date limit.

- **Tax on overpayments is counted.** Money that arrives as credit settles
  nothing yet and so carries no tax on its ledger entry; when a later
  statement consumes the credit the tax goes on the allocation row, and
  the recorded ledger entry is — deliberately — never rewritten. The
  ledger totals, the report preview and the report PDF summed only ledger
  entries, so tax collected was short by that share ($13 reported against
  $26 collected in the reproduction). They now add
  `get_credit_tax_applied()`: the entry stays as recorded and the tax is
  counted in the period the credit was applied.
  tests/test_review_credit_tax.py.

- **No browser dialogs.** Sixty `alert()` calls and two `confirm()`s had
  crept in against the standing rule. `shared_utils.js` now provides
  `showMessage()`, `confirmDialog()` and `confirmSubmit()`, which build a
  modal in the app's own style on demand (text via `textContent`), and
  every call site uses them. Where a redirect followed an alert (the
  password-change page) it now waits for the message to be dismissed.
  tests/test_no_browser_dialogs.py sweeps the JavaScript and templates so
  they stay out.
- **AI Scribe says when a result is cut short.** If the model stops
  because it ran out of tokens or context rather than because it
  finished, the stream's final event carries `truncated` and the page
  says so; a proofread of a long note used to come back looking as though
  the model had deleted its ending. tests/test_review_scribe_truncation.py.

- **The currency symbol follows Settings.** "$" was hard-coded in the
  statements page script, the profile fee display, the report preview,
  the fee lines of the edit history and the write-off note. Pages now get
  `window.CURRENCY_SYMBOL` from the practice's currency, and edit-history
  amounts go through `money_text()`. A dollar practice reads exactly as
  before. tests/test_review_currency_symbol.py.

- **Found while finishing the audit:**
  - The statement PDF split a credit line (a negative item) between two
    guardians with a bare `min()`, handing guardian 1 the whole credit, so
    the PDF's lines disagreed with the portion being billed. It now uses
    the same sign-aware clamp as `core.billing.split_guardian_amounts`.
  - Adding a member to an existing link group prefilled their fee as 0:
    the script read fee fields off the client type, which stopped carrying
    fees long ago. It uses the member's Profile fee, as the Add form does.
  - Two unescaped values in the backup folder picker (a folder path in a
    `title`, an error message).

- **The Mac bundle no longer includes the working copy's `assets/`
  folder.** `setup_app.py` listed it as a resource; the installed app
  never reads a bundled copy.
  Found while building the 2.0.5 hotfix, which is built from a clean
  worktree of its tag; the same fix is on the `hotfix-2.0.5` branch.

### 2026-11-11 — Wait List

First inquiry that may have to wait for an opening. A waitlisted person
has consented, so they have a client file; they are not being seen, so
the file is Inactive and retention runs as for any other Inactive file.
The wait list is therefore a flag on an Inactive client, not a third
client type — the retention sweep is keyed to the Inactive type and a
"Waiting" type would have sat outside it. The main-view filters stay
about type; the list gets its own page.

- **Profile:** an "On wait list" checkbox, rendered only when the client
  is Inactive, and a short note field that appears when it is ticked.
- **Storage:** `clients.waitlisted_at` (the date ticked — flag and queue
  position in one) and `clients.waitlist_note`. The date is stamped once,
  so editing the note keeps the place in line. Both are cleared whenever
  the type leaves Inactive, enforced in `update_client` so no route can
  leave a hidden tick on an Active file.
- **Manage → Wait List** (just above Deleted): name (links to the file),
  date added, time waiting, phone/email, note; longest-waiting first.
  Remove asks for confirmation in an in-app modal, since re-adding stamps
  a new date. Removal leaves the file Inactive.
- Adding, removing and note changes are recorded in the Profile's edit
  history.

Deliberately left out: the checkbox on Add Client (the file is created at
first contact, consent to wait comes later), manual reordering, and
review reminders (the list is consulted when a slot opens).

The extra Manage item pushed Logout off the bottom of a default-height
window, so opening any main-view dropdown that overruns the window now
scrolls the page just far enough to show all of it.

13 tests in tests/test_wait_list.py; the three guard tests (type change
clears the list, via the data layer and via the route; a Profile post
without the section changes nothing) red with the guards removed.

### 2026-10-28 — Statements: longer osascript timeout; Automation denial explained

A statement email failed with "AppleScript timed out" and a macOS notice
that EdgeCase was blocked from sending; the mailto fallback ran as
designed (draft + downloaded PDF). Cause was Mail.app itself not answering
Apple events (it crashed shortly after; a bare `osascript` from the
terminal hung the same way) — not permissions, which were intact. Two
hardening changes came out of the investigation: the osascript timeout is
60 seconds instead of 10, so a slow Mail launch or a first-run Automation
prompt (which is attached to the osascript process and dies with it) is
not cut off; and osascript's -1743 ("Not authorized to send Apple events")
is translated into instructions naming the System Settings pane rather
than shown raw. Test for the translation in
tests/test_statements_lifecycle.py.

### 2026-10-24 — Statements: View-only generation no longer logs a "To Client / Email"

Generating a statement with View (not Email) auto-creates a Communication
entry recording that the statement exists. It was labelled To Client /
Email — a claim about a delivery that never happened. It is now Internal
Note / Administrative, the same labels the payment path uses for its own
auto-created entries. The Email path is unchanged. How the statement
actually reaches the client (printed in session, mailed) remains a
separate, manually created Communication, as before. Two tests in
tests/test_statements_lifecycle.py pin both paths; the View-mode test red
on the previous code.

### 2026-10-20 — AirLock on Sentinel: monitoring, boot race, README

Monitoring: a Homepage tile ("AirLock", status dot on the client page
`/i`, which AirLock serves itself) and two Uptime Kuma monitors (the client
page by keyword, with certificate-expiry notification; the admin API
accepting 401). Both checked from inside their containers first.

Boot race: at the 2026-10-16 reboot the user service started before
tailscaled had brought up the admin address, failed to bind, and recovered
on the automatic restart five seconds later. A user unit cannot order itself
after the system's tailscaled, so `deploy/airlock.service` now waits up to
60 s for the address (`ExecStartPre`; tested on Sentinel both ways: present
passes at once, absent fails after 60 s with a clear log line). README
status brought up to date (in production since 2026-09-30) and its summary
corrected (import fills an existing client file; it never creates one).
edgecase-airlock `a8787af`.

### 2026-10-13 — Statements: "earlier unbilled" note was unstyled

The "N unbilled entries from before this range" note under Find Unbilled
used `.data-loss-notice`, a class styled only inside login.html, so on the
statements page it rendered as plain text. It now uses the shared amber
`.warning-box`, matching the inverted-range notice beside it.
tests/test_css_layout.py checks that every class the note uses is defined
in a stylesheet the page loads; red on the previous code.

Follow-up: the notices (earlier-unbilled, inverted range, search error) sat
flush against the Find Unbilled button. They now render inside the same
`.unbilled-results` wrapper as the results list, so every outcome of Find
Unbilled gets the same divider and spacing.

### 2026-10-13 — Statements: inverted date range is named, not silently empty

Find Unbilled with a To date before the From date answered "No unbilled
sessions found for the selected date range" — a statement about the data
when the problem was the range. The page now checks before asking the
server and shows "The To date (September 30, 2026) is before the From date
(October 1, 2026). Pick a To date on or after the From date." in place of
results. `/statements/find-unbilled` and `/statements/generate` refuse an
inverted range with a 400 naming the problem (same day From/To stays a
valid one-day range). A failed Find Unbilled now shows the server's message
in place of results instead of a generic alert. Tests in
tests/test_statements_lifecycle.py; the two rejection tests red on the
previous code.

### 2026-10-09 — Save Edits needed a second click

Editing a Communication entry's text and clicking "Save Edits" did nothing;
a second click saved. Pressing the button blurs the edited field, whose
`change` event re-ran the dirty-state refresh, which re-assigned the
button's `textContent` — same words, but a new text node. WebKit (the
desktop shell, Safari) only fires `click` if the node pressed is still
there on release, so the click was dropped. Clicking the button's padding
rather than its label worked, which made it look intermittent. The refresh
now writes the label only when it changes. Fixed in both copies of the
pattern: form-guard.js (communication, absence, item, upload, profile) and
session.js (locked-session "Save Changes"). Reproduced and confirmed fixed
in a real WKWebView; tests/test_save_button_first_click.py drives the real
forms in Chromium and pins the invariant WebKit depends on (the pressed
label node survives the blur). Both tests red against the previous code.

### 2026-10-09 — macOS floor: declared honestly, verified at build

`LSMinimumSystemVersion` is only a label. py2app bundles the build Mac's
Homebrew Python, whose extension modules target that Mac's macOS. The 2.0.4
DMG declared 10.15 and the website said 12+, but every lib-dynload module
(and sqlcipher3) needs 26.0, so it would install on older systems and crash
at launch. (Found via MailRepo, which had the same bug.) `setup_app.py` now
declares the build Python's `MACOSX_DEPLOYMENT_TARGET` instead of a
hardcoded value. tests/test_macos_floor.py fails if the declared floor is
below it; it was red against 10.15. The new `packaging/check_macos_floor.sh`
measures the built .app (highest `minos` of any Mach-O) and fails if it
exceeds the declared value. It is wired into Mac_Packaging_Guide step 5 and
Release_Checklist step 4. README and website now say macOS 26+ for 2.0.4;
the README's download links are updated from 1.0.0 to 2.0.4. The shipped
2.0.4 binary is unchanged. Open for 2.0.5: the build Mac is on 27, so an
as-is build needs 27 (see Project Status).

### 2026-09-30 — About shows the exact version

The About box said "v2.0 Strugatsky" through 2.0.1–2.0.4. The version now
lives in one place, `APP_VERSION` / `APP_RELEASE_NAME` in core/config.py,
and the About box shows it ("v2.0.4 Strugatsky"). tests/test_version.py
fails if pyproject.toml or setup_app.py (both Info.plist version keys)
disagree with it. Release_Checklist step 2 updated. Tests red on the
previous commit.

### 2026-09-30 — About: credits

The About box's credits add Claude Opus 5.5 (AirLock build, testing and
deployment) and Fable 5.1 (the AirLock security review): "Coded by Claude
Sonnet 4.5, Opus 4.5–4.8, 5 & 5.5, and Fable 5 & 5.1". Version line
unchanged (v2.0 Strugatsky; AirLock is not yet in a release).

### 2026-09-30 — Dropdown menu icons centred on their labels

The icons in the Manage, new-entry and ledger menus sat slightly below
their text (aligned to the text baseline). `.dropdown-item` is now a flex
row with `align-items: center`. Test (`tests/test_css_layout.py`) red on the
previous commit.

### 2026-09-30 — AirLock invitation page: "Copy as link" removed

First real use: in Apple Mail the pasted link came in Safari's default font
(Safari restyles HTML written to the clipboard), and Paste and Match Style
dropped the link. The invitation page now has a single **Copy** (the plain
address); its tooltip says to select your own words in Mail and press ⌘K.
Test red on the previous commit.

### 2026-09-30 — AirLock admin key field: masked text instead of a password field

Entering the AirLock admin key in Settings made Safari offer to save it as a
password for localhost (Safari ignores `autocomplete="off"` on password
fields). The field is now plain text shown as dots (`.masked-input`,
`-webkit-text-security: disc`, in shared.css), with autocorrect, spellcheck
and password-manager hints off. EdgeCase's own password fields are unchanged.
Test red on the previous commit. **Correction (same day): this did not stop
the prompt; Safari treats a field shown as dots as a password field too.**
Left as is (Richard): the key is entered once per rotation and "Not Now" is
harmless. The certain fix, if ever wanted, is an unmasked text field.

### 2026-09-30 — AirLock admin key: anything that isn't a key is refused, not sent

Pasting the wrong thing into the admin key field (the clipboard still held
the consent text) saved it, and Test connection then crashed with a
UnicodeEncodeError (a curly apostrophe can't go in an HTTP header). Settings
now refuses a key that isn't letters, digits, `-` and `_` (at most 200; the
server's keys are 43), and the client refuses to send a bad key already
saved, as a connection error ("Enter it again in Settings → AirLock") that
every AirLock screen already reports. Tests red on the previous code.

### 2026-09-30 — AirLock security review, part 5: admin bind check, pins, the threat model rewritten (branch `airlock`; server `859046b`..`23d19fb`, not yet deployed)

Server: the admin API's "not on every interface" check compared the setting
with three strings, so `AIRLOCK_ADMIN_HOST=0` (or `0x0`, `::0`) bound it
everywhere; it is now decided on what the setting resolves to, and a public
address is refused as well (`859046b`; Tailscale, LAN and loopback addresses
pass). What flask pulls in is pinned, so a deploy installs the versions the
tests ran (`23d19fb`); pip-audit finds no known vulnerabilities in them. A
guard test checks that the token, its hash and the PIN never reach the log,
tracebacks included (`c7261bb`).

EdgeCase: two guard tests for replay through the real routes (one client's
forms filed under another client's invitation; the intake presented again as
the consent): both fail to open and nothing is imported. They pass on the
old code; the binding was already sound.

`docs/Intake_Service_Plan.md`: the threat model is now the result of the
pass, row by row, with three rows the original lacked (the server controlled
while running, a stolen admin key, altered or planted consent text). "The
one rule" now states its limit: it covers what Sentinel stores, not someone
who controls Sentinel while it runs, since the form page is served from
there. Token length corrected to 128-bit; the rate-limit paragraph describes
what exists.

Swept and sound: hostile markup in every intake field, imported into a minor's
file, then every GET page in the app fetched (88 pages): nothing unescaped.

### 2026-09-30 — AirLock security review, part 4: date of birth is YYYY-MM-DD only; retired keys kept while a submission waits (branch `airlock`)

Import checked the date of birth with `date.fromisoformat`, which also
accepts `19901210` and week dates such as `1990-W50-1`; either would have
been stored in the Profile as typed. The shape is now checked first
(`_ISO_DATE`, ASCII digits only). The page always sends YYYY-MM-DD, so only a
hand-made submission could have done it.

`airlock_prune_retired_keys` dropped a retired key once no open, unexpired
invitation used it, which did not count an invitation whose forms were in
and waiting for review: prune after a key rotation and that submission could
never be opened. 'complete' invitations now keep their key until they are
imported or discarded. Nothing calls the prune yet, so this never happened;
it would have the first time rotation was wired to a button.

Tests: the two date spellings and the waiting submission were red before the
fixes.

### 2026-09-30 — AirLock security review, part 3: nothing in a submission can stop the review screen opening (branch `airlock`)

Two payloads turned the review screen into a 500, which also put Discard out
of reach (the button is on that screen): JSON nested too deep to parse
(Python raises RecursionError, which the `ValueError` handlers missed), and a
surrogate half in a field (`"\ud800"` is valid JSON and a valid Python
string, but cannot be encoded, so rendering the page failed). Now:
`parse_intake`, `parse_consent` and `decrypt_envelope` treat too-deep JSON as
"not valid JSON" / undecryptable; `_clean` strips surrogate halves, the
byte-order mark and U+FFFE/U+FFFF along with the other non-text characters;
and `_open` reports anything unexpected as "The … form could not be read"
(logged with its traceback) instead of raising. The envelope version must be
the integer 1 (`True` and `1.0` compared equal to it).

What the server says about each submission is checked before it is used
(`airlock_client.list_submissions`): id, token hash, form name, key id and
versions must be short plain tokens, and the envelope a string within the
size limit; anything else is "an unreadable reply". A misbehaving server
cannot feed odd strings into the screens.

Tests (red before the fix): both payloads through the real review route, an
arbitrary exception while opening a form, too-deep JSON at each parser, the
half-character stripping, the strict version, and eight malformed
submission records.

### 2026-09-30 — AirLock security review, part 1: the server (edgecase-airlock `3a336a9`..`ae9ea21`, not yet deployed)

The adversarial pass (Project Status, "Before real clients", item 2), run
against a local instance on Apollo; the live server was not touched. Server
findings, each with a test that failed before the fix:

- **The rate limit was one bucket for everyone** (`3a336a9`). Waitress strips
  `X-Forwarded-For` by default, so behind nginx the app saw every client as
  127.0.0.1: 30 junk requests every 10 minutes, with no link, locked all
  clients out of unlocking and submitting. The header now reaches the app
  when `AIRLOCK_TRUST_PROXY=1`. Flask's test client skips waitress, which is
  why the suite never saw it; `tests/test_serve.py` now drives the real
  listeners over sockets (`serve.build_servers`).
- **The recorded "known gap" was the wrong way round.** PIN guesses were
  already limited per link: five wrong PINs, ever, from any address, then
  even the right PIN is refused. Proven through waitress with sixty addresses
  guessing in parallel (`ae9ea21`, a guard test: it passes on the old code).
  No per-link rate limit was built; it would add nothing to the lockout.
- **JSON nested too deep to parse** (`ba92afb`) raised RecursionError, which
  neither Flask's `get_json(silent=True)` nor the envelope check caught: a
  500 and a traceback in the log, from anyone, before the rate limit. Now a
  plain 400; the rate limit runs before the body is read; internal errors
  answer in JSON with no detail; the envelope version must be the integer 1.
- **A key id keeps its first public key** (`d14d3ce`). `PUT /admin/public-key`
  used to replace the key under an existing id, so a stolen admin key could
  have open invitations encrypt to another key and then download the
  results. Re-sending the same key (EdgeCase does before every invitation)
  is still fine; a different key gets 409.
- **The rate limiter never forgot an address** (`8296076`): its clean-up only
  removed entries that were already empty, and nothing emptied them. Now
  swept once a minute and capped at 50,000 addresses (newcomers are refused
  while it is full of live ones). IPv6 clients are limited per /64.

Checked and sound on the server: static-file path tricks (404), no admin
routes on the public app, unknown link and wrong PIN indistinguishable, no
secrets anywhere in the repository's history.

### 2026-09-30 — AirLock security review, part 2: a signed consent must be a text EdgeCase sent (branch `airlock`)

The consent text a client signs travels inside their encrypted form, and
their browser put it there. Import printed whatever it said onto the
letterhead as the signed consent, under the real version number: a client who
rewrote the wording before signing got their wording on file. Two checks now
run when a submission is opened (`airlock_import.consent_version_problem`):
the text must be the one its version names (the version is a hash of the
text, and is fixed by the encryption rather than by the client), and that
version must be one this EdgeCase sent to the server. EdgeCase keeps its own
list for the second check (`airlock_consent_versions` in settings, recorded
by `_push_setup` just before every push), so a text planted on the server by
a stolen admin key, or by the server itself, is refused too. A consent that
fails is still shown on the review screen, so it can be read, with the reason;
Import is not offered. A consent signed before the wording was edited still
imports, as signed.

Tests: altered wording and a planted text are both refused and nothing is
written (red before the fix: both imported); signed-then-edited still
imports. The stand-in server now submits under the versions it holds, as the
real one enforces, and the fixture's consent text is the one the test
payloads carry. The cross-repo end-to-end test's hand-written "browser" was
itself signing a text other than the one the server showed (the new check
caught it); it now signs what it is shown, as the page does. The real
Chromium tests passed unchanged.

### 2026-09-30 — AirLock: one invitation per client; phone numbers tidied and checked (branch `airlock`)

Decided: a client has one invitation at a time (reverses "a new one works
alongside it"). The client file's button follows the invitation: **Send
intake forms** → **Waiting for client** (to the AirLock page) while it is out
→ **Review intake forms** once the forms are in → Send again after import,
discard or revoke. `/airlock/invite/<id>` refuses a second invitation (409)
and its page explains instead of showing the form, linking to the link & PIN
or the review. An expired invitation still gets replaced by the next one.
`db.client_intake_in_progress` replaces `invitation_awaiting_review`.
Intake_Service_Plan decision 2 updated.

Phone numbers on the client page: when the client leaves a phone field, a
North American number is laid out as the Client Profile shows it, "(613)
221-9737" (a leading +1 dropped, an extension kept as " x12"); anything else
is left as typed. A number must have 10–12 digits before any extension (the
Profile's rule); a short one is flagged under the field at once ("Please
enter the full number, including the area code."), marked aria-invalid, and
blocks sending. Import applies the same count (`PHONE_MIN_DIGITS`,
`PHONE_MAX_DIGITS`), and the page/import consistency test checks the page's
`PHONE_DIGITS` against them. Server: edgecase-airlock `a497030`, deployed.

Tests: one-at-a-time, the three client-file states, short/long numbers
refused on import, full numbers accepted, and a browser test for the tidying
and the inline message (all red on the previous commits; the revoke case
already passed and guards the rule).

### 2026-09-30 — AirLock review: Reject, one blank mark, phones by digits; Review button in the client file (branch `airlock`)

From the first look at the review screen. The per-row checkbox is now
labelled **Reject** (it always meant "keep what's on file, not the client's
answer"); its helper sentence is gone and the count reads "N fields differ
from the file". Blanks show "—" on both sides instead of "—" and "(left
blank)". Phone numbers are compared by their digits, ignoring punctuation,
spaces and a leading +1, so an autofilled `+16132219737` against
`6132219737` on file is no change and the file keeps its format; a dropped
extension still counts as a change. The client file's **Send intake forms**
button becomes **Review intake forms** (to that submission's review) while a
submission is in and not yet imported or discarded; it goes back to Send
after either. Docs: Intake_Service_Plan wording. 4 new tests, red on the
previous commit.

Later the same day: rows where the client filled in a field that is empty
on file get a **Reject** box too (the import already honoured it; the screen
lacked the box), replacing the "Added" mark; the "—" under On file shows it
is an addition. Test red on the previous commit; an import test guards the
rejected-addition case.

AirLock server (edgecase-airlock `f1b4089`, deployed): the logo's white
background blends into the light page (`mix-blend-mode: multiply`); in dark
mode, where multiply would blacken it, it sits on a small white tile. The
thank-you page links back to the practice website from Settings ("Return to
lightinextension.ca", `rel="noopener noreferrer"`); only http/https
addresses ever become a link. Links use the page's accent colour. Browser
tests: the link and its address (red before the change); a `javascript:`
website gives no link.

### 2026-09-29 — AirLock: shorter link, Copy as link (branch `airlock`)

Link tokens are now 128-bit (22 characters, was 256-bit / 43), halving the
link; still unguessable, with the PIN and its lockout on top. The server
(edgecase-airlock) accepts both lengths, so links issued earlier keep
working, and its page recognises both. The invitation page gains **Copy as
link**: it puts "Open your forms" as a formatted link and the plain address
on the clipboard together, so a mail program that pastes formatting shows
the words and one that doesn't gets the address (which mail programs make
clickable anyway). Where the window cannot copy formatting, it copies the
address and says so. Plain **Copy** stays, for texting. Checked in Chromium
that both versions land on the clipboard.

Revoke (invitation page) and Discard (review) now confirm in the app's own
modal (`partials/airlock_confirm.html`, built from the shared modal classes
the client-file delete uses) instead of the browser's confirm(); Cancel,
Escape and a click outside close it. AirLock table rows are centred
vertically, so row buttons line up with the text beside them. Tests: no
AirLock template calls confirm/alert/prompt; both pages carry the modal; a
Chromium test drives EdgeCase's real invitation page and styles through
Cancel, Escape and Revoke.

Invitation page: the link's Copy as link / Copy buttons sit on their own row
under the link, left-aligned; the PIN has its own Copy button (it copies the
bare digits; the gaps are letter-spacing).

AirLock page: the Recent list is gone (imported invitations are recorded in
the client's AirLock entry; revoked ones were deliberate). Expired
invitations stay under "Waiting for the client", marked Expired, with a
**Dismiss** button, so a client who never did their forms doesn't silently
drop off; sending that client a new invitation replaces the expired one.
Names link in the app's colour; the two tables share column widths.

AirLock server: optional ntfy ping when a client finishes their forms
(`AIRLOCK_NTFY_URL`, set on Sentinel in `~/.config/airlock/env`; no client
details, normal priority, sent in the background). Client page: the PIN
help no longer says the PIN came separately; a small "Secure client forms"
line above the letterhead; required fields are marked "(required)" instead
of every optional one being marked "(optional)", with a note that one email
or phone is needed; the iOS date field fits the card and stays readable when
Safari autofills it. Browser test for the marks and wording (red on the old
page).

The AirLock page now checks the server for submissions each time it is
opened (the ntfy ping means "open AirLock"); Check for submissions stays for
re-checks. If the server can't be reached the page still opens, with a
notice, showing what was last received. EdgeCase's HEAD link probe does not
trigger a check.
AirLock page's "nothing here" lines use the app's helper-text size and colour
instead of large grey italics.

### 2026-09-29 — AirLock invitations come from the client file; import fills it in (branch `airlock`)

Decided: every client has a file before intake goes out (inquiry → client
file → consult → intake and consent), so there is no standalone "new client"
invitation. This corrects the earlier note that the standalone form would
stay; that was never decided. The client file has a **Send intake forms**
button (shown once AirLock is configured) leading to `/airlock/invite/<id>`:
forms, expiry, and a minor box pre-ticked from the Profile, with a notice if
an invitation is already open. The invitation stores the client's id at
issue. The AirLock page loses its New invitation form; names in its lists
link to the client file. Review shows each answer beside what the file
holds (changed rows highlighted, added rows marked, identical and blank ones
greyed); the client's answer wins unless "Keep on file" is ticked; a blank
answer never erases. Import updates the client's name if changed (file
number untouched), updates the Profile or creates one if the file has none,
records the changed field names (not values) in the Profile's edit history,
keeps an existing guardian payment split, and adds the locked Upload entry
with the PDFs; still all-or-nothing. Client type and file number are gone
from review; the duplicate-name warning and `possible_duplicates` are
removed. An invitation from before this change (no client) shows why it
cannot be imported. Docs: Intake_Service_Plan decision 2 revised,
Route_Reference updated. 13 new tests, all red on the previous commit.

### 2026-09-29 — AirLock intake form mirrors the Client Profile (branch `airlock`)

Decided: the online intake is the client filling in their own Profile, and
nothing else. Removed the per-field show/required/label settings and the five
custom questions (EdgeCase config, bundle, import, review, intake PDF; the
server's bundle validation and page). The form is fixed on both sides in the
Profile's order and wording, adds Text Number ("Which number can I text?"),
and requires only first and last name plus one phone or email (date of birth
and emergency contact optional). Text Number and Preferred Contact offer only
choices the client's own answers support, withdrawing a choice when its
number is cleared; import refuses a mismatch instead of guessing (it used to
set Text Number to Cell whenever the client preferred texting). Review and
PDF labels now come from `airlock_import.INTAKE_FIELDS`. The Forms page is
now **AirLock Consent** (`/airlock/consent`), holding only the consent text;
an existing consent text carries over. Tests: import order and dropdown
values pinned to profile.html; mismatch refusals; a cross-repo test that the
server's field list equals the import's; a Chromium test of the linked
choices through to import (all red on the old code). Playwright installed on
Apollo, so the browser tests now run there. Needs the AirLock server change
deployed alongside; then save the Consent page once to resend the config.
Consent page layout: editor and preview at one fixed height (32rem), each
scrolling on its own; space between the help text and the two panes.

### 2026-09-29 — AirLock live at airlock.lightinextension.ca; first-use fixes (branch `airlock`)

Public hostname, nginx vhost and Let's Encrypt certificate in place; real
admin key generated; EdgeCase Settings → AirLock connected (tested from
Apollo against a copy of the Mac testing fixture). Fixes from first use:
the Forms link showed the "Server Disconnected" overlay because base.html
probes every link with HEAD before navigating and the Forms route treated
HEAD as an empty form submission (400) — HEAD now renders like GET, with a
regression test. Heartbeat monitor hardened: a fetch aborted by page
navigation no longer counts, and the overlay needs two consecutive misses.
Settings: a saved admin key now shows as "✓ Admin key saved" with a Replace
button instead of an empty field (the key stays write-only). Decided:
invitations will be issued from the Client File and import will fill the
existing record (workflow: inquiry → client file → consult → intake and
consent → first appointment); the standalone invitation form stays for the
no-file case. Consent text and field customization stay on the Forms page.

Forms page, worked back from the Client Profile: label boxes capped at 400px
like Settings' inputs (own-question boxes at 600px) instead of spanning the
card; intake fields now in the Profile's order (email before the phones, OK
to leave a message before preferred contact, emergency phone before
relationship), which is also the order the client sees; the two Profile
dropdowns (OK to leave a message, preferred contact) show the fixed answers
the client picks from. Tests pin the order to profile.html and the choice
fields to the import's CHOICES. Server side still to follow: its "How to
reach you" heading is keyed on the cell phone, so email now sits under
"About you" until that moves to email.

### 2026-09-27 — AirLock deployed to Sentinel (hostname pending) (branch `airlock`)

AirLock runs on Sentinel as a systemd user service (like Palestra): public
listener on 127.0.0.1:8093 for nginx, admin listener on the Tailscale address
only (port 8094, verified unreachable from the LAN), data in
`~/.local/share/airlock`. `git push sentinel main` from the AirLock repo
deploys through a post-receive hook (checkout, venv refresh, restart, failure
report). The repo's new `deploy/` holds the unit, the hook, the nginx
template and `setup_nginx.sh` (vhost + Let's Encrypt, with rollback), and the
README gains a Deployment section for self-hosters. The nginx config was
exercised in a container against the live service: only the page, its two
endpoints and static files pass; the admin API, the root and traversal get
404 from nginx; oversized bodies 413; HSTS on; no access log. Pending: DNS
for the public hostname, running the setup script, generating the real admin
key. Plan doc corrected where it no longer matched the build (housekeeping
runs inside the service, not a timer; logging is off for the whole vhost).

### 2026-09-27 — AirLock phase 3: the client form pages, tested in a real browser (branch `airlock`)

The AirLock server now serves the pages a client actually uses (private repo
`rsembera/edgecase-airlock`, `airlock/static/`): enter the PIN, then the
intake form under the practice letterhead and logo (labels, hidden fields,
questions and the minor's guardian section as configured on the Forms page),
then the consent text and signature, then a thank-you. Mobile first, dark
mode, no inline code, nothing stored in the browser; every server string is
inserted as text. The browser encrypts with WebCrypto in `crypto.js`, a
module with no page code so this repo's tests run the file itself.

- The page applies `core/airlock_import`'s email, phone, date and length rules
  before sending, since a form that reaches the server cannot be sent again.
- Consent text is laid out by the same rules as the signed PDF.
- Server fixes found by the new tests: pages and scripts were sent with
  `Cache-Control: no-cache` (Flask's own, which the security-header hook did
  not override) instead of `no-store`, verified red; and pasting a full link
  over a partial one did nothing, because a fragment-only change does not
  reload the page. The CSP now also requires Trusted Types.
- `tests/test_airlock_server_integration.py` gains 5 tests: the page's own
  `crypto.js` in Node produces envelopes `decrypt_envelope` opens, with token
  hash and AAD equal byte for byte and consent layout equal to the PDF's; the
  page's rules are pinned to `airlock_import`'s; and three Chromium runs
  (adult, both forms, imported; minor with two guardians, imported; no link,
  wrong PIN and form-changed refusals), each asserting no console errors.
  Six deliberate mutations of the page code (key derivation, AAD, bullets,
  guardian rule, email rule, an HTML sink) each turned tests red.
- Playwright added to the dev requirements; the packaging-manifest test
  exempts it as test tooling.

### 2026-09-27 — AirLock: end-to-end test against the real server (branch `airlock`)

The AirLock server core now exists (private repo `rsembera/edgecase-airlock`,
94 tests of its own). `tests/test_airlock_server_integration.py` runs EdgeCase
against it over real HTTP, with nothing stubbed: EdgeCase's Test connection
and Create invitation push key, bundle and invitation to the real admin
listener; the test plays the client's browser against the public listener
(unlock, encrypt, submit); EdgeCase then checks, reviews and imports through
its own screens. It also asserts the server's database file contains no
name, email, token or PIN, and that the link is dead after import. Skipped
when the AirLock repo is not checked out alongside. Verified to go red on a
one-character drift in the server's bundle hashing.

### 2026-09-27 — AirLock phase 2, part 4: form customization; phase 2 complete (branch `airlock`)

- `core/airlock_config.py` and the Forms page (`/airlock/forms`, linked from
  the AirLock page): per-field show / required / label for every intake
  field, up to five free-text questions, and the consent text (headings and
  bullets only). First and last name are always asked; at least one contact
  method must be shown and required; a hidden field cannot be required.
- The config bundle pushed to the server carries the practice information
  and logo from Settings (logo decrypted in memory and re-encoded to a
  size-capped PNG; the original file never leaves the Mac, and a
  `logo_filename` pointing outside the assets folder is refused, verified
  red), plus two content-hash versions: `consent_version` changes only with
  the consent wording, `config_version` with anything.
- The bundle and public key are pushed before every invitation and on every
  Forms save (saved locally with a warning if the server is unreachable).
  An invitation that includes consent is refused until consent text exists.
- Tests: 23 new (rules, limits, merge-over-defaults, versions, logo
  re-encoding and refusals, page save/push/offline/invalid, the consent
  guard, push order, escaping). The in-memory AirLock stand-in moved to
  `tests/airlock_fake.py` with an `airlock_server` fixture in conftest.
- Plan and Route Reference updated; phase 2 (the EdgeCase side) is complete.

### 2026-09-27 — AirLock phase 2, part 3: screens and admin-channel client (branch `airlock`)

- `web/blueprints/airlock.py` (12th blueprint, 11 routes): invitations page
  (ready to review / new invitation / waiting / recent), link-and-PIN page,
  review screen (decrypt, validate, duplicate warning; Import or Discard),
  Settings → AirLock (server address, client form address, write-only admin
  key, expiry, test connection, turn off). Dormant until configured: no menu
  item, and every page redirects to Settings. Submissions are never cached;
  import deletes them from the server only after the client file commits,
  and a failed delete heals at the next check.
- `core/airlock_client.py`: the admin API over urllib (no new dependency).
  Invitations go up as token hash + PIN only; a test asserts the server
  never receives a name, email or token. Every failure becomes one
  displayable error.
- Found by the new transport tests: `urllib.parse.quote` leaves `/`
  unescaped, so an ID containing `../` could have redirected an admin
  DELETE to a different route. Now `safe=""`; verified red first.
- Found by the settings tests: an expiry of 0 was silently replaced by the
  default rather than rejected. Fixed.
- Invitations that the server refuses are deleted rather than left
  "issued"; Discard can now close a complete invitation.
- Tests: 27 route tests against an in-memory stand-in server (full flow,
  automatic and manual numbering, collision, cleanup failure and healing,
  tampered and version-mislabelled submissions, invalid submissions, discard,
  hostile text escaped in the review page, unmatched submissions, CSRF token
  on every form) and 21 transport tests against a real local HTTP server.
- Docs: Route Reference gains the AirLock section and corrected counts from
  the live route map (134 routes; several blueprints had outgrown their
  August counts). The plan now records the admin API exactly as EdgeCase
  calls it, for the server to match.

### 2026-09-27 — AirLock phase 2, part 2: validation, import, PDFs; file numbers shared (branch `airlock`)

Still nothing visible in the app; screens come next.

- `core/airlock_import.py`: parses decrypted intake and consent submissions
  as hostile input (known keys only, strings only, control and bidi
  characters stripped, lengths capped, dates and choices checked against the
  Profile's own values), reporting every problem at once. Maps the intake
  onto the Profile exactly as the Profile form stores it (gender in
  `content`, "Cell" is `phone`); up to five custom questions are appended to
  Additional Information; minors get guardian 1 at 100%. Flags possible
  duplicates by name or email.
- `import_client()` is all-or-nothing: PDFs rendered and file number chosen
  before the first write; client, Profile, a locked Upload entry
  ("Intake & consent (AirLock)") with both PDFs attached, and the invitation
  update then go through one cursor and one commit. Any failure rolls back
  and deletes files already written; the invitation stays importable.
  Verified red with the rollback removed.
- `pdf/airlock_records.py`: intake and consent PDFs on the statement
  letterhead. Every submitted string escaped; consent text rendered from a
  safe Markdown subset. Verified red with escaping removed.
- `core/file_numbers.py`: file numbering moved out of the Add Client route
  so AirLock numbers clients identically. The route's behaviour was pinned
  first by `tests/test_file_numbers.py` (nothing tested it before) and the
  same tests pass after the move. Two small tightenings: an empty manual
  number and a collision under an unknown format are now refused.
- Invitations must include the intake form (new clients only: it supplies
  the name). Plan updated: the Profile already had a Gender field, so no
  migration; the consent lives on an Upload entry because the Profile screen
  cannot show attachments.

### 2026-09-27 — AirLock phase 2, part 1: submission crypto, keypair, invitations (branch `airlock`)

First code for AirLock (docs/Intake_Service_Plan.md). Nothing is visible in
the app yet.

- `core/airlock_crypto.py`: ECDH P-256 → HKDF-SHA256 → AES-256-GCM
  envelopes, associated data binding invitation, form, config version and
  consent version; token, token-hash and PIN generation; a test-side mirror
  of the browser's encryption. No new dependency (`cryptography` only).
- `core/db/airlock.py` and table 16, `intake_invitations`: issue, list,
  revoke, form progress, mark imported. Expiry is computed from
  `expires_at`, not swept. Keypair stored in `settings`; rotation retires
  the old key and keeps it until no open invitation needs it.
- Retention disposal now deletes a client's invitations. Without that, the
  foreign key made disposal of any AirLock-imported client fail outright
  (verified red: all five disposal tests fail without the line).
- `tests/test_airlock.py`: round trip, every AAD field, tampering, wrong and
  relabelled keys, eight malformed-envelope shapes including an off-curve
  point, key rotation and pruning, invitation lifecycle and validation. One
  test encrypts with Node's real WebCrypto exactly as the AirLock page will,
  and decrypts here: the browser half is proven compatible before it exists.
- Docs: plan corrected where the code taught us (Profile fields live on
  `entries`; Sentinel, not EdgeCase, hashes the PIN; table is the 16th).
  `Database_Schema.md` gains `insurance_providers` (missing since August)
  and `intake_invitations`.

### 2026-09-24 — Design docs: online intake service; exploratory reminder service

Docs only, nothing built. `docs/Intake_Service_Plan.md`: a small service on
Sentinel where prospective clients fill in the intake and consent forms via
a one-time link plus PIN; the browser encrypts each form to a key only
EdgeCase holds, so Sentinel stores ciphertext it cannot read; EdgeCase
imports into the Profile and attaches the consent as a PDF. Includes field
mapping, crypto, threat model, phases and open questions.
`docs/Reminder_Service_Plan.md`: exploratory notes on automated text
reminders, chiefly why the calendar (not EdgeCase) has to be the source of
truth, and what that means for Sentinel.

### 2026-09-23 — Concurrent backups: timeout path claims the db; backups serialize

Found while auditing which paths could fire two backups in one second
(entry below). Two remaining ways two backups could run *concurrently*:

- **Session timeout.** `before_request` read `config['db']`, ran the
  shutdown backup, and only then cleared it — the shape `/logout` had
  before 09-16. Two requests landing together after the timeout (two
  tabs on wake, parallel fetches) each ran a backup check. The timeout
  path now claims the db under `_logout_claim_lock`, as `/logout` does;
  the second request finds nothing and goes to login. The timed-out db
  is now also closed, as `/logout` does (it was left open before).
- **Manual "Back up now" still running when logout/timeout/atexit
  starts another backup.** Both loaded the manifest; the last to save
  dropped the other's entry (orphan zip, not listed for restore) and its
  hash baseline. All backup creation plus every manifest
  read-modify-write (`delete_backup`, `cleanup_old_backups`,
  `record_backup_check`) now serialize on a module `RLock`. The second
  backup waits, then sees the first's baseline.

`tests/test_timeout_double_fire.py` (1) and a threaded test in
`tests/test_backup_name_collisions.py` (1); both red against the old
code. Soak: 4 concurrent full-suite runs as load, while the backup, timeout
and logout tests looped 40×, with no failures. 823 → 825.

### 2026-09-23 — Backups in the same second no longer overwrite each other

Found in Hermanubis (commit 0096407); EdgeCase had the same code. Backup
names are stamped to the second and every creation path opened its zip
with mode `'w'`, so a second backup of the same type in the same second
took the same name and silently replaced the first zip while the
manifest went on listing both. An overwritten incremental's changes
dropped out of the restore chain with no error. A full's `chain_id`
collided the same way, and `create_pre_restore_backup` built its name
the same way. Worse, each path's `except OSError` cleanup unlinked
`backup_path`: a full that failed partway (e.g. disk full) in the same
second as an earlier full deleted the earlier one. That is also why plain
mode `'x'` is not a fix — `FileExistsError` is an `OSError`, and the
cleanup would delete the zip it collided with.

Fix: new `reserve_backup_path(backup_dir, prefix)` claims the name by
creating an empty file with `O_CREAT | O_EXCL` (mode 0600); on a clash
it sleeps to the next second and retries (5 attempts). The zip is
written over the reservation, so cleanup can only ever remove the
caller's own file. Name format unchanged, so restore, retention and
manifest reconstruction parse and sort exactly as before. A full's
`chain_id` now comes from the reserved stamp. Cleanup also covers
non-`OSError` exceptions, so no empty reservation is left behind.
Pre-restore reserves only after its "no files, return None" check.
`generate_backup_filename` removed (no other callers). New zips are
0600 rather than umask-default.

Test audit: no test sleeps to dodge the collision, and none passed
because of the overwrite (the full suite stays green with unique names).
Soak: 4 concurrent full-suite runs as load, while the collision and
round-trip tests looped 40×, with no failures.

6 tests in new `tests/test_backup_name_collisions.py` (frozen clock;
`time.sleep` advances it, so the tests are deterministic and take no
real time); 4 red against the old code. 817 → 823.

Installed 2.0.x carries the bug; decided not to cut a point release for
it alone. Fix ships in the next release.

### 2026-09-19 — Service prefill no longer inherits "Consultation"

The new-session form prefills Service from the client's most recent
session entry. Consultations have their service auto-set to
"Consultation", so the first real session after a consult arrived
prefilled with "Consultation" — and because the field was non-empty, the
`required` check never prompted; the wrong service carried onto the
statement and into every later session unless caught.

Fix: the prefill query in `create_session` skips consultation entries
(`COALESCE(is_consultation, 0) = 0`). A client with only a consultation
on file gets an empty required field; a client with real sessions and a
later consult gets the last real session's service. In `session.js`,
unticking Consultation now restores that prefill instead of blanking the
field.

2 tests in `tests/test_entries_lifecycle.py` (both red against the old
query). 815 → 817.

### 2026-09-16 — Duplicate logout no longer runs a second backup check

Terminal showed two `[Logout] Checking backup status...` lines
interleaved with one rsync run. `/logout` read `config['db']`, ran the
backup and post-backup command (seconds), and only then cleared
`config['db']` — so a second `/logout` in that window found the db
still present and ran a concurrent second check. Two client-side
sources of that second request: the session-timeout warning modal's
countdown kept ticking after its Log Out button was pressed and fired
`/logout` again on reaching zero; and a double-click on the dropdown
Logout queued two navigations.

Fix: the route now claims the db under a lock *before* the backup, so a
duplicate finds nothing and just redirects. Client side, the warning
modal has a single `logOutNow()` exit that stops the countdown, and
`showLogoutModal()` is re-entry guarded.

1 test in `tests/test_logout_double_fire.py` (red against the old
route: backup ran twice). 814 → 815.

### 2026-09-12 (night) — Payment reversal

Mis-recorded payments previously required restoring from backup. A new
`POST /statements/reverse-payment` route unwinds everything
`record_payment` wrote: deletes the allocation rows, recalculates each
affected statement portion's `amount_paid` and status (back to `sent`),
and deletes the income entry — all in one transaction.

If credit from the payment has already been consumed by a later
statement, the reversal is refused and names the specific statement.

On the income edit page, payment entries (those with allocation rows)
show "Reverse Payment" instead of "Delete Entry," and the amount and tax
fields are read-only to prevent breaking the allocation invariant.
`delete_income_entry` now refuses entries that have allocations (409).

10 tests in `tests/test_reverse_payment.py`. 804 → 814.

### 2026-09-12 (latest) — `Cache-Control: no-store` on every non-static response

The app had never set a caching policy. Two consequences, one seen
tonight and one lurking since launch:

- Safari kept the earlier header-less PDF response for the report URL and
  replayed it — headers and all — after the server had been reverted and
  restarted. That is what "the revert didn't take" actually was.
- More seriously, a browser's disk cache could retain client pages and
  PDFs after logout. For a PHI application that should never have been
  possible.

`add_security_headers` now sends `Cache-Control: no-store, max-age=0` and
`Pragma: no-cache` on everything except `/static/`, whose URLs are
already versioned with `?v=`. Two tests. 802 → 804.

One-time step after upgrading: empty the browser's cache once (Safari:
Develop → Empty Caches) so stale entries from before this header are gone.

### 2026-09-12 (later) — The Content-Disposition change reverted

Rick tested the OLD code once more before restarting: tab opened, no
download. So `inline; filename=` was not what produced the tab-plus-copy
behaviour seen earlier, and dropping it only cost the readable Save-As
name (Safari fell back to `session-report.pdf`). Reverted in full. If the
double behaviour recurs, the header is ruled out; the next suspects are
Safari's own download settings and whatever click preceded it.

### 2026-09-12 (late) — Help text sat 24px too low under every styled select

`choices.min.css` gives each `.choices` wrapper `margin-bottom: 24px`; the
app's overrides never cancelled it, so help text under a Choices-styled
select (Communication's Recipient/Type, Absence's Missed Session Format,
every other select) sat a full line lower than under a native one.
`shared.css` now zeroes it — field spacing is the form-group's job.
(Second attempt the next day: the first override was a bare `.choices`
rule, which `choices.min.css` — linked after `shared.css` — beat on
cascade order. Now `div.choices[data-type]`, which wins on specificity.)

### 2026-09-12 (night) — Client Report: partial payments were invisible

A $150 payment against a two-session $300 statement showed both sessions
as "Owing" and nothing else — true at the statement level, and read as
"she owes $300." Payments are made against statements, not entries, so no
per-line label can say which session the money covered; the report now
says what it can:

- `payment_status_label`: a statement with money received but not all of
  it collapses to **Partial** (was Owing). Owing is now strictly
  nothing-received. Written-off and paid rules unchanged.
- When the period is not paid in full, a line under the table gives the
  statement-level figures, summed over the statements the listed services
  sit on, written-off portions excluded: *Statements covering these
  services: billed $450.00, paid $300.00, balance owing $150.00.* The
  paid-in-full sentence prints exactly as before when everything is
  settled; the two never appear together.
- **Then, same night: per-entry labels by the oldest-first convention.**
  Two Partials on a half-paid two-session statement was honest but
  useless — the Sep 5 session IS paid in every sense that matters. The
  system records no fact about which service a payment covered, so the
  report now applies the convention every receivables ledger uses and
  the payment modal already applies across statements: money covers the
  oldest service first. `entry_payment_labels()` walks ALL fee-bearing
  entries on a single-payer statement in date order (an older entry
  outside the report window still absorbs money first) and yields
  Paid / Partial / Owing per entry, at most one Partial. Guardian-split
  statements keep the statement-level label. Written into the report's
  docstring as a convention, not a fact.
- Tests: label collapse; single-session partial → Partial + balance line;
  sent → Owing + balance line; today's shape (Aug paid; Sep 5, Sep 12 with
  $150 paid) → Paid / Paid / Owing and the $450 / $300 / $150 line; pure
  helper cases; older out-of-window entry absorbs the money. 798 → 802.
- Credit lines: a negative item on the statement reduced what was due, so
  it joins the pool before the walk — otherwise a fully paid statement
  carrying a credit read as one session short. Test added.

### 2026-09-12 (evening) — Record Payment: two defects that produced a phantom $300 payment

Found by reproducing this afternoon's ledger state on the pre-Bill-Now code.
Both predate today.

- **Drag-select closed the modal.** Outside-click close listened for
  `click` on the overlay, and the browser dispatches `click` on the nearest
  common ancestor of mousedown and mouseup — so selecting the prefilled
  amount and releasing a pixel outside the panel counted as an outside
  click. Now closes only when press AND release are both on the overlay
  (`closeOnOutsideClick()`, applied to the payment and write-off modals).
  The amount field is also focused and selected on open, so a partial
  payment is typed over the prefill without a drag at all.
- **Amount/allocation mismatch recorded on one click.** "Amount received"
  left at the prefilled $300 with $150 typed into "Applied" is a legal
  input — the difference is held as credit, for genuine overpayments — and
  the only guard was the grey summary line. That is exactly how the $300
  income / $150 applied / $150 credit state arose. Confirm now refuses the
  first click when money would be held as credit, says what it would do
  and which field to change, and records only on a second Confirm. The
  acknowledgement resets on any edit to the amount or the split.
- Verified in jsdom against the rendered Statements page, old JS vs new:
  drag-select closes / stays open; first Confirm records / refuses; second
  Confirm records with the credit acknowledged. Real outside click still
  closes both ways.

### 2026-09-12 — Bill Now withdrawn the same day; production restored to 11:43

Built and put into production use in one afternoon: an on-demand statement
button on the entry forms, a "Paid now" shortcut that recorded the full
payment in the same transaction, and the paid statement rendering as a
receipt. Within hours the ledger held a $300 payment nobody had made (the
shortcut fired on a two-session statement the user meant to pay half of —
or a mis-keyed Record Payment; the restore made the post-mortem moot).
There is no reversal path for a recorded payment, so the fix was a restore
from the 11:43 incremental and a re-entry of the afternoon's clinical work.

All five commits reverted with `git revert` (history intact: c7be14c,
1c128a4, ef28e5a, 32916aa, 75bd64b). Tree is byte-identical to 61fffe7,
Wednesday's fee-auto-load fix. 798 tests.

What the day established, kept here so it is not relearned:

- **The existing month-end generator already handles a pay-per-session
  client.** Generate a statement for that client with a range ending
  today; mark sent; Record Payment. No feature was needed.
- **A feature that writes money does not ship to production the day it is
  designed.** The lived-with rule exists for exactly this. Bill Now was
  reasonable; "Paid now" was a shortcut on top of it, added forty minutes
  later, and it is the part that hurt.
- **Two genuine gaps surfaced and remain open:** (1) no way to reverse or
  correct a mis-recorded payment without SQL — the Architecture doc's "no
  refund path" was written for refunds, not mistakes; (2) Restore is
  two-stage (staged on click, applied at next launch) and the only signal
  is a banner on the Backups page — it needs a dialog that says so.
- Two behaviour-neutral refactors from the day are worth redoing on their
  own when there is a reason: the per-client body of `/statements/generate`
  as `generate_statement_for_client()`, and the write block of
  `/record-payment` as `write_payment()`. Both passed the full suite
  unchanged before any feature code touched them.

### 2026-09-09 — Absence and Session forms: changing the format on an existing entry did nothing

`updateFeesForFormat()` in both `absence.js` and `session.js` returned early
whenever the page was in edit mode, and `absence.js` didn't even attach the
change listener. The guard was written for page load — an existing entry
should open showing the fees that were saved, not a recomputation — but it
was applied to the `change` event too, so picking a format on an existing
entry silently left the fee fields alone. Real workflow that exposed it:
record a no-show with the format blank until the client has been reached,
then come back and choose Individual; the $0 fee stayed $0.

- Both files: the edit-mode check removed from `updateFeesForFormat()`; the
  billed check stays (billed fee fields are disabled anyway). Page-load
  auto-fill in `session.js` was already gated to new sessions by the caller
  and is unchanged; `absence.js` has no page-load auto-fill.
- Verified in jsdom against the rendered edit pages: old JS leaves base_fee
  at 0.00 after a change to Individual on both forms; new JS loads 120.00
  from the profile. A session saved with a custom $80 fee and format
  already set still opens at $80 — the page-load behaviour the original
  guard protected is intact.
- `isEdit` in `absence.js` is now unused and removed.

### 2026-09-08 — Absence and Item forms: date/time pickers rendered empty

`absence.html` and `item.html` had `{% block extra_js %}` nested inside
`{% block content %}`; every other entry form declares it as a sibling.
Jinja renders a nested block twice — in place, and again where `base.html`
places `extra_js` — so `absence.js`/`item.js` loaded twice. The mid-page
copy ran before `shared_utils.js` and died at `autoResizeTextarea` (a
dependency introduced by the June L10 consolidation) before reaching the
picker init; the bottom copy re-declared the file's top-level consts and
was rejected wholesale as a SyntaxError. Net effect: Date and Time labels
with nothing under them. The nesting is older than L10; it was harmless
until L10 gave the scripts a dependency on load order, and Safari's cache
then served the pre-L10 `absence.js` until the August `?v=` cache-busting
forced a fresh copy.

- Both templates: `extra_js` moved out of `content`, matching the others.
- `tests/test_entry_form_scripts.py` (4): each entry form's own script
  loads exactly once, `pickers.js` at most once, and after
  `shared_utils.js`. Red against the old templates (2 == 1), green after.
  792 → 796.
- Sweep of all 28 templates: no other nested blocks. `backups.html` was the
  one page loading its script directly inside `content` — working only
  because `backups.js` touches `escapeHtml` solely inside handlers that
  fire after the page has loaded. Moved to `extra_js`; the accompanying
  inline `lucide.createIcons()` guard went too, since `lucide` is never
  defined at that point and `base.html` makes the real call.
- Two template-level tests added to the same file: no block nested in
  another, and no `<script src>` inside `content`. Red against the old
  `backups.html` and `absence.html`, green after. 796 → 798.
- Version 2.0.4; release notes in `docs/Release_Notes_2.0.4.md`.
- **Later the same night:** the .deb's `control` description said
  "PHIPA-compliant" — the phrase the site's new PHIPA page explains EdgeCase
  does not use. Reworded to "designed to support PHIPA compliance"
  (`build_deb.sh`, Linux packaging guide). The 2.0.4 .deb was rebuilt on
  Apollo from the moved tag and republished under the same version — the
  package contents are byte-identical apart from that one metadata string,
  but the SHA-256 changed, so SHA256SUMS.txt on the site and the GitHub
  release asset and notes were all replaced together. The dmg contains no
  `control` file and is unchanged.
- Found while diffing the two .debs: every .deb since 1.0 carried
  `/opt/edgecase/data/.secret_key`, a random 24-byte Flask secret created by
  the build's smoke import (the staged tree isn't under `/opt/` yet, so the
  app thought it was in development mode). Never read at runtime — installed
  mode uses the user's data directory — but a shipped secret is a shipped
  secret, and it made builds non-reproducible. The smoke import now runs
  with a throwaway `EDGECASE_DATA`, and the script fails if `data/` exists
  in the staging tree. The republished 2.0.4 .deb is the first without it.

### 2026-09-04 (night) — 2.0.3: two-note system withdrawn

The Reflections field shipped in 2.0.2 the same day it was built, was used
for two entries, and was withdrawn. It violated the project's own rule — no
features without real use-case pressure — and it taught a second one:
**nothing ships in a public release until it has been lived with in
production for weeks.** 2.0.2 was on the website for about four hours; the
site log shows no downloads except the release verification, and the
GitHub asset counters (1 dmg, 2 deb) are within the range of scanner and
mirror traffic. 2.0.3 is built as if someone has it anyway.

- Every two-note change since `5c0e8a8` reverted to that state: the field,
  the Settings toggle and `/api/note_settings`, `set_reflections()`,
  `strip_private()` and `core/db/private_columns.py`, the Scribe's `field`
  parameter, the per-field textarea sizing and the "grow to fit" resizer.
  The resizer went with the rest because it was written against two fields
  and never tested against one; if auto-grow for Notes is wanted, it comes
  back on its own, after a few weeks.
- **Fold migration** (`core/database.py`): on open, any non-empty
  `entries.reflections` is appended to `content` under a divider and the
  column blanked. Idempotent; `modified_at` untouched and no edit-history
  row, because a migration is not an amendment. The column itself stays,
  inert, on databases that have it — `DROP COLUMN` on an encrypted database
  is not a risk worth taking to remove a NULL column. Fresh databases never
  gain it.
- `tests/test_two_note_system.py` (11) removed; `tests/test_reflections_fold.py`
  (6) added, seeding a 2.0.2-shaped database and reopening it. 797 → 792.
- Version 2.0.3; release notes in `docs/Release_Notes_2.0.3.md`.
- `tools/drop_reflections_column.py`: one-off for the practitioner's own
  database, after 2.0.3 has folded the text. Refuses if any reflections
  remain; `DROP COLUMN` (SQLite 3.53 under SQLCipher 4.18), then
  `integrity_check`. Deliberately a tool, not an app migration.

### 2026-09-04 (evening) — Two-note system; insurance provider numbers

**Two-note system** (Settings › Note-Taking, off by default)

- **Fix, same day:** reflections could not be edited on a locked entry. The
  locked path builds a list of amendment-trail changes and returns early when
  it is empty; reflections are deliberately not in that list, so a
  reflections-only edit produced no changes and was silently discarded.
  `set_reflections()` now writes the column alone. It does not log to the
  edit history — that would put process notes, and the fact that the field is
  in use, into a history that appears in exports — and it does not move
  `modified_at`, since bumping it would assert an edit the amendment trail
  doesn't show.
- Reflections gained the AI Scribe. The Scribe now takes a `field` parameter
  and saves back to the field it opened; it refuses `reflections` when the
  toggle is off, so a stale link cannot reach a hidden field, and rejects any
  field name outside the two.
- The field auto-expands like Session Notes, and lost the section border.
- Caught while testing: three of the earlier tests posted to
  `/client/entry/<id>/edit`, a URL that does not exist. They passed against a
  404. The real route is `/client/<client_id>/session/<entry_id>`.

- Session entries gain a **Reflections** field for the practitioner's own
  process notes, alongside the clinical Notes field. CRPO permits a two-note
  system; the prompt was a training analyst's practice and the observation
  that near-verbatim session notes put speculation and third-party material
  into a record the client can request under PHIPA.
- Stored as `entries.reflections` — a column on the existing entry, not a new
  entry class, so retention, disposal, backup and encryption cover it with no
  path needing to be told about it. That choice is a direct response to the
  three defects found earlier the same day, all of which were an old path not
  hearing about a new thing.
- **Never included in any export.** `core/db/private_columns.strip_private()`
  removes the column at the data boundary in both `generate_client_export_pdf`
  and `generate_client_report_pdf`. The renderers also never ask for it, so
  the exclusion holds at two layers; the test was verified to fail only when
  both are disabled.
- The toggle **hides, it does not delete**. With the field absent from the
  form the session routes leave `reflections` untouched, so switching off
  cannot blank what is stored, and switching back on restores the view.
  Reflections remain in the database and in backups throughout.
- No indication of the field's existence appears in exports. Recorded plainly
  because it is a deliberate decision: these notes are **not** privileged in
  Canada the way the US psychotherapy-notes carve-out works. A PHIPA access
  request, a CRPO investigation or a production order can reach them, and the
  duty to disclose that a second set exists sits with the practitioner. The
  app behaves as the paper notebook it replaces; it does not decide the
  disclosure question.
- 11 tests.

**Insurance provider numbers** (Settings › Insurance Providers)

- Arbitrarily many networks, each with a name, provider number, and the
  printed line as the insurer wants it (`{name}`/`{number}`; a malformed
  format falls back rather than breaking a statement). Assigned per client on
  their profile, defaulting to None.
- The number is the practitioner's, but *which* number prints belongs to the
  client, because the insurer does: a single always-on Settings field would
  put a Blue Cross identifier on documents for clients with no Blue Cross
  relationship, and would have no answer once a second network is joined.
- Prints on statements and the per-client Payment Record — the documents an
  insurer reads — and never on the business Financial Report, which is a tax
  document covering every client at once.
- Removing a provider still assigned to clients is refused with a count
  rather than cascading: a silent unassign would strip the number from those
  clients' statements with no visible cause.
- 33 tests. 786 → 797.

### 2026-09-04 (later still) — Retention disposal was failing outright

- **`archive_and_delete_client` never deleted `payment_allocations`.** The
  table arrived with the payment-allocation work on 2026-08-09; the disposal
  path predates it and was never updated.
- **This was not a leftover-rows problem — disposal was broken.** Foreign-key
  enforcement is not off: `core/database.py:57` turns `PRAGMA foreign_keys=ON`
  whenever the database passes its integrity check at startup, which any
  healthy install does. Allocation rows reference the client, an entry and a
  statement portion, so deleting portions and entries with allocations still
  present failed the constraint, the whole transaction rolled back, and
  `archive_and_delete_client` returned `False`. Any client who had ever made a
  payment — in practice, all of them — could not be disposed of at the end of
  their retention period.
- **Fix:** allocations are deleted before the rows they reference, by
  `client_id` and by the client's `entry_id`s. Ordering matters here and the
  comment says so.
- `tests/test_retention_disposal_sweep.py` (4 tests, all four red first,
  sealing verified by reverting the fix and re-running). One pins the known
  gap; one asserts the *whole* sweep — clients, entries, portions,
  allocations, orphaned attachments — so a newly added table fails here rather
  than silently joining the leftovers; one checks disposal doesn't reach into
  another client's records; one checks the archive row is still written.
  742 → 746.
- Corrected in passing: an earlier reading of this function suggested three
  attachment rows would survive a disposal. They would not — statement
  delivery creates its communication entry with `client_id` set, so its
  attachments are caught. Allocations were the real gap.

### 2026-09-04 (later) — Financial reports stop landing in the shared temp dir

- **`ledger.py:generate_report_pdf` wrote unencrypted PDFs to
  `tempfile.gettempdir()` under a predictable name and never deleted them.**
  `Payment_Record_<file_number>_<start>_to_<end>.pdf` — client name, file
  number and payment history, in the clear. On this machine `gettempdir()` is
  `/tmp`, mode `drwxrwxrwt`, so each report stayed world-readable until the OS
  reaper took it, which can be days. A wider exposure than the same day's
  filename disclosure: there the contents stayed encrypted, here the whole
  document did not.
- **Fix:** the route renders into a private (0700, randomized) mkdtemp
  directory and removes it with `@after_this_request`, and on the failure path
  — the treatment `delivery.py` gained for statements on 2026-06-07. The
  user-facing filename is unchanged; it survives as `send_file`'s
  `download_name`.
- **`private_pdf_dir()` moved to `web/utils.py`** and is now shared. It had
  lived privately in `delivery.py`, which is precisely how the ledger route
  came to do the wrong thing while the statement routes did the right one —
  the same one-writer-fixed-one-writer-missed shape as the `ledger_date` and
  statement-filename defects. `delivery.py` keeps a thin alias so its call
  sites are untouched.
- `tests/test_report_temp_privacy.py` (3 tests, 2 red first — the leak
  reproduced as `/tmp/Payment_Record_20250901-JH_…pdf`). The third pins the
  download name so the fix cannot quietly change what the user sees. The
  fixture removes anything a red run leaves behind rather than seeding the
  temp dir with PHI-shaped files. 739 → 742.
- Found in the "not acted on" list of `docs/Overnight_Run_2026-09-04.md`;
  the remaining items there are still open.

### 2026-09-04 — Master-key rotation (Settings › Security › Rotate Master Key)

- Changing your password or issuing a new recovery key replaces a *wrapper*;
  the master key underneath — and so the database key and the attachment
  key — never changed. An old copy of the key file (from a backup, a synced
  folder, a lost laptop) together with the password of the day, or an old
  printed recovery key, therefore still opened current records. Rotation
  closes that: a fresh master key, every attachment re-encrypted, the
  database rebuilt under the new key, a new key file and a new recovery key.
- Runs **at login**, not live. Settings arms it (`.rotate_pending`); the
  next login performs it behind a progress screen with a real file-by-file
  bar, then shows the new recovery key on the usual screen. Takes a full
  backup first if there is none from the last 24 hours.
- Rolls **forward**, never back: an interrupted run resumes at the next
  login with the same new master key, from whichever point it reached.
  `recover_if_interrupted()` recognises the `rotate_master` marker and
  leaves it alone. Every candidate file is checked before anything is
  written, so a file that cannot be decrypted refuses the rotation by name
  while it can still be cancelled.
- Not a substitute for backup hygiene: a backup made before the rotation is
  a complete snapshot that still opens with the password and recovery key of
  its time. The arm screen says so.
- `core/master_rotation.py`; `docs/Master_Rotation_Plan.md` for the design.
  `tests/test_master_rotation.py`, `tests/test_rotation_recovery_guard.py`,
  `tests/test_rotation_routes.py` (42 tests). 739 passing.

### 2026-09-04 — Generated statement PDFs were stored under readable filenames

- Statement PDFs generated by "Mark as sent" were saved into `attachments/`
  as `Statement_<file number>_<date>.pdf`. The **contents were always
  encrypted** and were never exposed. The **filename** was readable, so a
  directory listing — or the file list inside a backup zip — showed each
  client's file number and the billing date without decrypting anything.
  Uploaded attachments were never affected; they have always been stored
  as `<uuid>.enc`.
- Fixed: generated statements are now stored as `<uuid>.enc` like every
  other attachment, and the path is stored relative to the data folder so
  the record survives the install moving. The name you see and download is
  unchanged.
- Upgrading renames existing files. On the first login after upgrading,
  EdgeCase renames every readable-named attachment in place and updates its
  record in the same step. Files that no record points at are reported in
  the log and left alone. Records whose absolute path points at a previous
  install location (a restore onto another machine, a renamed folder) are
  re-pointed at the same file under the current folder — those statements
  were previously unreachable after a move.
- **Backups made before this fix keep the old names in their file list.**
  Practitioners whose file numbers contain client names should check where
  their earlier backups are stored (a cloud-synced folder, for instance) and
  decide whether to keep them; taking a fresh full backup after upgrading
  gives a clean one to keep.
- `tests/test_attachment_filename_privacy.py` pins the rule across both
  writers (red first); `tests/test_attachment_rename_pass.py` covers the
  rename pass (16 tests).

### 2026-09-03 — `ledger_date` is a date: one meaning, every writer

- Symptom: an expense keyed manually at 19:00 sat *above* a client payment
  recorded at 20:00 on the same day, as though the payment had happened
  first.
- Cause: three writers, three conventions for one column. The manual ledger
  forms stored local midnight *except* when the date was today, in which case
  they stored the moment of data entry ("so new entries appear at top"); the
  payment path stored midnight always; the uncollectible write-off path
  stored the moment of entry always. `ORDER BY ledger_date DESC` then
  separated same-day entries by nineteen hours before `created_at` was ever
  consulted, so every payment-generated entry sank below every manually-keyed
  one made the same day.
- Fix: `ledger_date` is now local midnight from every writer —
  `create_income`, `create_expense`, `edit_income`, `edit_expense`,
  `_parse_payment_date` (including the no-date default), and the write-off
  expense, which now normalizes through a shared `_midnight()`. The
  newest-first-within-a-day behaviour the old hack was reaching for comes
  from `created_at`, which is what it's for and was already the second sort
  key.
- The edit routes' "preserve the original timestamp if the day hasn't
  changed" dance is gone with it; re-saving an old row now normalizes it.
- `id` added as the final sort key in `get_all_ledger_entries`,
  `get_ledger_entries_by_date_range`, the `ledger()` view's re-sort, and the
  four ledger-report queries. `created_at` collides at one-second resolution,
  and with every row now at midnight, ties in the report queries (which had
  no tiebreaker at all) went from rare to universal. Ordering is now total.
- Also fixed in passing: the `ledger()` re-sort used `e.get('ledger_date', 0)`,
  which returns `None` — not `0` — for a NULL column, and would have raised
  `TypeError` comparing `None` to `int`. `or 0` now.
- Rows written before today keep their baked-in times; no migration. The only
  visible consequence is on 2026-09-03 itself, where old and new conventions
  coexist.
- `tests/test_ledger_date_normalization.py` (7 tests, red first).
  `test_payment_date_defaults_to_today` updated — it pinned the old
  moment-of-entry default. 676 passing.

### 2026-09-02 (later) — Minute-accurate pickers on all client-file entries

- Session, Absence, and Item time pickers now use the tens/ones minute grid,
  joining Communication and Upload. The Aug 31 split (documentary entries to
  the minute, scheduled entries at 5) didn't survive contact with the data: a
  session opened and saved without touching the time is auto-populated with
  the actual clock minute (e.g. 7:21), so the record was already
  minute-accurate while the 5-minute picker floored it to 7:20 on every
  reopen — the list said one thing and the form another, and any re-pick
  silently rounded. The rule is now: client-file entries record the actual
  time; only scheduler appointments (plans, not records) keep 5-minute steps.
- Existing entries are unchanged; the form now displays them as stored.

### 2026-09-02 — Minute picker no longer resizes on tens selection

- The minute-accurate picker's dropdown shrink-wraps its content, so its
  `1fr` grid columns sized to the widest cell — and the selected cell is
  bold, which is a few px wider. Tapping a tens cell re-renders in place with
  a different cell bold, so the dropdown width shifted with each tap. Both
  minute-grid rows now use `minmax(2.75rem, 1fr)` columns; the floor is wider
  than any bold label, so the measurement is constant. CSS only.

### 2026-08-31 (later) — Find Unbilled reports stragglers before the range

- Find Unbilled now counts unbilled fee-bearing entries dated *before* the
  range start and shows a notice ("N unbilled entries from before this range,
  earliest YYYY-MM-DD — widen the range start to include them"). Range stays
  strict; nothing is auto-included — an old unbilled entry may be unbilled on
  purpose, and widening is a billing decision that stays with the
  practitioner. The scenario this guards against: an absence entered after
  that month's statements have already gone out, backdated to the month's last
  day, would otherwise slip behind every future default range (visible on the
  dashboard's date-unbounded Unbilled stat, but never offered by the
  generator). Two regression tests,
  red against prior code.

### 2026-08-31 — Minute-accurate time pickers for documentary entries

- Communication and Upload time pickers now record to the minute: the minutes
  screen shows a tens row (:00–:50) and a ones row (0–9); tapping a ones cell
  confirms. These entries mirror an artifact's own timestamp (an email header,
  a fax line) and must match it — a chart that says 3:55 beside an email that
  says 3:58 is a discrepancy waiting for an audit. Session, Absence, Item, and
  Appointment pickers keep 5-minute steps: scheduled time, not documentary.
- Implemented as a `minuteStep` option on the shared picker (default 5);
  parse/floor paths respect the step. Existing communications remain as
  recorded — accurate to the resolution the tool offered at the time.

### 2026-08-27 (evening) — Report gains payment status; Receipt plan retired

- **Client File › Report: "Include payment status" checkbox.** Each entry
  inherits its statement's portion state — Paid / Owing / Written off /
  Unbilled — as a per-line column, and "All fees for the services listed
  above have been paid in full." prints only when every fee-bearing entry
  is fully settled. This is the insurer answer: the Report already carries
  letterhead, registration info, and signature, and the claim is anchored
  to the services listed, computed per statement, not asserted about the
  account. Rules (`pdf/generator.payment_status_label`): money owed on any
  portion wins over a write-off; a write-off wins over Paid (waived is
  nothing-owing, not paid); guardian splits need every payer settled; $0
  entries show a dash and don't affect the attestation; billing-error
  write-offs read as Unbilled because the write-off unlinks the entries.
  Eight tests in `tests/test_report_payment_status.py`, red against prior
  code (import-level). Off by default — the existing report is unchanged.
- **`docs/Receipt_Plan.md` retired unbuilt.** A per-payment receipt answers
  "what did this transfer settle"; Canada Life's question is "were these
  services paid for", which can span transfers — and the plan's first entry
  point assumed a client-file payment history that doesn't exist.

### 2026-08-27 (later) — Payment Record summary line reverted; Receipt planned

- Reverted the morning's received-total summary line: the Payment Record is a
  tax document (no letterhead, registration, or signature) and insurer-facing
  language on it was the wrong direction. Proof of payment needs an
  identity-bearing per-payment document — plan in `docs/Receipt_Plan.md`.
- Also learned: the Financial Report filters on date *received*; a range
  covering the service month misses payments that arrived the following month.
  Documented in the billing guide.

### 2026-08-26 — Client export: missing attachments declared, not dropped

- **Client file export**: a PDF attachment promised in the narrative ("attached
  at end of document") but missing or unreadable at export time now still gets
  its header page in the appendix, with an explicit notice ("could not be
  included — file missing/could not be read as of <date>"). Previously a
  missing file was skipped silently and a corrupt one left an orphaned header;
  a clinical record must state its own gaps. Attachment is now read before the
  header is built. Three tests (missing / corrupt / intact), red against prior
  code.
- **Packaging**: `pypdf` added to the py2app manifest. It shipped in 2.0.x only
  because modulegraph traced a function-level import; the manifest guard now
  sees it (the new test imports pypdf at module level) and it is declared
  explicitly.
- **Docs**: Future_Refinements rewritten against v2.0.1 (password-policy item
  was already done; CE tracker recorded, then superseded by a full plan);
  eight historical working docs stamped as records; Learning_Record_Plan.md
  added (CRPO QA learning log, queued).

### 2026-08-22 (evening) — v2.0.1: retired model cleanup; static asset versioning

- **Retired model files**: a 1.0 install that upgrades keeps the Hermes GGUF on disk with nothing referencing it. `ai.assistant.RETIRED_MODELS` lists known old filenames; `/api/ai/status` reports any present, Settings › AI Scribe shows a notice with **Delete Old Model**, and `/api/ai/delete-retired` removes only files on that list (never a client-supplied path). Four regression tests, red against prior code.
- **Unload from Memory** now hidden when the model isn't loaded (via the `.hidden` utility class — `.btn` sets `display` with `!important`, so `style.display` loses; same trap the AI Scribe page already documents).
- **Static asset cache-busting**: `?v=static_v` was on a handful of CSS links only; the other 137 `url_for('static', …)` references had none, so WebKit could keep serving old JS/CSS across restarts and across app upgrades. All references now versioned.
- Delete-model confirmation said ~5 GB; Gemma is ~7 GB.

### 2026-08-22 — Release polish and manifest-sidecar fix

- **Linux packaging scripted**: `packaging/build_deb.sh VERSION` replaces the nine manual steps. Uses `sqlcipher3-wheels` on Linux, declares GTK/WebKit `Depends`, drops `assets/` from the copy. 2.0.0 `.deb` built and installed on Apollo (Debian 13).
- **Restore screen**: "Restore this" → "Restore"; "Choose a folder myself" now toggles the picker closed on a second click.
- **First-run notice** trimmed to heading + restore link.
- **UI copy pass** (two commits): shorter credential notes, deduplicated per-point warnings, tightened recovery-key, upgrade, and settings text.
- **Fix**: `save_manifest` no longer re-creates backup destinations that no longer exist. An old install path lingering in the manifest history (e.g. `~/apps/edgecase/backups` from Dec 2025) was being resurrected as an empty folder with a sidecar manifest on every backup. Sidecars are now only written to destinations that still exist; missing ones are skipped and not re-recorded in the locations file. Regression test verified red against prior code.

All notable changes after the initial v1.0 release (March 2026) are documented here.

Format: Each entry includes date, version (if applicable), and description.

---

## [Unreleased]

## [2.0.0] — 2026-08-21

### 2026-08-21 (fresh installs get their recovery key on day one; release mechanics)
- **A brand-new install now gets the v3 envelope — and its recovery key — on the FIRST login, not the second.** The v3 migration hook was guarded by `if not first_run`, so the login that created a database went straight into the app: the new practice ran its first session on v1 crypto (raw-passphrase SQLCipher, no Argon2id envelope), showed a confusing "upgrading your encryption" screen on launch two, and had no recovery key until then — in the release whose headline feature is recovery keys. The guard is gone: creation immediately routes through the existing, well-tested migration machinery, whose easiest-ever input is a seconds-old empty database. Two enabling changes: the v1 branch of `migrate_to_v3` now tolerates a missing `.salt` (a fresh install has none; nothing was ever Fernet-encrypted, so `old_fernet=None` is never consumed), and `upgrading.html` speaks first-run language ("Securing your practice", "Begin setup") instead of upgrade language when there is nothing to upgrade. End-to-end wiring test drives the real login POST through the migration stream to a v3 install with a key pending; both new tests verified to fail against the previous code.
- **The py2app build rotted since March and is fixed:** modern setuptools populates `install_requires` from `pyproject.toml`'s `[project] dependencies` table even when `setup_app.py` runs directly, and py2app refuses to build with it set (it bundles from the live venv and never installs dependencies). A small py2app subclass clears the attribute before the check; the pyproject table stays authoritative for pip installs.
- Version 2.0.0 everywhere it lives: `setup_app.py` plist, `pyproject.toml`, the testing checklist, and the About modal — **v2.0 Strugatsky**, coded by Claude Sonnet 4.5, Opus 4.5–4.8 & 5, and Fable 5.

Everything below, from 2026-06-29 onward, ships in 2.0.0. Headliners:
crypto v3 envelope encryption with recovery keys, disaster recovery
(restore when the database is gone, with the credentials named before and
after), payment allocation (one deposit settles many statements, credit
balances applied automatically), and the AI Scribe move to Gemma 4 12B QAT.

### 2026-08-16 (the suite stops paying the Argon2 tax — nothing about the app itself changed; production strength unchanged and pinned)
- **One central KDF switch instead of six local patches.** `encryption_v2.argon2_parameters()` (ported from Daybook via MailRepo `596e4e8`) feeds every derivation: production strength (256 MiB / t=6 / p=1) everywhere, cheap (1 MiB / t=1 — still real Argon2id, same call site, nothing mocked) only when `EDGECASE_FAST_KDF` **and** `EDGECASE_DATA` are both set. Verified before building, not assumed: neither ECC2 (`magic+salt+token`) nor ECC3 (`magic+salts+wraps`, fixed 190 bytes) records the Argon2 parameters, so an install created cheaply cannot open at production strength — which is why the cheap path takes two variables, and why each alone must do nothing. A real install sets neither; the testing instance sets only `EDGECASE_DATA`.
- **`derive_master` loses its per-call overrides.** Nothing legitimate ever passed them; six test files carried their own copies of the cheap numbers (five swallow-`**kw` lambdas plus a `CHEAP` dict), each one capable of silently shadowing a central switch. All removed; conftest now sets both variables before any project import — overriding `EDGECASE_DATA` unconditionally to a fresh tmp dir, so a suite run from the testing instance's shell can never write into its data — which config-sandboxes the entire suite as a side effect.
- **`tests/test_kdf_cost.py` pins what the cheap path stops proving:** the production numbers as literals (`256*1024` / `6` / `1`, so a typo can't make both sets agree), flag-alone and sandbox-alone both staying at production, params-not-in-keyfile for both formats, and one full-cost v3 round trip under both credentials with a >0.25s floor on the password unlock (the recovery-key KEK is HKDF — deliberately cheap always — so it gets correctness, not a floor). Sealing mutations run and reverted: a constant typo trips the pinned literal, a flag-only switch trips sandbox-alone, and cheap-always trips the floor plus three switch guards — the whole file finishing in 0.03s under that mutation, which is exactly the silent failure the floor exists to catch.
- Measured on the M4: 633 tests in 35.9s before, 642 in 26.6s after — the modest ~26% matching EdgeCase's smaller exposure (most crypto files already patched locally; `test_restore_credentials.py` alone went 10.3s → ~1s). Navigation Map's test counts refreshed (they still said 201).

### 2026-08-16 (restoring a backup you can no longer open is named before it happens, and survivable after)
- **The brick, found in Daybook:** a backup carries its key material as it stood, so a restored practice opens with the master password (and recovery key) of the moment the backup was TAKEN. EdgeCase said nothing about this at the point of restore beyond one generic modal sentence, and nothing on the login screen after — the restore-completed message only fired *after* a successful login, which is exactly the step a locked-out user cannot take. A correct restore was indistinguishable from a rejected password, and restoring a backup with lost credentials was a lockout with the new disaster-recovery routes dead behind it (a database now existed).
- **Prevention (Daybook's fix, mechanics shared with MailRepo): credential fingerprinting.** The ECC3 key-info is two independent halves — (salt_pw + wrapped_pw) and (salt_rk + wrapped_rk) — and every rewrap mints a fresh salt and touches exactly one half, so hashing the halves separately says which credential changed since a backup *without trying a single password*. Every restore point everywhere now carries `credential_status`/`credential_note` (annotated once in `build_restore_points`, so the authenticated API and the recovery scan get it for free): "your master password has changed since this backup — it opens with the one you used then; your recovery key still works", "both have changed — if you have neither, do not restore this one", and the disaster-case note when there is no live key to compare against. Notes render beside each point on the recovery screen, inside its confirm dialog, and in the authenticated restore modal. EdgeCase divergence from MailRepo, deliberate: v1-era backups (salt, no keyinfo) are *not* "obsolete crypto" here — login auto-upgrades them — so they get "opens with the password of the day; predates recovery keys" instead of "cannot be opened".
- **The login screen now says it** (Daybook's unlock-screen ruling): after a restore restart, login shows the restored date and the credential note chosen with the restore point — `complete_restore` carries the note out of the staging marker, and the banner survives failed attempts, which is precisely when it is needed. Peeked from `RESTORE_COMPLETED`, not popped; the post-login code still owns consuming it.
- **The way back (EdgeCase first — neither sibling has it): restores are UNVERIFIED until proven open.** `complete_restore` drops a `.restore_unverified` marker in DATA_DIR (explicitly not in the backup file set); while it stands, the disaster-recovery routes stay open even though a database exists, and the login banner offers "Restore a different backup — including the safety backup of what was here before." The first successful login deletes the marker, which is what closes the door — so a practice in normal use, which by definition has logged in since its last restore, is never reachable this way. This closes the loop the warning alone cannot: in the total-loss case there is no live key to fingerprint against, and "opens with the password of the day" is a claim the user can only test by restoring.
- 25 tests in `tests/test_restore_credentials.py` (fingerprint halves move independently, chain last-keyinfo-wins, every note branch, marker roundtrip, door reopens/closes, login clears the marker, banner renders), all verified to fail against the previous code. `bare_client` moved to conftest, which also gains global isolation for the marker — it is deleted on every successful login, so an unisolated auth test would silently unlink the real install's. 633 passing.

### 2026-08-15 (disaster recovery: a way back in when the database is gone)
- **A missing database no longer dead-ends at "create a new password."** Before this, `is_first_run()` was just `not db_path.exists()`, so catastrophic data loss rendered the first-run screen and typing a password built a fresh, empty practice — while every restore endpoint sat behind login, unreachable by exactly the person they exist for. Found in Daybook, which shares the pattern; the fix is MailRepo's disaster-recovery design ported back to its parent.
- **Five public routes** (`/restore` page plus `/restore/search`, `/scan`, `/browse`, `/prepare`) let someone with no database stage a restore from a backup folder. Public deliberately, for the same reason `auth.login` is; three things keep it narrow: the routes are dead the moment a database exists (`is_first_run()` false → redirect/403, so this is never a way to roll a live practice back over its owner), every POST requires a recovery CSRF token, and completing a restore grants no access — the restored data is still encrypted under the master password in force when the backup was taken. `/prepare` re-scans server-side rather than trusting client-supplied ids or paths, and staging is finished by the existing `complete_restore()` at next startup.
- **Backups are now discoverable without the local manifest.** `save_manifest` stamps every manifest with `"app": "edgecase"` and mirrors a sidecar copy into every custom backup destination, making each folder a self-describing unit; `record_backup_location` notes every destination in a file *outside* DATA_ROOT (`core.config.get_state_dir`: `~/Library/Preferences/EdgeCase` on macOS), so it survives the loss that makes it necessary. Recovery reads the record first, EdgeCase's own default folder second, and a folder picker covers everything else — no disk-sweeping guesswork. Folders written before stamping existed are reconstructed from filenames (`reconstruct_manifest_entries`, chronological so two chains never stitch into one), flagged `reconstructed` so the UI says the list is inference, not a record.
- **EdgeCase now refuses MailRepo backup folders**, the mirror image of the guard MailRepo built against EdgeCase: the two apps' backups are byte-identical except for the database filename inside a full zip. Restoring one into the other would overwrite key material while providing no database.
- **Delete-then-recreate bug fixed in restore staging** (found in MailRepo, present here): incremental deletion tombstones were accumulated and applied after all extraction, so a file deleted in incremental N and recreated in N+1 was wrongly removed — delete the practice logo, upload a new one, and the restored practice had none. Deletions now apply per zip, in chain order (`prepare_restore_from_point`, shared by both restore paths). Regression test verified to fail against the previous code.
- **First-run login screen now warns**: "Already had a practice on this computer? … restore from a backup instead. Creating a password here starts an empty practice."
- `get_restore_points` refactored into a reusable `build_restore_points(entries, override_dir=)` so discovery can resolve a recovered folder's files against where the folder *is*, not where it was written. 33 tests in `tests/test_disaster_recovery.py`, all verified to fail against the previous code; conftest gains global isolation for the backup-locations record (it lives outside DATA_ROOT, so the suite's usual path monkeypatching does not cover it). 608 passing.

### 2026-08-14 (restore now puts the key material back)
- **`complete_restore` restores the key files alongside the database.** The backup set has always deliberately included `.salt`, `.secret_key` and `.keyinfo` — there is a dedicated test asserting so — but the restore path only ever replaced the database, WAL, attachments and assets, leaving the *current* key files on disk. Restoring a backup taken before a password change or crypto migration therefore produced an old database sitting under new key material, which cannot be opened; the one operation the key files were backed up for was the one that never used them. Found from the outside: Daybook, auditing its own restore path against its two parents, noticed EdgeCase matched MailRepo on the backup side but not on the restore side (MailRepo restores its key material explicitly).
- **Key state is mirrored, not merged**: a key file absent from the backup is deleted from disk, so restoring a pre-migration (v1) backup onto a migrated install does not leave a stale `.keyinfo` behind — `keyinfo_exists()` would route key derivation down the v2/v3 path for a passphrase-keyed v1 database. The pre-restore safety backup captures the replaced key files, so nothing is lost.
- **`.rk_pending` joins the backup set and is mirrored on restore.** The acknowledgement flag contains no secrets — only the fact that a recovery key was issued and never typed back — and it describes a specific keyinfo. `migrate_crypto` already treats it as key state in its rollback file set; the backup system now agrees, so restoring a backup taken mid-acknowledgement brings the nag back for the keyinfo whose key was never recorded.
- **User-visible consequence, worth a line in any restore documentation:** after restoring, log in with the password that was in effect *when the backup was taken*. Under v3 the master key survives password changes, but the password wrap in the restored keyinfo is the old one.
- Four regression tests in `tests/test_restore_key_material.py`, each verified to fail against the previous code. 574 passing.

### 2026-08-13 (recovery-key verify: an instruction the reader may never have followed)
- **"Put it back wherever you keep it" no longer closes the verify screen.** It now reads "Keep it where it is." The old line assumed the recovery key is a physical object that had been taken out of somewhere in order to be checked. Often it is not: it is a string copied out of a password manager, or read off a sheet that never moved — and telling that reader to put it back describes an act they never performed, which reads as copy written for a different application. The reassurance above it already carries the substance ("your master password and your records are exactly as they were"), so the closing line only needs to end without issuing an instruction that may not apply.
- **Found in Daybook and corrected there first**, where the same sentence had been inherited from this screen and tightened to "Put it back where it was" — which made it worse by adding the implication that the key had been removed. This is the sibling catching up. Noted because the direction of travel is unusual: the borrowing app found the defect in the lender.

### 2026-08-09 (post-review fix: the net-negative rule applies per payer)
- **A negative *guardian portion* no longer slips past the net-negative statement check.** The skip rule below fired on the statement total, but on a guardian split the total can stay positive while one guardian's share nets negative — sessions assigned to guardian 1, a credit item explicitly assigned to guardian 2. That portion was created `ready`, credit application correctly ignored it, and mark-sent's `amount_paid >= amount_due` test (0 ≥ −50) settled it on the spot: money the payer was owed, evaporated with nothing tracking it. Generation now computes the split *before* creating anything and skips the whole statement when any share is negative, reporting it in the same skipped list; the entries stay unbilled until a period whose charges can absorb the credit. The split is computed once and reused at insertion, so the check and the insert cannot disagree. Regression test verified to fail against the previous code.
- Documented in `Architecture_Decisions.md`, alongside a note for any future refund path: `get_client_credit` sums all NULL-portion rows while `consume_credit` spends only positive ones — the two agree today because every writer is constrained positive, and a writer of negative credit rows must reconcile them first.

### 2026-08-09 (payment allocation: one deposit, many statements)
- **A lump-sum payment can now settle several statements.** Carry-forward made statements *present* a balance-forward total while the system continued to *track* open items per statement; the two models disagreed at exactly one moment — when the client paid. A $300 transfer covering a $100 July statement and a $200 August one had to be hand-split and recorded twice, and neither recorded payment matched the amount that actually arrived. Fixed at the moment of payment entry, where the mismatch lives. Design: `docs/Payment_Allocation_Plan.md`.
- **One payment = one ledger entry**, as in QuickBooks / Xero / Sage "Receive Payment": the cash book gets one line for the money that arrived, on the date it arrived, and the new `payment_allocations` sub-ledger carries which statements it settled. The practical reason is CRA review, where every ledger line should map one-to-one onto a bank line without explanation; splitting a deposit for internal convenience creates that work later, under time pressure.
- **`payment_allocations` is additive** — `CREATE TABLE IF NOT EXISTS` in `_initialize_schema()`, no migration runner, no backup gate, nothing like crypto v1→v2→v3. A row is a claim on a ledger entry: `portion_id` set applies the amount to that statement portion, `portion_id` NULL holds it as **credit** on the client's account. `client_id` / `guardian_number` carry the payer scope so a credit can be found without inferring the payer from a description string. Invariant: `SUM(allocations) == entries.total_amount`.
- **Credit is read from explicit NULL-portion rows, never derived** as "total minus allocations". The derivation is correct for entries this system writes but invents money for any legacy entry with no rows at all — a payment from March would have read as a credit sitting on the account.
- **Backfill skips rather than guesses.** Legacy payments carry only `statement_id`, so on a guardian split the portion is recovered from the description the old `mark_paid` wrote ("Client Payment (Guardian 1)"); anything unresolvable is skipped and counted. Idempotent, `NOT EXISTS`-guarded, runs at startup and prints only on the launch that does work. Live run on the testing instance: 7 created, 0 skipped, no FK violations.
- **`prorata_tax` is computed per allocation, not once on the payment total** — two statements settled by one payment can carry different tax rates, and a single call against the combined total is silently wrong. Covered by a test where a 13%-HST July statement and a tax-free August one are paid together.
- **Guardian scoping is enforced server-side**, not merely in the UI: an allocation naming another payer's portion, another client's portion, or an unsent (`ready`) statement is rejected before anything is written. Overpayment is never forced onto the last portion — `amount_paid` can no longer exceed `amount_due`.
- **`entries.statement_id` stays populated** for the first statement settled, so every existing reader keeps working; `payment_allocations` is authoritative when present.
- **Guardian credit splits fixed** (found while checking whether credits were issuable at all): the per-line sanity clamp in `split_guardian_amounts` compared with `min()` regardless of sign, so a $100 *charge* split 50/50 but a $100 *credit* went entirely to guardian 1. The clamp now follows the line's sign, and guardian 2's share is no longer floored at zero — once credits exist, a net-negative share is a real position, and flooring it broke the portions-sum-to-total guarantee. Reachable via the item form's documented "Use negative amounts for credits".
- **No statement is generated when a period's credits exceed its charges.** A credit item normally just reduces the period's total, but with too few charges to absorb it the statement total went negative — producing a document telling the client *they* are owed money, and a portion the payment modal refuses to settle (the December 2025 refund branch was written for exactly this case and has never been reachable, since the modal's positive-amount validation predates it by eight days). Generation now skips that client and reports it by name in the result; the entries stay unbilled and carry to the next period that can absorb them. A zero total still generates — it documents the offset and settles the entries. Decided against building a refund path at all: a credit sitting against the next statement is the answer for any continuing client, and a client who insists on cash is rare enough to handle as a manual Ledger expense.
- **The payment modal is now per-payer, and `mark_paid` is gone.** Opening it from any statement row resolves the payer behind that row and lists every open statement for them, oldest first, with a proposed split you can override line by line — "this cheque is for August only" is expressible. Amount and date (custom date picker, defaulting to today) sit above the split; a running summary says what will be applied and what will be held as credit. Changing the amount re-asks the server for a fresh proposal rather than recomputing in JavaScript, so the oldest-first arithmetic exists in exactly one place. Keeping the old per-portion path would have meant two UIs for one operation, and the per-portion path *is* the defect — it records a payment against one statement when the money settled several. The December 2025 refund branch was removed with it (see above).
- **Credit applies itself to the next statement, as an explicit line.** Rendered as `Credit applied  -$50.00` beside "Previous balance", never netted silently into the total. The argument is symmetry: carry-forward already pulls prior *debits* onto the next statement without asking, and making credits wait for the practitioner to remember them is asymmetric in the practitioner's favour — the wrong direction on a clinical bill. Consumption runs on the generation cursor inside the generation transaction, so a credit cannot be spent twice even by two statements generated in the same batch; the second reads a balance the first has already reduced. Credit rows are taken oldest first and reduced in place, and each amount taken becomes an `is_credit` allocation row against the new portion.
- **The originating ledger entry is never rewritten when credit is spent.** The deposit was recorded when it arrived, possibly in a filed period; pro-rated tax goes on the allocation row instead, so the sub-ledger is accurate without altering a reported figure. (Worth a word with an accountant; it is a small change in `consume_credit` if they prefer otherwise.) A test asserts every income entry is byte-identical before and after consumption.
- **A statement fully covered by credit is still issued, then goes straight to `paid` when sent** — the client gets a document showing the credit applied, but nothing is left to collect, and leaving it `sent` would park a $0.00 row in Outstanding Statements with no action that clears it.
- **Client file shows a Credit figure** when one exists, in the practice accent green with the note "credit applies to the next statement", so it doesn't read as a stranded number. Absent entirely when there is no credit.
- **Payment Record prefers allocations.** A lump sum settling several statements carries `statement_id` for only the first of them, so matching on that alone dropped the payment from the record of every other statement it settled; the filter now also matches a `payment_allocations` row for the client. Legacy payments still match by source file number. The refund filter additionally matches the file number as payee, so a hand-entered Ledger expense — the manual path for the rare cash refund — appears on the client's record. 7 SQL-level tests, including that business expenses (rent) stay off a client record and that the date range still bounds it.
- 81 new tests (`test_payment_allocations.py`, `test_record_payment.py`, `test_statement_credits.py`, `test_credit_balances.py`, `test_payment_record_filter.py`, plus credit cases in `TestGuardianSplitRounding`); the two mark-paid lifecycle tests now drive `record-payment`. Suite 481 → 568, `ruff check` clean.

### 2026-08-09 (crypto v3: envelope encryption + recovery keys)
- **Recovery keys.** The master key is now 32 random bytes wrapped twice — once under the password (Argon2id), once under a printed recovery key (HKDF over 160 bits of uniform entropy). Either wrapper yields the same master, so `derive_subkeys` and the v2 attachment wire format are unchanged and nothing below the master knows v3 exists; only the key-info file changes, `ECC2` → `ECC3`. A forgotten master password stops being terminal, which under CRPO's ten-year retention obligation is a professional problem and not merely an inconvenience. Ported from MailRepo's v3 work (2026-08-09).
- **Password changes no longer re-encrypt anything.** Because the master is random rather than password-derived, changing the password is a 190-byte rewrap: no file walk, no DB rebuild, no backup gate, no marker, no rollback window. This is a risk reduction, not just a feature — it removes an entire failure surface from an operation performed on live clinical records.
- **Single-pass migration from v1 *or* v2.** `migrate_to_v3()` goes straight to v3 rather than chaining through v2, so a v1 install gets one file walk and one DB rebuild instead of two. Reuses `_reencrypt_file`, `_reencrypt_file_v2`, `_export_verify`, `_rollback` and the marker machinery unchanged; only the two "old key" resolutions differ. No resume-state file (which MailRepo needs for its in-place `PRAGMA rekey`): the rebuilt DB is a separate verified file, so rollback-to-known-good is available and is the stronger guarantee.
- **`keyinfo_exists()` keeps meaning "not v1"**, so seven of eight call sites are untouched; `get_keys()` is the single chokepoint that sniffs the magic, and `keyinfo_version()` serves the three places that genuinely branch. Contract change: under v3 a wrong password raises rather than returning garbage keys, since the wrapper's GCM tag *is* the verification (ECC3 has no separate token). `Database.verify_password` is the only caller passing unverified input.
- **Recovery door**: `/recover` opens the install with the key and resets the password. Rate-limited with `/login`; a *malformed* key does not spend an attempt (a typo is not a guess, and burning the lockout budget on mistyping 32 characters would make the door useless exactly when needed). Does not auto-login — the user has typed the new password exactly twice, so using it once more is the cheapest confirmation it is what they think it is.
- **Non-destructive verification** (Settings → Security → *Check My Recovery Key*): unwraps, reports, writes nothing. Added after comparing against MailRepo, whose recovery unlock is non-destructive; EdgeCase's reset model meant testing a key cost you your password, punishing exactly the person prudent enough to check. Copying MailRepo directly is not available — its master lives in class state, whereas EdgeCase threads the password through `Database(password=...)`, `_key_cache` and the session — so verification covers the same need without a second unlock mode through the auth layer. `/recover/reset` now also warns before committing, for the remembered-it-halfway case.
- **Deliberate asymmetry**: a password change revokes the old password; using a recovery key does *not* revoke the recovery key. If a key has leaked, an attacker who used it must not be able to rotate it and lock the real owner out permanently.
- **`_key_cache.clear()` is load-bearing on the v3 rewrap paths**, not hygiene. The derived keys are identical either side of a password change, so a stale entry under the old password string would keep handing out working keys until restart — a revoked password that still opens the install, with the on-disk crypto entirely correct. Covered by a dedicated test.
- **`.rk_pending`** records that a key was issued but never acknowledged — never the key itself. Written *before* the commit point, and deliberately survives the `recover_if_interrupted` finalize path. Drives a persistent banner (fails closed) rather than a one-shot modal. This earned its keep on the first live run: a `url_for` inside the SSE generator raised *after* the migration committed, the key was discarded with the exception, and the flag carried the state forward.
- **Acknowledgement is a checkbox, not a typed key** (revised after Rick flagged the incoherence). Typing it back looked stronger than it was — the same page offers Copy to clipboard, so paste satisfied the check with the key never reaching anything durable — and the adjacent "I'll do this later" link read as a peer choice. Now matches MailRepo: one checkbox, Continue disabled until ticked, no escape hatch on the page, validated server-side. Copy / Download as .txt / Print ported from MailRepo's `recovery-key.js`.
- **Packaging manifest fixed and alarmed.** `setup_app.py` had accumulated three refactors' worth of gaps: the `core/db/` mixins, both blueprint packages, the crypto modules, and `argon2` — which, imported only inside `encryption_v2` and being a CFFI extension, would have failed at *login* in a packaged build that otherwise looked fine. First-party code is now declared as packages rather than an enumerated module list; `test_packaging_manifest.py` asserts the manifest still describes the running app (verified to fail when a package is removed).
- **Bugs found by testing, not by tests**: `url_for` inside the SSE generator (Flask pops the app context before the generator runs); an error handler that claimed "your data is unchanged" on *any* exception, including ones raised after commit; four new forms with no CSRF token (the test client does not enforce CSRF — now covered by a test that walks every template); and a regenerate route reachable only from the pending banner, so it vanished once a key was acknowledged.
- 138 new tests across `test_encryption_v3.py`, `test_migrate_v3.py`, `test_recovery_key_routes.py`, `test_csrf_tokens.py` and `test_packaging_manifest.py`, including both upgrade paths to an openable v3 with attachments verified byte-identical, crash injection at every phase rolling back to a clean openable original, and password-free recovery either side of the commit point. Suite 242 → 454, `ruff check` clean.
- `tools/reset_test_data.sh` added: restores the testing data directory from a pre-upgrade snapshot by *moving aside*, never deleting, and refuses to run against production, a non-testing path, a non-EdgeCase directory, a post-upgrade snapshot, or while a server holds port 8080.
- **Verified end-to-end on the testing instance** (2026-08-09): upgrade from ECC2, key display and download, checkbox acknowledgement, attachments, statement PDF with logo (the `assets/` half of the rekey), AI Scribe, recovery-key login and password reset, regeneration from Settings, non-destructive verification, and revocation of both the old password and the old recovery key.

### 2026-08-08 (Scribe: regional punctuation preserved symmetrically)
- **Follow-up (2:07 p.m.):** the new hands-off examples over-chilled — genuinely malformed "e.g" (missing period) stopped being corrected. Error case carved out explicitly in the same rule ("e.g" becomes "e.g.", keeping the writer's comma choice); verified live 8/8 across malformed, bare, and comma'd forms in both variants. Lesson #7 added to Architecture_Decisions: preservation rules chill adjacent corrections; carve out error cases with their own examples.
- **Proofread no longer Americanizes punctuation** (e.g. adding a comma after "e.g." — reported by Rick from production). The existing preservation rule covered spelling only; punctuation style fell under the proofread prompt's "fix punctuation errors" licence. Fixed via a both-direction example rule (Canadian "e.g." stays bare, American "e.g.," keeps its comma; serial commas untouched either way) plus a reinforcing line in the proofread prompt; our own system prompt's two "e.g.," Americanisms scrubbed. Verified live at temp 0.1: 10/10 across a Canadian and an American test note (variants preserved, planted typos still fixed). A "proofing language" Settings option was considered and deferred — see Architecture_Decisions.md ("AI Scribe Prompt Engineering"), which now records the full prompt-engineering lessons from the Gemma era.

### 2026-08-05 (per-client Payment Record + report wrapping)
- **Financial Report can now be filtered by client, producing a Payment Record** — the per-client payment history CRPO expects to be producible (gap spotted by Rick 2026-08-05 after the previous day's "is payment history part of the client file?" discussion). Client dropdown on the report page, grouped Active/Inactive so the working roster stays short. In client mode: income = the client's payments (matched by source file number OR the statement_id → statement entry → client chain), expenses = their refunds only (statement chain; refunds carry the file number in the payee, not source), business sections (expense categories, attachments) suppressed, summary relabelled (Payments Received / Refunds / Net Received), title "PAYMENT RECORD — Name (file number)", filename `Payment_Record_<fileno>_<range>.pdf`. Preview endpoint honours the same filter with relabelled preview. 3 new tests incl. a SQL-level check that the filter selects exactly the client's payment and refund; suite 239 → 242.
- **Report PDF text columns now wrap** via Paragraph cells instead of character truncation; long descriptions no longer paint over the adjacent column, and full text is kept (no more `...` on a CRA-facing document).

### 2026-08-04 (scheduler: Calendar cold-launch fix)
- **Scheduling no longer falls to .ics when Calendar isn't running and AppleScript's `launch` wedges.** Observed on macOS 26.5.2: Calendar had exited cleanly minutes before scheduling (unified log shows it chatty at 17:15, silent by 17:30, no crash report); against the not-running app, AppleScript `launch` no-oped, every attempt -600'd through the readiness poll, and the scheduler declared structural failure (the "Calendar not found" page — mislabelled, since the Counselling calendar was fine). One normal GUI launch cleared the wedge; mechanism unknown. Fix: shell-launch via `open -gj -a Calendar` (background, no focus steal, idempotent) before scripting; AppleScript launch + readiness poll retained as the second line of defence. Verified end-to-end from a fully-quit Calendar.

### 2026-07-19 (AI Scribe model swap: Hermes 3 → Gemma 4 12B QAT)
- **Gemma 4 12B QAT (Q4_0) is now the Scribe model**, replacing Hermes-3-Llama-3.1-8B, per the July 18 four-model bake-off (14/14 planted errors fixed, 2/2 traps passed, near-zero unauthorized edits vs. Hermes's June production record of rewrites and sanitization). One validated model, no picker; Hermes GGUF stays on disk as instant rollback.
- **llama-cpp-python 0.3.16 → 0.3.34** (Gemma 4 architecture needs mid-2026 llama.cpp). Staged as the rollback point: Hermes was verified working on the new bindings *before* the model swap, so reverting the model constants alone restores the old setup. `pyproject.toml`'s `[ai]` extra floor raised to `>=0.3.34` to match.
- **Prompt formatting now defers to the GGUF's embedded chat template** (`chat_format=None`, was `'chatml'`). Rendering the template with our real messages confirmed the thinking-off invariant: with `enable_thinking` unset, the template pre-fills an empty closed thought channel (`<|channel>thought\n<channel|>`), so the single-shot Scribe path can never activate reasoning mode. `STOP_TOKENS` replaced with Gemma 4's actual structural tokens (`<|turn>`, `<turn|>`, `<|channel>`) — belt-and-suspenders so no scaffolding token can stream into a note, and reopening a thought channel truncates generation.
- **Per-action temperature** (agreed 2026-07-18, deferred pending bake-off): proofread now runs at 0.1 for determinism; writeup/expand/condense keep the 0.3 default. `generate()` gained an optional `temperature` override; the decision lives in `_action_temperature()` in the AI blueprint.
- **Download integrity re-pinned**: new SHA-256 verified two ways (HuggingFace LFS metadata for `lmstudio-community/gemma-4-12B-it-QAT-GGUF` + independent hash of the local file — exact match). Download-size fallback copy updated ~5 → ~7 GB; settings UI strings updated.
- 3 new tests (`TestAiScribeConfig`): stop-token coverage of all structural/thinking tokens (the E4B lesson — no reasoning artifacts can reach a note), proofread-runs-cold, and default-temperature routing. Suite 236 → 239, `ruff check` clean.
- **Deliberate exclusions** (per the swap plan): packaged .dmg/.deb keep shipping Hermes until the v2 release train rebuilds them; no model picker; no Granite preset.

### 2026-07-05 (AI Scribe: per-change accept/reject in the review overlay)
- **Show Changes is now interactive.** Each contiguous AI edit renders as a clickable chunk, **accepted by default** (green, showing the AI's text); clicking rejects it (amber, showing your original) and clicking again re-accepts. A new **Apply N of M Changes** button reconstructs the result from the choices and puts it in the AI Result box, where the normal Keep Changes flow saves it. Built for the "the model went nuts today" case: veto the three overreaches, keep the rest.
- **Correctness rests on a tiling invariant**, not UI code: `/api/ai/diff` now returns char-faithful segments from a new `generate_diff_segments` (same word-level SequenceMatcher and tokenizer as before) whose `old`/`new` slices tile BOTH strings completely — so accept-all reconstructs the generated text byte-for-byte and reject-all reconstructs the original byte-for-byte (both also short-circuited to the exact strings in the UI). Mixed selections resolve `equal` runs to the user's ORIGINAL slice, so a whitespace-only difference the model made inside untouched text is never applied silently. Segments arrive as JSON and are rendered via `textContent` only (XSS-safe by construction; the old escaped-HTML mode is gone from the route).
- Known cosmetic quirk (documented in tests): when inserted text ends with the same words that follow it, SequenceMatcher may "slide" the chunk boundary; the highlight looks odd but reconstruction stays exact.
- `generate_full_content_diff` (the old read-only HTML renderer) is now unused by any route; left in place with its tests this commit — say the word and it goes.
- 8 new tests (`TestDiffSegments`): tiling invariants across realistic notes, weird whitespace, and `\r\n` endings; one-side-empty; merge behaviour; the exact mixed-selection reconstruction the UI performs. Suite 228 → 236, `ruff check` clean.

### 2026-07-03 (calendar AppleScript resilience: -600 retry + readiness poll)
- **Fixed a production flake:** creating an appointment failed with AppleScript error -600 "Application isn't running" *while Calendar was open*, dropping to the .ics fallback; an immediate retry succeeded. -600 is a transient refusal by Calendar's Apple-events interface (and also what a cold-launched Calendar returns before scripting is ready — the old fixed `delay 0.5` was a race).
- Two-part hardening in `add_to_calendar_applescript`: the script now **polls until Calendar answers a trivial query** (up to ~15s) instead of sleeping 0.5s after `launch`, covering cold starts; and the caller **retries up to 3× on -600 specifically** (2s apart) — safe because -600 means the event was never created, so no duplicate risk. Structural errors (calendar name not found, permissions) still fail straight to the .ics fallback. Also added a 60s subprocess timeout so a wedged Calendar can't hang the request.
- Suite unchanged at 228 (the AppleScript path shells out to macOS and isn't unit-testable), `ruff check` clean.

### 2026-07-02 (unsaved-changes protection extended to all entry forms)
- **The session form's leave protection now covers every entry form.** Supersedes the "deliberately excluded" note below: with the dirty detection proven in production via the Save-button work (no false-dirty reports), the remaining risk of the navigation guard was gone, and the inconsistency registered immediately in real use. `form-guard.js` now also arms, per guarded form: the beforeunload guard (tab close/reload, disarmed on submit and on Leave) and the in-page navigation modal (Cancel/Back, Prev/Next — capture-phase on window, stopping propagation so the base layout's liveness handler can't navigate first, exactly as session.js does). The modal markup is a new shared `components/unsaved_changes_modal.html`; its two CSS rules moved from session.css to shared.css. Session pages are untouched and keep their bespoke session.js version.
- **Create forms are now guarded too** (a half-typed new communication lost to a stray Cancel is the same loss as an edit), matching session behaviour where the guard runs in all modes. The dirty-state Save button remains edit-only: create forms carry `data-dirty-guard` and the modal but no `[data-dirty-save]`, so their Save stays enabled.
- Contract tests updated: edit forms assert guard + save gating + modal; create forms assert guard + modal and the ABSENCE of save gating. Suite 229 → 228 (the create-form parametrization covers 4 kinds instead of 5 — session no longer participates in the data-attribute contract at all), `ruff check` clean.

### 2026-07-02 (previous balance on statement PDFs)
- **Statement PDFs now carry the balance forward.** When the payer still owes on earlier statements, a summary block appears under the line items: Current charges / Previous balance / **TOTAL AMOUNT DUE**. No prior balance → no block; statements render exactly as before.
- **Display-only by design.** The portion's `amount_due` is untouched: payments, partial payments, and write-offs keep applying against each statement separately, so nothing is ever owed twice on the books. New `get_prior_outstanding(client_id, exclude_statement_entry_id, guardian_number)` in `ClientMixin` — the same Decimal math as `get_outstanding_balance`, but excluding the current statement and counting **only `sent`/`partial`** portions: a `ready` statement the client has never received is not a "previous balance" they've been ignoring, so two statements generated in the same batch never list each other. Guardian-scoped (NULL-safe `IS`): on a split statement each guardian's PDF shows only *their* prior balance, and "Current charges" is the portion's `amount_due` (this payer's share), not the statement total.
- **Computed at render time**: the PDF attached to the Communication entry freezes the figure as-of-send (the record), while a re-downloaded PDF shows the current truth.
- 6 new tests: 5 data-layer (exclusion of the current statement, of `ready` batch siblings, of paid/written-off; sent+partial arithmetic; guardian scoping) plus a real-ReportLab render proving both the with-block and without-block paths produce valid PDFs. Suite 223 → 229, `ruff check` clean.

### 2026-07-02 (pre-send email review modal)
- **Statement emails can now be reviewed and edited BEFORE anything is recorded.** Motivated by a real case: an underpaying client's email needed a custom note, but EdgeCase had already written the templated text into the Communication entry, forcing a manual paste-back to keep the record accurate. Clicking Send now opens a review modal (recipient shown, subject and body editable); the approved text is used verbatim for both the outgoing email (AppleScript or mailto) and the Communication entry — the client file always matches what was actually sent.
- **Send is now truly two-phase.** A new read-only `GET /statements/email-preview/<portion_id>` route composes the email with no side effects (no PDF, no Communication entry, portion stays `ready`); `mark-sent` accepts optional `{subject, body}` overrides and does all the recording. This also fixes a pre-existing wart: previously, clicking Send marked the portion sent and created the Communication entry even if the user then abandoned the Mail draft — Cancel in the modal now genuinely aborts. The recipient/template composition was extracted into shared helpers (`_load_portion_and_profile`, `_compose_statement_email`) used by both routes so preview and send can never drift. Generate-only (`skip_email=1`) and older callers posting no body are unchanged.
- 2 new tests: the preview route composes correctly and changes nothing (plus 404 on unknown portion), and mark-sent with edits stores the edited body verbatim in the Communication entry and echoes it to the frontend. Suite 221 → 223, `ruff check` clean.

### 2026-07-02 (dirty-state Save button for all entry edit forms)
- **The "No Changes" Save button behaviour, previously session-only, now covers every entry edit form** — communication, absence, item, upload, and the client profile. In edit mode the Save button starts disabled as "No Changes" and enables (with its normal label) only when the form actually differs from what was loaded; editing a field and restoring its original value reads as clean. Create forms are untouched (a fresh form is inherently work-in-progress).
- **Implementation: a small shared `web/static/js/form-guard.js`**, the save-button subset of session.js's dirty-tracking — snapshot-and-compare serialization (pickers write values without events), `pickers:ready` re-baselining, plus one new wrinkle: file-input filenames are serialized explicitly, because `URLSearchParams(new FormData(form))` renders every File as the constant `[object File]`, which would have made attaching a file to a locked communication/item/upload invisible to dirty detection. Forms opt in with `data-dirty-guard`; the button carries `data-dirty-save` and its active label in `data-dirty-label`. The script loads AFTER each page script so its load-time baseline snapshots after any programmatic form setup. **Deliberately excluded:** the beforeunload guard and leave-confirmation modal stay session-only (session notes are the expensive thing to lose, and that machinery has a documented misfire history — see session.js); session.js itself is untouched, so the hard-won locked-session behaviour carries zero regression risk.
- 10 new tests in `test_entries_forms.py` pin the server-rendered contract: every guarded edit form carries the data attributes + disabled "No Changes" button + script include; every create form carries none of it; profile (always effectively edit mode) always carries it. Suite 211 → 221, `ruff check` clean.

### 2026-07-01 (client-file balance summary)
- **The client file header now shows two at-a-glance financial figures: Unbilled and Outstanding.** Motivated by a real case — a client paid before being invoiced, and verifying the amount meant manually counting sessions on the profile (which got the wrong number, because "sessions × rate" isn't how the total is computed — per-client fees, consultations, items, and tax all differ). **Unbilled** is what a statement would bill right now; **Outstanding** is what's still owing on statements already sent. Kept deliberately as two separate figures since a client can have both.
- **No new money math.** `get_unbilled_total(client_id)` reuses the statement generator's exact `find_unbilled` predicate and fee resolution (locked, unbilled session/absence/item entries; excludes consultations, pro bono, zero-fee; items fall back to base_price, absences to base_fee), scoped to one client with no date bound — so the number equals what generating a statement would actually pick up. Unlike the bulk generation picker it does *not* exclude Inactive clients (on an individual file you still want to see what they owe). `get_outstanding_balance(client_id)` sums `amount_due − amount_paid` over non-paid/non-written-off portions via the `core/money` Decimal helpers. Both live in `ClientMixin` (`core/db/clients.py`).
- **Guardian-billed minors:** the unbilled figure is the full amount; the header notes it "splits across guardians on statement" rather than implying a single payer. The note uses the same condition the generator uses to create guardian portions (`is_minor` AND `guardian1_name`), so it never appears for a client who has aged out of guardian billing but still has a guardian name on the profile. Zero balances render muted so a real number stands out. Client-file only (one cheap query per file view; deliberately *not* added to the main client list, which would reintroduce the home-page N+1).
- Added `TestClientBalances` (10 tests covering the exclusions, the base_price/base_fee fallbacks, and partial/paid/written-off handling); suite 201 → 211, `ruff check` clean.

### 2026-06-20 (post-refactor bug hunt + ruff)
- **A static-analysis sweep (ruff) after the refactors found one real latent bug, now fixed.** `core/db/entries.py` (the extracted EntryMixin) raised `EntryLockedError` without importing it — a casualty of the database.py mixin split — so the locked-entry guard in `update_entry` would have thrown `NameError` instead of the intended exception. Latent because callers check the lock first, so the branch isn't normally reached. Moved the exception into a dependency-free leaf module `core/db/errors.py` that both `core/database.py` (re-exports it, preserving the public name) and `core/db/entries.py` import; added a data-layer regression test.
- **Upload audit-trail parity (real gap closed).** Editing a *locked* upload's description/date/time/content left no edit-history record, unlike every other entry type (which diff old vs new and log the changes). Added the field-diff logging to `edit_upload`, mirroring `items.py` (gated on `is_entry_locked`); a test confirms a locked-upload edit now appends one history entry.
- **Removed dead scaffolding from descoped features** — investigated each; none were bugs, and wiring them up would have *added* unrequested behaviour: reset `keep_ai_model` (frontend hardcodes true; reset never touches the models dir), `statement_number` (no such column — statements are labelled by description; also dropped the now-orphaned client lookup while keeping its `if not client_row: continue` existence guard), mark-paid `payment_type` and write-off `amount` (both derived from the real figures), and unused `entry_id`/`group_id` bindings (kept the side-effecting calls).
- **Added ruff to the toolchain.** Pinned `ruff==0.15.18` in `requirements-dev.txt` and the `[dev]` extra; `[tool.ruff.lint]` enforces the pyflakes `F` rules (undefined names, broken/duplicate imports, f-string errors) and ignores the two cosmetic codes (F401/F841) so `ruff check` is a clean, high-signal "did I break a reference?" gate that catches the class of bug above. Fixed 3 pre-existing F541 (placeholder-less f-strings) in `ai/assistant.py` for a clean baseline.
- Suite 196 → 201; `ruff check` clean.

### 2026-06-20 (post-split cleanup + About overlay polish)
- **Statements delivery dedup:** `download_statement_pdf` and `view_statement_pdf` were 93% identical (differing only in `as_attachment`); collapsed the shared body into a private `_serve_statement_pdf(portion_id, *, as_attachment)` helper, with the two routes now one-line wrappers (`delivery.py` 397 → 366 lines). Behaviour unchanged; the PDF smoke test exercises both wrappers.
- **`send-applescript-email` test coverage:** added three tests (stubbing `subprocess.run` so no `osascript`/Mail launches) — success path (asserts it shells out to `osascript` with the recipient escaped into the `-e` script), failure path (non-zero return surfaces `stderr` as `success=False`), and the temp-PDF cleanup (removes the private `edgecase-` temp dir). Also dropped the unused `db = get_db()` the blueprint split had blanket-inserted into that route; an AST sweep confirmed no other dead copies remain across the entries/statements packages. Suite 196 → 199.
- **About overlay:** credit line updated to "Coded by Claude Sonnet 4.5, Opus 4.5–4.8, and Fable 5"; cropped `logo.png` from a 480×480 square (the 462×139 artwork floated in ~340px of transparent vertical padding) down to its bounding box so it scales without dead space, set the modal logo width to 280px, and removed the redundant `EdgeCase Equalizer` `<h2>` since the wordmark is in the logo — moving the name into the logo's `alt` text so it stays present for screen readers.

### 2026-06-20 (statements.py blueprint split — last god-file)
- **`web/blueprints/statements.py` (1,078 lines, 9 routes) split into a `web/blueprints/statements/` package**, same blueprint-package pattern as entries. `common.py` holds `statements_bp` + the db handle (`init_blueprint`/`get_db`); routes are grouped by billing concern: `views` (the outstanding-statements index), `generation` (find-unbilled, generate), `payments` (mark-paid, write-off, plus the `_get_or_create_category`/`_get_or_create_payee` ledger helpers they use), and `delivery` (mark-sent, PDF download/view, applescript-email, plus `_private_pdf_dir`). Per-module imports were filtered from the originals via AST (so nothing is missed or mistyped). Blueprint name (`statements`) and all 9 route-function names preserved, so the endpoint set, the `/statements` url_prefix registration, and `app.py` imports are unchanged. Added a PDF-route smoke test (`/pdf`, `/view-pdf`) first to guard the move; repointed the mark-sent + PDF tests' monkeypatches to the new `delivery` module. Suite 195 → 196. **With this, all three large files (`database.py`, `entries.py`, `statements.py`) are split — no remaining god-files.**

### 2026-06-20 (entries.py blueprint split)
- **`web/blueprints/entries.py` (~1,924 lines, 16 routes) split into a `web/blueprints/entries/` package.** `common.py` holds the `entries_bp` blueprint, the db handle (`init_blueprint`/`get_db`), and the shared helpers (`safe_float/money/int`, `resolve_attachment_path`, `renumber_sessions`); eight per-type modules hold the routes (`profile`, `sessions`, `communications`, `absences`, `items`, `uploads`, `attachments`, `redaction`). Unlike the database.py mixin split, this is a blueprint, so the modules contribute routes to the shared `entries_bp` and read the db handle via `get_db()` (one `db = get_db()` line per handler). The blueprint name (`entries`) and every route-function name are preserved, so all `url_for('entries.<fn>')` template references and `app.py` imports (`entries_bp`, `init_blueprint`) are unchanged — the 16 `entries.*` endpoints are byte-identical to before. No behaviour change. Added `tests/test_entries_forms.py` (GET-form smoke for every create/edit form, guarding the endpoint contract); suite 185 → 195. Plan and execution record in `docs/Entries_Refactor_Plan.md`. (`statements.py` is the next optional candidate via the same pattern.)

### 2026-06-20 (database.py refactor Step 3 — the domain split)
- **`core/database.py` split by domain: 2,353 → 632 lines.** The former god-object is now a thin base class (`__init__`, `connect`, `_initialize_schema`, `verify_password`, `_check_foreign_key_integrity`, `_create_default_types`, `_migrate_typed_empty_strings`) that composes eight per-domain mixins in a new `core/db/` package: `SettingsMixin`, `ClientTypeMixin`, `ClientMixin`, `EditHistoryMixin`, `LinkMixin`, `EntryMixin`, `LedgerMixin` (payee + expense category + ledger), and `RetentionMixin`. Because the mixins all share `self`, cross-domain calls and `self.connect()` work unchanged, and callers still `from core.database import Database` — no blueprint or call-site changes. Done as 8 commits (one per domain), suite 185 green at every step. Verified after the split that all 62 public + 5 private methods are preserved with identical names and the assembled class instantiates and exercises every domain. No behaviour change — purely structural. (`entries.py`, ~1,924 lines, is the runner-up god-file and can get the same treatment later if desired.)

### 2026-06-20 (Step 2 follow-up — link-mutation coverage)
- **`tests/test_links_layer.py`** closes the last `database.py` coverage gap before the split: `test_edgecase.py` already covered `create_link_group`/`get_link_group`/`is_client_linked`/`get_linked_clients`, so this adds the mutating link operations — `update_link_group` (changes format, membership, and session duration), `delete_link_group` (unlinks all members), and `get_all_link_groups`. The other flagged seam, "backups/maintenance", is not part of `database.py` (it lives in the backup module and `migrate_crypto`, both already tested), so nothing was needed there. Suite: 185 passed. The data-layer net now covers every domain block in `database.py`; Step 3 is gated only on v2-crypto runtime.

### 2026-06-20 (database.py refactor Step 2 — route/integration test net)
- **Step 2 of the planned `core/database.py` refactor is complete: suite 152 → 182.** Route/integration coverage so the eventual domain split runs against a net that exercises the data layer end-to-end, not just in isolation. All additions are under `tests/` — no production code changed. New files: `conftest.py` (an authenticated Flask `client` fixture + a temp-file `app_db` fixture; it sets `app.config['db']`, calls `init_all_blueprints` so blueprint module-level `db` globals point at the test DB, and no-ops `validate_csrf` since flask-wtf 1.2.2 `csrf.protect()` ignores `WTF_CSRF_ENABLED`), `test_routes_smoke.py`, `test_entries_lifecycle.py` (session create/lock/no-op-save/amendment, redaction, consultation-exclusion numbering), `test_entry_types_roundtrip.py` (communication/absence/item/profile create→edit), `test_statements_lifecycle.py` (find-unbilled → generate → mark-paid full/partial → write-off for waived/uncollectible/billing-error → mark-sent with `ATTACHMENTS_DIR` redirected), `test_attachments_lifecycle.py` (upload→download→view→delete, hermetic in a temp root), and `test_routes_breadth.py` (every primary read-only page renders 200). Step 3 (the split itself) remains gated on the v2 crypto migration accumulating real-world runtime first.

### 2026-06-14 (data-layer test net + internal tidy)
- **Added `tests/test_database_layer.py` — 31 data-layer tests**, the safety net for the planned `core/database.py` refactor. Round-trip / behavioural coverage for methods the existing suite touched only indirectly: the client lifecycle (add/get/get_all with type filter and `is_deleted` exclusion, update with column whitelisting, search with wildcard escaping, `file_number_exists`, `get_profile_entry`, `get_last_session_date`), client-type CRUD including the system-type rename/delete guards, the PHIPA retention/deletion lifecycle (`archive_and_delete_client`, `get_deleted_clients`, `snapshot_retention_on_inactive`, `get_clients_due_for_deletion`), and the ledger queries (`get_all_ledger_entries` with filter + name joins, `get_ledger_entry`, `get_ledger_entries_by_date_range`). Full suite: 152 passed.
- **Internal tidy:** collapsed `migrate_crypto.py`'s two near-identical DB-rebuild functions (`_build_raw_keyed_db`, `_build_rekeyed_db_v2`) into one `_export_verify` helper with two thin wrappers — behaviour identical, covered by the existing migrate and change-password tests (−23 lines).
- The `core/database.py` refactor itself is now queued as the explicit next-up item in `EdgeCase_Project_Status.md`.

### 2026-06-14 (crypto v2 — first-migration fixes)
Three gaps surfaced and were fixed when the first real install migrated to v2:
- **Backups now include `.keyinfo`.** `get_all_backup_files()` captured `.salt`/`.secret_key` but not `.keyinfo`; on a v2 install the raw SQLCipher key is derived from the Argon2id salt inside it, so a backup without it would restore an unopenable database (also a prerequisite for the password-change rollback).
- **Backup verification keys the database copy with the raw key on v2.** `_verify_zipped_database()` opened the backed-up `edgecase.db` with the passphrase, which on a raw-keyed v2 database fails as "file is not a database" and discards the backup. It now mirrors `core.database`: the raw Argon2id-derived key when `.keyinfo` exists, the passphrase otherwise. Covers full, incremental, and pre-restore backups.
- **`core.encryption` reads and writes v2 files.** `decrypt_file_to_bytes()`/`encrypt_file()` were pure Fernet, so after migration every attachment, logo, signature, and statement PDF was unreadable and new files were written as v1. They now dispatch on the `0x02` prefix (v2 → Argon2id-derived file key via `encryption_v2.get_keys`, else Fernet) and write v2 when `.keyinfo` exists, fixing all callers at once. Leftover v1 files stay readable on a v2 install; v1 installs are unchanged.
7 tests across the three fixes; full suite 121 passed. A repo-wide scan confirmed no other v1 assumptions remain in normal operation — the only passphrase-only code left is the manual maintenance scripts `tools/audit_orphans.py` and `tools/audit_typed_columns.py`.

### 2026-06-14 (crypto v2 — password change, Stage 5)
- **The master-password change is now v2-aware.** On a migrated (v2) install, `change_password_progress` runs `migrate_crypto.change_password()`: it derives the old keys from the current `.keyinfo`, derives fresh keys from the new password under a new salt, takes a full backup, re-encrypts every file from the old file key to the new one (atomic per file), rebuilds the database under the new raw key as a separate verified file, and commits by swapping it in and writing the new `.keyinfo`. It reuses the migration's crash-safe machinery: a `.v2_migrating` marker (kind `rekey_v2`) covers the whole operation, and `recover_if_interrupted()` gained one additive branch — for a `rekey_v2` marker it finalizes vs. rolls back by comparing the on-disk `.keyinfo` salt to the marker's recorded new salt (still password-free; the v1→v2 recovery logic is unchanged). A crashed password change therefore always lands on cleanly-old-password or cleanly-new-password, never locked out. The route closes the live DB handle, runs the rekey, and forces a fresh login; on failure the runner has already rolled back. v1 installs keep the existing Fernet/passphrase flow untouched. 6 new tests (happy path, rollback, both recovery branches; the rollback test confirms the old `.keyinfo` is restored). Full suite: 116 passed.

### 2026-06-14 (crypto v2 — login-flow wiring, Stage 4b)
- **The v1→v2 migration now runs automatically at login.** `recover_if_interrupted()` is called at the top of `login()` (before any DB open; a password-free no-op when nothing is pending). After a successful password check on an existing v1 install, `login()` closes the DB handle, hands the password to a single-use server-side token (never the cookie — mirroring the password-change handoff), and renders an `upgrading.html` interstitial. That page opens an SSE connection to the new `/auth/migrate/stream` route, which runs `migrate_crypto.migrate()` (full backup → re-encrypt → rekey → commit, all crash-safe) then opens the now-v2 database, stores it, calls `init_all_blueprints`, and completes the login exactly as the normal path does. The stream route is in `require_login`'s allowed endpoints (it runs while `config['db']` is intentionally unset, gated by the token). On failure the runner has already rolled back to v1 and the page says so. First-run installs are created on v1 as before and migrate on their next login. 5 wiring tests (handoff single-use/expiry/bad-token; stream reachable-without-DB + tokenless error; login still renders). Full suite: 110 passed.
- **Caveat:** the change-password flow is not yet v2-aware (Stage 5). It assumes Fernet files + passphrase rekey, so it must not be used on a migrated install until Stage 5 lands.

### 2026-06-14 (crypto v2 — migration runner, Stage 4a)
- **`core/migrate_crypto.py`: the in-place v1→v2 migration runner**, with a crash-safe state machine — built and tested, but imported by no production path yet (wiring into the login flow is Stage 4b). Sequence: full verified backup (reuses `utils.backup`) → write a `.v2_migrating` marker → re-encrypt every v1 file in place (atomic per file, resumable via content-sniff) → build and verify the raw-keyed DB as a *separate* file (`integrity_check` + row-count parity, original untouched until it passes) → commit (atomic DB swap, clear stale WAL, then write `.keyinfo` as the commit point) → drop the marker. `recover_if_interrupted()` runs at startup needing no password: `.keyinfo` is written only after the DB swap, so its presence proves the migration reached commit (→ finalize), and its absence with a marker present means an interrupted run (→ roll back to the backup). No crash window can leave the user locked out — the result is always fully-v2 or cleanly-v1. The runner only touches files the backup also covers (all attachments + assets logo/signature), so rollback can always restore anything it changed. 5 tests: happy path, immediate rollback on failure, recovery-finalize, recovery-rollback, and detection; fast-KDF fixture keeps them quick. Full suite: 105 passed.

### 2026-06-14 (crypto v2 — dry-run harness + raw-key DB keying)
- **Dry-run migration harness** (`tools/migrate_crypto_dryrun.py`): copies a data root to a scratch directory and runs the entire v1→v2 migration there — re-encrypt every file, `sqlcipher_export` the database to a raw v2 key, and verify round-trips, integrity, row-count parity, and the key-info token — touching nothing live. Password read via getpass (never an argument). Validated on real data: 39 files migrated, 364 rows preserved across 13 tables, integrity_check ok, Argon2id derive 0.74s, PASS.
- **`database.py` now keys SQLCipher with the raw v2 key when a `.keyinfo` file is present.** It derives the key (Argon2id → HKDF, cached per password so the ~0.74s derive runs once, not per connection) and opens with `PRAGMA key = "x'…'"`. With no `.keyinfo`, the passphrase path runs exactly as before, so un-migrated (v1) installs are wholly unaffected — verified by the full suite still passing. `verify_password` checks the key-info verification token for v2 installs (no database open needed). New test opens a real raw-keyed database through `Database` and confirms the passphrase no longer opens it. Full suite: 100 passed.

### 2026-06-14 (attachment crypto v2 — primitives)
- **New v2 encryption module (`core/encryption_v2.py`), not yet wired into any production path.** First step of migrating attachment/asset/statement-PDF encryption from Fernet (PBKDF2-SHA256 / AES-128) to an Argon2id → HKDF → AES-256-GCM scheme matching MailRepo's design — using `argon2-cffi` for the Argon2id KDF (matching MailRepo; `cryptography`'s own Argon2id measured ~5× slower on the M4 — ~3.9s vs ~0.74s for identical params), with `cryptography` retained for HKDF/AES-GCM. Argon2id (256 MiB, t=6, p=1) derives a 32-byte master key; HKDF-Expand with domain-separated labels splits it into a raw SQLCipher DB key (for `PRAGMA key = "x'…'"`) and a file key. Files use wire format `[0x02][12-byte nonce][ciphertext+tag]` with the version byte bound into the GCM AAD. v1 Fernet tokens (urlsafe-base64, leading `g` / `0x67` on disk) and v2 blobs (`0x02` prefix) are unambiguously distinguishable, so both stay readable during migration. A versioned key-info file (`.keyinfo`: magic + Argon2id salt + verification token) is written alongside the existing `.salt`, which is left untouched so v1 files remain decryptable through the bake period. 16 unit tests added (round-trip across sizes incl. empty, version dispatch, wrong-key and tamper rejection, KDF determinism and salt-sensitivity, subkey domain separation, key-info round-trip and bad-magic). Full suite: 99 passed.

### 2026-06-12 (AI Scribe change review)
- **"Show Changes" on the AI Scribe screen.** After the Scribe generates (or whenever the result pane has content), a Show Changes toggle swaps the result pane for a read-only overlay marking exactly what changed against the original notes — deletions struck in red, insertions highlighted in green, word-level, including punctuation-only edits. Toggle back to keep editing; hand-edits invalidate the diff and it recomputes on next view; Keep Changes stays available while reviewing. The diff is computed server-side by a new full-text variant (`generate_full_content_diff`) of the same word-level engine the amendment history uses — full text, no truncation or context elision — served by `POST /api/ai/diff`, with note content HTML-escaped before markup per M17. Real-time diffing during streaming was considered and rejected: a diff against a partial stream marks all not-yet-generated text as deleted, which is noise.

### 2026-06-11 (silent validation failures made visible)
- **A blocked save now says why.** The session form's required selects are hidden by Choices.js; when one is invalid, the browser refuses to submit but cannot focus the hidden control to show its validation bubble — verified in headless Chromium to produce no bubble and no console output. The save button simply appeared dead. Submit-button clicks are now intercepted: an invalid form gets native validation bubbles when every invalid field is visible, or an in-app "Missing Required Information" modal naming the fields when any is hidden. Investigated after a report of "Save Changes needs two clicks" on a locked session — that exact symptom could not be reproduced with synthetic data (first click saves correctly in both jsdom and real Chromium on a valid form), so whatever field is invalid on the affected page will now identify itself instead of failing silently.

### 2026-06-11 (tab-close warning restored)
- **Native unsaved-changes warning on tab close/reload is back.** Deferred from 2026-06-10 once its three misfire causes were identified and fixed (form bound by id; baseline re-sync after async picker init; capture-phase guard preempting the disconnect handler). The guard prompts only when the form is genuinely dirty, and is disarmed on an un-prevented form submit and on the modal's Leave Without Saving — so it never stacks with the modal and never fires on a deliberate leave. Verified in the jsdom harness (real rendered page including base.html's inline scripts) across six scenarios: natural picker re-baseline, no false-dirty on untouched forms, prompt on dirty unload, modal-without-navigation on dirty in-app clicks, persistence after Stay Here, and silence after Leave.

### 2026-06-10 (locked-entry audit coherence)
- **Unsaved-changes protection on the session form (all modes)**: there was previously no guard at all — navigating away from a half-written session note via Cancel or Prev/Next lost it silently. Dirty state (snapshot comparison, see below) now gates in-app navigation with a custom Unsaved Changes modal (Stay Here / Leave Without Saving). Root cause of a long misfire chase: base.html's server-disconnect handler intercepts every same-origin link click in the document capture phase and navigates programmatically, so a bubble-phase guard could open the modal but never stop the navigation — the (interim) beforeunload warning was the only thing halting the page, surfacing as a native dialog stacked on the modal in every browser. The guard now runs in the window capture phase and stops propagation when dirty, so the disconnect handler never starts; clean clicks keep the normal liveness-checked navigation. Verified in a jsdom harness running the real rendered page including base.html's inline scripts. No tab-close/reload warning is registered (deliberate; the modal covers the in-app loss paths).
- **Fix: dirty detection bound the wrong form on edit pages.** The first cut selected `form[method="post"]`, but edit-mode pages render a second POST form first (the redact button component; HTML matches `method` case-insensitively), so dirty detection silently never fired on saved/locked sessions — exactly the pages that need it most. The entry form now has `id="session-entry-form"` and is selected by id.
- **Cancel relabelled "Back" on locked entries**: when reviewing a locked session there's nothing to cancel; the label now reflects that. New entries and drafts keep "Cancel".
- **No-change saves of locked sessions are now true no-ops**: clicking "Save Changes" on a locked session with no edits previously wrote nothing to the amendment history (already correctly guarded) but still bumped `modified_at` — leaving the record asserting a modification the amendment trail doesn't show. The route now returns without writing when the change set is empty.
- **"Save Changes" on locked sessions is disabled until the form is edited**: the button reads "No Changes" and activates when the form state actually differs from what was loaded (snapshot comparison in `session.js`, since the date/time pickers write values without firing events; restoring a field to its original value re-disables it). UI polish on top of the backend guard, not a substitute for it.

### 2026-06-09 (request-layer security)
- **Per-client session authentication enforced**: `require_login` previously gated only on the app-global unlocked database — `session['authenticated']` was set at login but never checked, so any cookieless request (another device in LAN mode, or any local process) had full access the moment anyone was logged in anywhere. The session marker is now required; each browser/device must present the master password to get its own session. Login already re-verifies the password by opening the database with it, so no change was needed there.
- **Host-header validation (DNS rebinding protection)**: localhost binding alone doesn't stop a malicious web page from rebinding its domain to 127.0.0.1 and making what the browser then treats as same-origin requests — which also bypassed the CSRF JSON exemption's safety rationale. A new first-in-line `before_request` rejects (403) any request whose Host isn't localhost/127.0.0.1/::1; LAN mode (`EDGECASE_LAN=1`) additionally admits private-range and Tailscale CGNAT (100.64/10) IP literals but never DNS names; `EDGECASE_ALLOWED_HOSTS` (comma-separated) covers e.g. Tailscale MagicDNS hostnames. Applies to every endpoint including login and static files.
- **LAN mode plaintext warning**: starting with `--lan` now prints a prominent warning that LAN mode serves unencrypted HTTP (master password and PHI cross the network in plaintext) and recommends Tailscale/SSH tunneling over localhost instead. `--lan` also now sets `EDGECASE_LAN=1` so the Host-validation layer sees one canonical signal.
- **AI model download integrity**: pinned the official SHA-256 of the Hermes 3 Q4_K_M GGUF (verified independently against HuggingFace's LFS metadata and a local copy). Both download paths verify before accepting the file — the blueprint's streaming download hashes incrementally during the stream (no second pass over ~5GB), and `download_model` hashes after `hf_hub_download`. Mismatches are deleted with a clear error.
- **`scribe_save` hardened against malformed JSON**: a request body of JSON `null` (or non-object) previously crashed with an AttributeError → 500; now returns a clean 400.
- **First request-layer tests**: 7 new tests exercise the Flask app via the test client (rebound-Host rejection incl. on the login page, localhost allowance, LAN-mode host rules, cookieless requests rejected while the DB is unlocked, JSON 401 for cookieless API calls, authenticated session passes). 77 tests total.

### 2026-06-07 (fifth batch — distribution support)
- **Startup migrations for distributed installs**: EdgeCase ships as source/.deb/.dmg, but the M2 foreign-key flip and H5 typed-column cleanup were validated only against this machine's database. Now: (1) FK enforcement is **conditional** — `PRAGMA foreign_key_check` runs once at startup; clean databases get enforcement, legacy databases with pre-existing orphans keep working without it plus a warning pointing at `tools/audit_orphans.py` (enforcement enables automatically at the next launch once clean). (2) Legacy `''` values in typed entry columns are **rewritten to NULL automatically at startup** (idempotent) — every install gets the cleanup, not just where `audit_typed_columns.py --fix` was run by hand. Two new tests cover orphaned-legacy-DB and empty-string-legacy-DB startup paths (70 total). Also confirmed: packaged installs (.dmg → `~/Library/Application Support/EdgeCase/`, .deb → `/opt` detection → `~/.local/share/EdgeCase/`) already use stable per-user data roots, so L1 needs no change for distribution; and `is_system_locked` has seeded Inactive since pre-1.0, so M10's flag-based retention sweep is safe on all installs. **Note: the published .deb/.dmg artifacts must be rebuilt to carry any of the June 2026 fixes.**

### 2026-06-07 (fourth batch)
- **AI Scribe lock enforcement (closes the M11 follow-up)**: AI Scribe is by design only available for unlocked drafts (the session form hides the button once locked), but the server routes never checked — a stale tab or direct URL could silently modify a locked clinical record with no edit history. `scribe_page` and `scribe_save` now refuse locked entries (403), and `scribe_save` no longer passes `allow_locked=True`, so the M11 DB-layer guard backs the route check. Locked-entry edits must go through the session edit form, which logs to edit history.
- **Backup→restore round-trip tests** (the review's "Testing assessment" recommendation): two end-to-end tests against an isolated temp data root exercise the real backup module — full backup → mutate DB + attachments → restore (asserts original data back, post-backup changes rolled back, stale WAL/SHM sidecars from H1 not carried over), and a full→incremental chain restore (asserts the incremental state restores exactly, including a file deletion that must not resurrect). Backup tests no longer count zero; 68 tests total.

### 2026-06-07 (third batch)
- **M2 complete — foreign key enforcement enabled**: `tools/audit_orphans.py` run against the production database came back clean (zero orphans across all 10 declared FK relationships; `PRAGMA foreign_key_check` clean), so `PRAGMA foreign_keys = ON` is now set on every connection. All delete paths verified child-first (ledger entry deletes, link groups, client archive/delete). Three new tests assert enforcement is live (orphan inserts and parent-deletes-with-children rejected); 66 tests total. Note: `tools/audit_typed_columns.py` found 9 legacy empty-string values in non-FK typed columns (pre-H5 data) — run it with `--fix` to rewrite them to NULL; they don't affect FK enforcement.

### 2026-06-07 (continued)
- **H3 — Single-guardian billing clarified**: For a minor with only one guardian, `guardian1_pays_percent` was computed but ignored (statements billed the full total). Hid/disabled the "Pays (%)" field in the profile form when there's no second guardian — the percent is only meaningful when there's a G2 to share the bill. Billing logic now matches the displayed intent.
- **H5 — Stop coercing `None` → `''` in entry writes**: `add_entry` previously stored empty strings in INTEGER/REAL columns, breaking range filters, ORDER BY, and `IS NULL` checks (notably the redaction lock's `if statement_id is not None`). Now preserves `None`, and additionally coerces `''` → `None` for the new `TYPED_ENTRY_COLUMNS` set when stray empty strings come in from form posts. Same coercion applied to `update_entry`. Added `tools/audit_typed_columns.py` to find/optionally fix any pre-existing `''` values in typed columns on the real DB.
- **M11 — DB-layer lock enforcement**: `update_entry` now raises `EntryLockedError` if the target entry is locked unless the caller passes `allow_locked=True`. All existing callers updated: user-edit routes already check the lock and log to edit history (now opt in explicitly); `renumber_sessions` opts in as a system invariant; AI Scribe save opts in (edit history for AI Scribe is a known follow-up). Future callers can no longer silently update locked clinical entries.

### 2026-06-07 (later)
- **Ledger reports — silent receipt-dropping fix**: `pdf/ledger_report.py` was resolving `att['filepath']` against the process working directory rather than DATA_ROOT (same root cause as C1/C2). In dev mode CWD happened to equal DATA_ROOT so the bug never surfaced; in desktop/installed mode receipts were silently skipped. Promoted `resolve_attachment_path()` to `core/config.py` as a single source of truth, imported by both `client_export.py` and `ledger_report.py`.

### 2026-06-07 (second batch)
- **Code review remediation — completion pass** (everything remaining in CODE_REVIEW.md except the M2 PRAGMA flip, pending the orphan-audit results, and three documented deferrals):
  - **M1 — Decimal money arithmetic** (with **L11** refund tax reversal and **M9** empty-IN guard): new `core/money.py` + `core/billing.py`; all monetary math is Decimal quantized to cents, storage stays REAL but only receives cent-exact values, comparisons use integer cents. The `<= 0.01` paid-status fudge is gone (99.99 against 100.00 is now correctly *partial*). Guardian percentage splits are per line item with the exact remainder to guardian 2, so statement PDFs sum exactly to portion amounts. Refunds reverse tax pro-rata instead of recording 0. 20 new tests exercise the real billing functions (odd-cent splits, explicit per-item amounts, exact-cent payment status, ten-dimes-pay-a-dollar, refund reversal). Decision documented in Architecture_Decisions.md.
  - **H2** — master password no longer round-trips through the session cookie during password change; server-side single-use token (5-min TTL) instead.
  - **H6/H8** — client deletion removes files only after the transaction commits and cleans up statement_portions/client_links/entry_links; multi-statement link-group writes roll back on error.
  - **H4/H7** — backup chains with a missing incremental are flagged broken and refuse restore; backups checkpoint the WAL themselves, integrity-check the zipped encrypted DB when a db handle is available, and include a leftover WAL file; pre-restore safety backups no longer hide each other (L2); legacy manifest entries resolve to the default backup dir (L3).
  - **M4** — CSRF now required for multipart/form-data (all senders already carried tokens); **M6** — entry edit routes verify client ownership; **M8** — login lockout keys on remote_addr, not spoofable X-Forwarded-For; **M16** — dev-server connection-leak teardown; **M17** — edit-history diffs HTML-escape user content; **L12** — friendly validation instead of 500s on empty names/malformed dates.
  - **M7** — decrypted statement/export PDFs now live in private 0700 temp dirs with randomized names and cleanup (desktop viewer dir cleaned at each launch); **M18** — desktop wrapper picks a free port, detects an already-running instance, and polls for server readiness; **M15** — AI generation holds the model lock for the whole stream; **L4** — per-password Fernet cache (~150× faster file ops after first).
  - **M13** — shared helpers for link-group fees, get-or-create payee/category, and currency formatting (PDF output byte-identical); **L15** — requirements.txt reconciled with pyproject.toml (+ requirements-dev.txt); **L16** — dead code removed; **L17** — only images/PDF/plain-text attachments render inline, everything else downloads; **L5/L14/L18, M10, L6-L9** — N+1 queries, LIKE escaping, verify_password leak, retention-type rename guard, double-submit guards, category-name escaping, picker listener leak, retention modal fix.
  - **Deferred with documented rationale** (Architecture_Decisions.md): L1 (data-root detection — the live install keeps data in the app folder; changing detection risks orphaning it), L13 (naive local-time timestamps — migration risk outweighs DST edge), M5 (home-page N+1 — performance-only, revisit with measurements). **M2 PRAGMA flip** remains pending the orphan audit against the real database.

### 2026-06-07
- **Code review remediation batch** (first pass from CODE_REVIEW.md; one commit per item):
  - **C1+C2 — PDF export attachments fixed**: Client-file exports were silently dropping every attachment — paths were rebuilt from the original filename instead of the stored UUID `.enc` path, and images were embedded without decryption. Exports now resolve `attachments.filepath` against the data root and decrypt before embedding; merged PDF attachments show their original filename on the header page.
  - **H1 — Restore safety**: `complete_restore()` now removes stale `edgecase.db-wal`/`-shm` sidecar files before copying the restored database, preventing SQLite from replaying old WAL frames into the restored file after a crash.
  - **M2 — FK orphan audit (audit only)**: Added `tools/audit_orphans.py`, a read-only script reporting rows that violate the schema's declared (but unenforced) FOREIGN KEYs, plus a `PRAGMA foreign_key_check` cross-check. The `foreign_keys=ON` flip is deliberately deferred pending audit results (see TODO above).
  - **M3 — Indexes**: Added `entries(client_id, class)`, `entries(ledger_type, ledger_date)`, `attachments(entry_id)`, and `statement_portions(client_id, status)` via `CREATE INDEX IF NOT EXISTS` in schema init — existing databases migrate automatically at startup.
  - **M12 — Atomic writes**: `encrypt_file()` and `save_manifest()` now write to a temp file and `os.replace()` instead of truncating in place; a crash mid-write can no longer destroy an attachment or corrupt the backup manifest.
  - **M14 — PDF crash on special characters fixed**: User-entered text (names, addresses, descriptions, payment instructions, attestation, attachment descriptions) is now XML-escaped before interpolation into ReportLab Paragraph markup. Previously a single `&`, `<`, or `>` in any field crashed statement/export/report generation.
  - **L10 — Shared JS utilities**: New `web/static/js/shared_utils.js` (loaded in `base.html`) consolidates `escapeHtml` (4 copies), textarea auto-resize (6 copies), the three-way fee calculation (6 copies), and the color palette; deleted dead `color_palette.js`. Page-level function names kept as thin delegates, so no template/handler changes.
  - All 43 automated tests pass; PDF fixes verified end-to-end against a test database (encrypted image + PDF attachments render in exports; statements/exports/reports generate with `&`, `<`, `>` in every user field).

### 2026-05-16
- **AI Scribe**: Refined Cancel button presentation. Removed the inline "Generating..." status indicator (which was causing column-width reflow) and replaced it with a dedicated Cancel button styled to match the action buttons, placed below them in the same column. Uses `visibility: hidden` to reserve layout space so action buttons no longer jump when Cancel appears or disappears.
- **AI Scribe**: Converted the "Loading AI model..." banner from an inline element to a centered modal overlay with dimmed backdrop. Previously the banner pushed page content down when shown and let it snap back when hidden; the overlay is now `position: fixed` so it never affects layout. The overlay also better reflects the actual user state — the page is unusable until the model loads.

### 2026-05-15
- **AI Scribe**: Added Cancel button to abort in-flight generation. Uses `AbortController` to terminate the SSE stream cleanly, releasing the model so a new action can be started immediately. Previously, hitting the bottom "Cancel" link navigated away but left the generation running on the backend, causing subsequent requests to hang waiting for the model lock.
- **AI Scribe**: Fixed pre-existing bug where the "Generating..." status indicator never appeared. The JS was using `classList.remove('hidden')` to show the status div, but the div was hidden via inline `style="display: none;"` and no `.hidden` CSS class exists. Switched to direct inline style manipulation.
- **AI Scribe**: Renamed bottom "Cancel" link to "Back" with standard styling (left-arrow icon, plain `.btn` class) to match the Back button convention used throughout the rest of the app.

### 2026-04-10
- **Security**: Added `Cache-Control: no-store` headers to attachment viewing and download endpoints. Prevents browsers from caching decrypted attachment content to disk. Decrypted attachments now exist only in memory during viewing/download.

### 2026-04-01
- **Scheduler**: Fixed natural language date parsing to prioritize explicit dates over day-of-week names. Previously, "Thursday April 9" would be interpreted as "next Thursday" (ignoring the explicit date). Now explicit month+day patterns are checked first, with day-of-week as a fallback.

### 2026-03-28
- **Scheduler**: Fixed AppleScript calendar integration failing when Calendar.app is not already running. The AppleScript now explicitly launches Calendar before attempting to create events, preventing the "Application isn't running" (-600) error.

### 2026-03-23
- **AI Scribe**: Updated system prompt to preserve clinician's language choices including profanity, slang, and colloquialisms. Previously, the model would sometimes substitute euphemisms (e.g., changing "shit" to "defecate") when proofreading notes that reflected client language. The prompt now explicitly instructs the model to respect the therapist's clinical judgment about what language to include.

---

## [1.0.0] - 2026-03-11
Initial public release.
