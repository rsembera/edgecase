# Outside review, December 2026

By ChatGPT, against `docs/Outside_Review_Brief.md`. Reports are kept as
delivered; what was done about each finding is in `CHANGELOG.md`.

**Part 1, backup and restore: all 16 defects and D1 reproduced and fixed on
2026-12-28.** On D1's open question, older backups whose order can only be
worked out from their dates are still offered, with the existing warning.

**Part 2, editing and locked entries: all 19 defects and the design concern
reproduced and fixed on 2026-12-28.** The report follows Part 1.

**Part 3, privacy in routine practice: both defects reproduced and fixed on
2026-12-28**, and the two guardians' statements now have different names.
Kept as they are, by Richard's decision: contact details in calendar notes
are there on purpose, so the client can be reached at need. Also unchanged:
the address and service on attendance reports. A Communication's files
always travel with it in an export.

**Part 4, billing, first pass:** by Gemini, which read the code but could not
run it. Second pass by ChatGPT, which did. Both are at the end of this file.

---

# EdgeCase Equalizer · Backup and restore review

28 December 2026 · Part 1 checkpoint · Commit `3a83c3e213d6fc09ab46dedbf15394521703825d`  
Every source reference below is relative to the root of that commit.

**Hold the release.** I saved a fictional client after preparing a restore. After logout and restore, the client was absent from the live database, the original full backup and the safety backup. In a separate test a successful incremental backup triggered pruning that left zero usable restore points.

**Six High, nine Medium and one Low defect.** I rated the data-loss cases High because each needed a second event, such as work after a restart instruction, a missing ZIP, a read error or a precisely timed write. I did not reproduce a Critical defect under the brief's ordinary-use threshold. The separate design concern also has a failing test.

**Fix order.** First prevent writes after the safety snapshot and make restore restartable. Then verify that a usable chain exists before extending it or pruning older copies. Finally make the archive, its hashes and its file inventory describe one consistent state.

## Defects

All findings below were reproduced by running the named tests. The test names refer to the companion Python file. Where the test forces a clock, error or interleaving, that proves the resulting behaviour, not its frequency in a running practice.

### 1. High · A client saved after restore preparation can disappear from every copy

**Where** — `utils/backup.py:1103–1104, 1135–1144, 1214–1235`, `web/static/js/backups.js:562–565`, `web/app.py:438–535`, `web/blueprints/clients.py:315–362`.

The safety ZIP is made before staging. The user sees a restart instruction but can continue saving records, including from another tab. The next startup overwrites those saves.

**Regression — `test_pending_write`.** With Manual Only, back up client A01, prepare that restore through Flask, add A02 through the normal form and confirm the database contains A02. Log out and complete the restore. I reopened all three encrypted databases. Each contained A01 and none contained A02. The loss is demonstrated without a crash.

**Fix.** Drain in-flight writes before taking the safety snapshot. Block new mutations across all sessions until restart or cancellation. Allow status, cancellation and logout. If continued work is intentional, detect changes and require a new verified safety snapshot before replacement.

### 2. High · A failed startup restore leaves mixed data and discards its retry state

**Where** — `utils/backup.py:1214–1286, 1304, 1358–1363`, `web/app.py:49–57, 335–337`.

Startup replaces the database before copying keys, attachments and assets. An exception triggers cancellation, which deletes staging. The app proceeds with the earlier database and later files. Only successful restores get the normal UI message.

**Regression — `test_restore_io_failure`.** Create an older snapshot, then add another client and an attachment. Prepare the older point. In a fresh process, inject an I/O failure copying the staged key file during the real startup import. The earlier database was installed, the later attachment remained, and both pending and unverified markers were absent. The safety ZIP survived. I did not establish permanent loss in this test.

**Fix.** Prepare and verify a complete replacement alongside the live data. Use a durable swap journal with rollback or resume on startup. Keep the old generation and staging until commit. If recovery fails, show a recovery screen before allowing normal use.

### 3. High · A missing full can turn a successful backup into deletion of the last usable chain

**Where** — `utils/backup.py:479–511, 679–696, 924–978, 1529–1573`, `web/cli.py:55–61`, `web/blueprints/backups.py:114–130`. Rules 8 and 10.

The writer chooses an incremental from the manifest even after the base ZIP disappears. The restore list correctly disables that new point. Retention still treats its chain as the newest and can delete the only intact older one.

**Regression — `test_missing_base` and `test_pruning_with_broken_newest`.** Create a 50-day-old full and a current full. Remove only the current full, change data, run backup and prune at one month. The incremental succeeded, the old full was deleted and no usable restore point remained. The first test isolates the same writer error in a custom folder.

**Fix.** Check the actual base and every required incremental before extending a chain. Start a full if any dependency is missing or unreadable. Independently require a verified, usable successor before deleting the last good chain. Keep both checks even if the writer is fixed.

### 4. High · A database-free safety ZIP can be offered for restore and accepted before rotation

**Where** — `web/app.py:29–39, 79`, `utils/backup.py:739–742, 884–902, 1159–1191, 1215–1217, 1254–1262`, `core/master_rotation.py:351–365`. Rules 9 and 11.

A fresh installation already has a Flask secret. Before first-run recovery that alone suffices to create a listed safety ZIP. Selecting such a point later leaves the current encrypted database in place while removing its key-info file. A separate safety backup may still permit recovery.

**Regression — `test_db_less_safety` and `test_no_database_restore`.** With only the startup secret present, create a safety backup. Both the restore list and rotation's recent-backup check accepted it. In a second test, restore that ZIP shape over a fictional v3 database. The DB remained and its key-info disappeared. The test exercised the rotation precheck only.

**Fix.** Treat an empty installation as having no practice to snapshot. Require a nonempty database for standalone restore points, including safety copies. Validate the fully replayed staging tree again before writing the pending marker or replacing anything. Permit individual incrementals to omit an unchanged DB.

### 5. High · An unreadable attachment folder becomes a recorded deletion

**Where** — `utils/backup.py:161–166, 178–187, 630–643, 664–667, 691–694, 1131–1133`.

On Python 3.14 the recursive glob skips an unreadable directory. The incremental writer interprets the missing inventory entries as deletions. A later restore then removes valid files inherited from the full backup.

**Regression — `test_attachment_scan_failure`.** Back up a nested attachment, then raise PermissionError only while scanning its parent directory. The source file still existed. The successful incremental's deletion list explicitly named it.

**Fix.** Walk with an error handler that propagates enumeration failures. Distinguish a missing optional directory from an inaccessible one. Abort before publishing any deletion list or advancing the baseline if the inventory is incomplete.

### 6. High · A full backup can record a hash for data it never copied

**Where** — `utils/backup.py:544–564, 591–594, 630–650`, `core/database.py:170–173`, `web/cli.py:49–55`.

The full writer copies the database, then reads the live file again for its hash. A commit and checkpoint between those reads can make the next backup skip a client absent from the ZIP. The archive itself passes integrity checking.

**Regression — `test_full_baseline_follows_zipped_bytes`.** Inject a committed client addition and checkpoint immediately after the ZIP writer reads the DB. Run another backup after the change, stage the newest point and open it. The live DB contained B02. The staged DB did not. This forces the exact ordering. The shutdown helper performs a checkpoint before entering the backup lock.

**Fix.** Capture a consistent SQLite/SQLCipher snapshot, pair it with the corresponding attachment inventory and hash the exact bytes archived. Use that same snapshot for incremental comparisons and writes. A checkpoint alone does not exclude a subsequent writer.

### 7. Medium · Reset can bring the deleted practice back on restart

**Where** — `web/blueprints/settings.py:658–750`, `web/templates/settings.html:981–992`, `utils/backup.py:1194–1216`, `web/app.py:49–52`.

Reset clears the live files and backup directory but leaves an already staged restore intact. That staged database is applied on the next startup.

**Regression — `test_pending_reset`.** Prepare a restore, submit a confirmed reset against the isolated test DB, and verify that the live DB is gone. Complete the pending restore. The old password opened the database and client A01 was back. No unauthorized reading was demonstrated.

**Fix.** Reject reset while a restore is pending, or explicitly cancel it and verify staging is gone before reporting reset success. Serialize the two operations.

### 8. Medium · A restore to an empty practice keeps later files

**Where** — `utils/backup.py:161–173, 1264–1283`. Rule 4.

A full taken before the first attachment has no attachments directory in the ZIP. Restoring it skips replacement of the live directory. Practice assets are also merged, leaving newer UUID-named files behind.

**Regression — `test_restore_empty_collections`.** Take an empty-collection full, add an attachment, a UUID-named asset and an application icon, then restore. Both later practice files survived and were selected for future backups. The icon survived as intended. No evidence showed that the old DB displayed the stray files.

**Fix.** Mirror the validated attachment set, including an empty set. Reconcile only known practice assets and preserve unrelated icons. Do this within the same recoverable swap as the database.

### 9. Medium · Failed staging can leave a partial copy or prevent the next launch

**Where** — `utils/backup.py:1106–1144, 1194–1199`, `web/app.py:49–56`. Rule 9.

An extraction failure leaves partial staging. The marker is written directly to its final filename. If interrupted, startup parses the incomplete JSON before reaching the restore exception handler.

**Regression — `test_partial_stage` and `test_restore_marker_write_failure`.** Simulate a full disk while extracting key-info. The staged DB remained with no pending marker. Separately interrupt the marker write after the first byte. A new process importing the app exited with JSONDecodeError.

**Fix.** Build in a unique temporary directory and clean it on failure. Publish only complete staging and an atomically written marker. Handle malformed markers at startup without touching live data or throwing away a prior valid restore.

### 10. Medium · Writing a backup can replace another backup catalogue

**Where** — `utils/backup.py:230–272, 420–449, 576–594, 1935–1937, 2086–2116`, `web/blueprints/backups.py:80–92`.

Recovery checks a folder's application stamp, while the writer accepts the folder and replaces its manifest. Even with EdgeCase alone, the first new backup after losing the local index can hide all earlier off-site points because discovery stops at the first usable manifest.

**Regression — `test_foreign_folder` and `test_offsite_history_after_recovery`.** A folder stamped for MailRepo was rejected by the reader, then restamped by the writer. In a separate EdgeCase folder, remove the local index, recover from the external sidecar, then back up there again. Both full ZIPs remained, but the scan returned only the second.

**Fix.** Reject incompatible destinations at settings time and again before writing. Preserve an existing same-app catalogue and reconcile validated local ZIPs before replacing it. Keep recovered paths scoped to the selected folder. Never import stored destination paths from an external manifest.

### 11. Medium · A failed off-site copy can miss its retry or be forgotten

**Where** — `web/cli.py:51–83`, `utils/backup.py:1627–1664, 1718–1750`, `web/blueprints/backups.py:114–122, 134–143`. Rules 6, 7 and 12.

The retry is inside the backup-frequency check. A second logout on the same day skipped it under Daily. Manual Back Up Now clears the previous error before checking whether there was anything to back up, so a no-change click can erase the retry without running the command.

**Regression — `test_command_daily_retry` and `test_command_manual_no_change`.** Have the command stand-in fail once and succeed next time. In both cases only one call occurred. The manual case also lost the pending flag. Every Session passed the matching control.

**Fix.** Keep pending copy work separate from a warning string and from the next scheduled backup. Retry at the promised session end. Clear the flag on confirmed success or explicit removal of the command.

### 12. Medium · Recording a command failure can lose a newer manifest update

**Where** — `utils/backup.py:33–41, 599–611, 691–694, 1718–1733`.

The failure recorder reads and rewrites the manifest outside the lock used by backup creation. When another backup finishes in between, the older manifest replaces the newer one.

**Regression — `test_post_failure_overlapping_backup`.** Pause after the error writer's read. Let a second thread finish an incremental, then resume. The ZIP existed, but its entry was missing from the saved manifest. The scheduling was forced.

**Fix.** Lock the complete read-modify-write operation. Use a common mutation helper for every writer, including the currently uncalled deletion helper. Keep the external command outside the lock.

### 13. Medium · Post-backup reporting can turn success into failure or hide a warning

**Where** — `web/blueprints/backups.py:110–153`, `web/cli.py:55–92`. Rules 5, 7 and 12.

A failure clearing an old warning after a manual backup returned HTTP 500 and skipped the command despite an indexed ZIP. On automatic backup, simultaneous pruning and command failures left only the command error for the next login.

**Regression — `test_post_backup_reporting_failure` and `test_both_warnings`.** Fail only the manifest save that clears an earlier warning. Assert the route still reports success and runs the command. Separately force both follow-up operations to fail and require both messages in the stored warning.

**Fix.** Separate backup creation from independently guarded follow-up operations. Accumulate all warnings and preserve the successful backup result even if saving the warnings fails.

### 14. Medium · Rotation's inspection deletes an existing damaged backup

**Where** — `core/master_rotation.py:351–361`, `utils/backup.py:699–724`. Rules 3 and 11.

The recent-backup check reuses verification that deletes a failed ZIP during creation. That cleanup also runs when inspecting an existing file. It removes the archive without removing the manifest entry.

**Regression — `test_read_only_verification`.** Truncate a synthetic full by its last 22 bytes. The rotation precheck correctly declined the file but also deleted it. I did not test salvageability.

**Fix.** Use read-only verification for existing backups. Only the creator should discard its own failed reservation. Report damaged files and preserve them for recovery.

### 15. Medium · Two destinations can share one chain ID

**Where** — `utils/backup.py:398–408, 496–504, 578–584, 864–868, 931–939`.

Name reservation is per directory, while the chain ID uses only whole seconds. Full backups in different folders within the same second are grouped together, and the later full replaces the first in the restore list.

**Regression — `test_same_second_different_folders`.** Freeze the clock, back up to folder A, change the database and back up to B. Both full ZIPs exist. Only one restore point is listed.

**Fix.** Assign an independent unique chain ID and persist it with the full and its successors. Preserve the timestamp for display and support existing IDs when reading older archives.

### 16. Low · Expired safety backups are skipped with just one normal chain

**Where** — `utils/backup.py:1513–1519, 1533–1535, 1575–1587`. Rules 5 and 8.

The early return protecting the sole normal chain also skips independent safety-copy cleanup.

**Regression — `test_safety_retention_one_chain`.** Create one healthy chain and a safety ZIP dated 60 days ago. Add an incremental and prune at one month. The expired safety ZIP remained.

**Fix.** Scope the one-chain guard to ordinary chains. Prune expired safety copies separately once a usable ordinary chain is confirmed and no active recovery depends on them.

## Design disagreement

### D1. High consequence · Filename reconstruction cannot establish chain continuity

**Where** — `utils/backup.py:1966–1979, 2012–2048, 2108–2116, 2136–2168`, `web/templates/restore.html:364–384`, `web/blueprints/auth.py:1138–1150`. Rule 10.

I understand the reason for fallback. If the manifest disappears, the surviving ZIPs may be the only route back. The UI does warn that it inferred the sequence. But dates alone cannot tell a practitioner whether an incremental in the middle is missing, even with one computer and one backup directory.

**Confirmed — `test_reconstruction_gap`.** Take a full, add an attachment in the first incremental, then make a database change in the second. Remove the first incremental. With a manifest the second is correctly marked broken. Remove the manifest too and the very same second incremental becomes selectable, passes ZIP checks and stages without the attachment.

**Recommendation.** Give each new archive a chain ID, sequence number and predecessor identifier, and check continuity during discovery and staging. Preserve standalone full recovery. For old archives with unverifiable continuity, offer a separate salvage workflow into an isolated copy with an explicit missing-data warning. A valid CRC cannot establish that an archive is present.

## Questions

No questions block the fixes. One product decision remains for legacy recovery. Should a user be able to promote an unverifiable salvage copy to the live practice after reviewing it? My recommendation is to require a separate explicit decision and retain the original practice until the replacement has opened successfully.

## Backup Rules cross-check

The results below concern the reviewed functional paths. A passing case does not certify every input or failure mode.

| Rule | Observed behaviour |
|---|---|
| 1 · Deleted paths | Existing refusal tests passed. The staging path validates the lists before taking a safety copy and applies deletions per ZIP. |
| 2 · External manifests | Checked the folder override and fallback tests. The write-side ownership mismatch is in 10. |
| 3 · Deletion | The filename checks in pruning and the deletion helper passed their tests. The rotation inspection in 14 removes an existing archive. Reset has separate cleanup code. |
| 4 · Known files | The supplied copy-scope test passed. Empty sets and later practice files diverge in 8. |
| 5 · Pruning | Manual and automatic creation both call pruning. Settings-only and no-change cases passed. See 13 and 16 for exceptions. |
| 6 · Command result | Exit, launch and timeout tests passed. Retry handling differs in 11. |
| 7 · Independent follow-up | See 12 and 13. A follow-up can lose a catalogue update, hide a warning or skip remaining work. |
| 8 · Newest chain | Age comparisons passed. The newest listed chain can be unusable, as demonstrated in 3. |
| 9 · Safety and staging | A safety copy normally precedes extraction. See 1, 2, 4, 7 and 9 for gaps before and after that point. |
| 10 · Missing links | A known gap is blocked in both restore flows. See 3 and D1 for writing past gaps and losing the evidence of a gap. |
| 11 · Verification | ZIP checks and v1/v2 database tests passed. SQLCipher checks require a DB handle and a database member. Empty safety copies, inventory and snapshot consistency still matter. See 4–6 and 14. |
| 12 · Failed automatic backup | The standard persistence and display tests passed. The home page reads the warning at `web/blueprints/clients.py:284–292`. See 11–13 for cases a single warning cannot represent reliably. |

## Evidence and coverage

**Source.** The chat attachment could not be materialized. I used the matching review ZIP in Downloads, extracted it into a private temporary directory and read the outside brief first. HEAD matched the full commit above. The supplied diff was byte-identical to `git diff v2.0.4 HEAD`. The extracted working tree matched the tracked content before and after testing with Git's file-mode comparison disabled because ZIP extraction omitted executable bits. No repository files were edited. I used synthetic records in isolated data directories and made no connection to an actual practice database, remote backup service or home server.

**Ran.** macOS, Python 3.14.8, pytest 9.2.0, sqlcipher3 0.5.4 and cryptography 51.0.1. Online dependency installation was unavailable. I installed the relevant pinned wheels from the local package cache. The selected project tests also passed in a preliminary environment before matching the pins. For the final runs use a fresh clone root, a test environment and the companion file outside the repository.

```sh
python -m pytest -p no:cacheprovider -q -k 'backup or restore or disaster_recovery or logout_double_fire or timeout_double_fire'
python -m pytest -p no:cacheprovider -q /path/to/test_edgecase_backup_3a83c3e.py
```

- Project selection — **159 passed, 1,131 deselected**. The counts refer to this checkout and test environment.
- Independent checks — **23 failed as expected, 2 controls passed**, repeated with the same outcomes. Some tests isolate different consequences of one defect. The controls restored an intact encrypted chain with its attachment and retried a failed command under Every Session.
- I ran Flask test-client routes, the shared shutdown helper, real on-disk SQLCipher and ZIP operations, and fresh Python processes for startup failure cases. The tests use the project's reduced-cost test settings. The independent command tests used stand-ins, and timing and I/O tests use deliberate fault injection. The supplied command tests also ran local subprocesses.

**Read.** The brief and twelve rules, security overview, relevant architecture, history and prior review sections, backup changes since v2.0.4, backup selection, verification, manifests, retention, safety copies, staging and completion, recovery discovery, manual and automatic call sites, reset and the rotation backup precheck. I traced browser logout, timeout, CLI exit and desktop close to the shared helper. I checked the restore prompts and pending-state UI in source.

**Not reached.** No packaged installer, interactive browser or desktop window, actual cloud sync, power cut, live disk exhaustion, Windows or Linux run. No full test suite, general security assessment, independent review of the other applications, or end-to-end migration or rotation. This checkpoint stops before the wider editing, locked-entry, privacy, billing and AirLock design reviews. The separate AirLock server is excluded.

---

# EdgeCase Equalizer · Editing and locked entries

28 December 2026 · Part 1, second checkpoint · `3a83c3e213d6fc09ab46dedbf15394521703825d`

**Hold the release.** A clinician can correct a session note and its risk assessment, then unknowingly undo both by updating mood in another open copy. A locked session records this as a deliberate amendment. A draft loses the correction without a trace in its history.

**19 defects — 11 High, 7 Medium, 1 Low.** One additional design concern is separate. Multiple test cases cover some findings. High includes wrong amounts and loss or record damage that needs a second editor, a write failure or another unusual sequence. I treated missing defaults, inaccurate summaries and recoverable changes with the prior value still recorded as Medium. I did not establish a Critical case under that interpretation.

**What changed since v2.0.4.** I ran identical checks against both commits. One additional failure on this build isolates a false Upload amendment when the only new file fails to save (finding 3). The other 33 failing cases also failed on the tag. That includes the design check. Some details changed even when both builds failed. The new upload lock correctly enables history on normal saves, but the history can now commit before an edit succeeds.

**Fix first.** Make each save one operation, including its amendment, lock state and file references. Give each editor a revision to compare at save time. Before generating bills, reconcile every payer amount with the statement total and keep payment ownership independent of editable file numbers.

## Defects

Each finding below was reproduced at the named commit. Paths are relative to its root. The companion tests describe desired behaviour and fail on this build. JavaScript checks ran in Node with simulated form elements. Browser-specific behaviour is labelled separately.

### 1. High · An older editor silently undoes newer clinical changes

**Where** — `web/blueprints/entries/sessions.py:175–189, 205–227, 247–263, 342–369`, `web/blueprints/ai.py:385–408`, `core/db/entries.py:153–176`.

**Evidence — `test_two_open_editors`** (draft, locked, Scribe). Open the same session twice. Save “Updated plan” with risk changed from “none” to “ideation”. In the older form change only mood. Both ordinary saves succeed, leaving “First note” and risk “none”. The locked history records both changes in reverse. The draft has no history. Keeping an older Scribe result also replaced the newer draft text, although the risk field survived that path. No simultaneous requests or timing tricks were needed.

**Fix.** Include the loaded revision in the form and Scribe save. Compare and increment it in the same database operation as the edit. On conflict keep the user's text available and show both versions. A timestamp rounded to seconds cannot distinguish every save.

### 2. High · A failed session save can finalize the old draft or record a fictitious amendment

**Where** — `web/blueprints/entries/sessions.py:256–263, 357–369`, `core/db/edit_history.py:41–52, 64–89`, `core/db/entries.py:168–176`, `web/app.py:306–332`.

**Evidence — `test_failed_note_write_is_atomic`** (finalize, amend). A temporary database trigger rejected the content update. Reading from another connection showed the old draft had become locked. On an already locked session the text still said “First note” while the history said it had been revised. Request cleanup cannot undo an earlier commit.

**Fix.** Let one transaction own the read, content change, history and lock. Remove independent commits from the helpers used inside that transaction. Check the saved revision before changing anything.

### 3. High · A failed attachment save leaves part of the entry committed

**Where** — `web/utils.py:445–489`, `core/db/entries.py:78–82`, `web/blueprints/entries/communications.py:36–43, 146–161`, `items.py:62–69, 208–223` and `uploads.py:35–45, 126–145` in that same directory.

**Evidence — `test_multifile_creation`, `test_multifile_amendment`, `test_upload_failed_first_file_leaves_no_amendment`.** Force a file-write error on the second of two attachments. All three create routes leave an unlocked row and the first attachment. On edit, Communication and Upload keep the old text with history claiming the new text. Item keeps the new text. All three retain the first file without the expected file-addition history.

The final test isolates the new regression. Start with an Upload saying “Reviewed”. Enter “Correction” and fail the only new file. An independent read on this commit found “Reviewed” and a committed history line changing it to “Correction”. The tag kept “Reviewed” with no false amendment, because new uploads then remained unlocked.

**Fix.** Stage all files before publishing references. Commit the parent entry, file rows, history and lock together. Clean up staged files on failure and handle a restart between file placement and database commit. Keep the new upload lock.

### 4. High · A rejected file-number change still commits other profile edits

**Where** — `web/blueprints/entries/profile.py:94–100, 127–128, 318–358`, `core/db/clients.py:163–201`, `core/database.py:262`.

**Evidence — `test_duplicate_number_keeps_profile_consistent`.** Change E01's email and accidentally enter E02, which already exists. The response is HTTP 500. E01 keeps its number, but the new email, lock and history survive. The history claims the number changed to E02. The application logged a rollback.

**Fix.** Validate the proposed number first. Keep the uniqueness constraint and handle a collision as a form error. Commit client, profile, provider, wait-list and history changes together.

### 5. High · Reusing an edited file number puts one payment on two clients' records

**Where** — `web/templates/entry_forms/profile.html:95–97`, `web/blueprints/entries/profile.py:342–347`, `core/db/clients.py:49–61`, `core/file_numbers.py:61–69`, `pdf/ledger_report.py:82–102`.

**Evidence — `test_renumber_preserves_payment_ownership`.** Record $137 for E01 against its statement, renumber that client E03 in Profile, then use Add Client to create another E01. I generated and read both Payment Record PDFs. Each reported the same $137. The second client had made no payment. The allocation identifies the original client, but the old source string independently matches the new one. No PDF was sent.

**Fix.** Prefer explicit client and allocation relationships. Restrict legacy text matching to records without a reliable owner. Reserve former numbers while historical material refers to them, including during profile edits. Flag ambiguous old matches for review.

### 6. High · Repricing an item can leave more due than the statement total

**Where** — `web/static/js/item.js:177–198`, `web/blueprints/entries/items.py:123–138, 212–213`, `core/billing.py:86–90, 107–116`, `web/blueprints/statements/generation.py:289–291, 321–333, 360–374`.

**Evidence — `test_item_reprice`.** Create a $100 item split $50/$50. Edit the fee to $60. The edit script leaves the split alone and the server accepts it. Generating the statement produced a $60 total and two $50 amounts due. Explicitly changing the shares to $30/$30 worked.

**Fix.** Prompt for a new split on repricing. Validate exact cents on every save and independently require all payer amounts to sum to the total before generating a statement.

### 7. High · An unrelated note edit changes who pays for an item

**Where** — `web/templates/entry_forms/item.html:118–139`, `web/blueprints/entries/items.py:123–137`, `core/billing.py:86–96`.

**Evidence — `test_zero_item_share_survives_edit`.** On a 50/50 profile, assign a $100 item entirely to guardian 2. The saved zero for guardian 1 renders as blank. Resubmit the rendered values with only a note change. The blank becomes null, so the statement uses the profile split and charges each guardian $50.

**Fix.** Render an explicit zero as 0.00. Treat two blank amounts as an intentional return to the profile default. Reject incomplete pairs and record any change in allocation.

### 8. High · A zero-percent guardian can receive the entire charge

**Where** — `web/templates/entry_forms/profile.html:430–437, 489–494`, `web/blueprints/entries/profile.py:80–91`, `core/billing.py:72–80, 91–105`.

**Evidence — `test_zero_profile_share`.** A two-guardian profile stores 0% for the first guardian and 100% for the second. Generating a $100 session statement produced a single $100 portion for guardian 1. The percentage calculation substitutes 100 for zero. A 60/40 control generated the expected portions.

**Fix.** Apply defaults only to missing values. Preserve valid zeros through profile and item rendering, calculation and statement generation. Test both 0/100 and 100/0.

### 9. High · A configured paid consultation saves at zero

**Where** — `docs/Architecture_Decisions.md:217–232`, `web/templates/settings.html:773–805`, `web/static/js/session.js:159–175, 185–195`, `web/blueprints/entries/sessions.py:57–63, 229–237`.

**Evidence — `test_configured_consultation_fee`** (new, converted). Configure $40 and confirm the practice settings response returns $40. Both forms submit $40 with Consultation selected. Creation and conversion each store a zero fee and show zero unbilled. The documented fee source and Settings support paid consultations. The older test at `tests/test_edgecase.py:266–284` seeds a free consultation directly.

**Fix.** Honour the displayed consultation fee, including an intentional zero. If all consultations should be free, remove the paid option and show that rule before saving.

### 10. High · A pro bono session can enter the unbilled balance

**Where** — `web/templates/entry_forms/session.html:95–96, 165–186`, `web/static/js/session.js:231–243`, `web/blueprints/entries/sessions.py:57–76, 238–242`, `core/db/clients.py:402–417`.

**Evidence — `test_pro_bono_creation_matches_edit`.** The checkbox clears fees but leaves the inputs editable. Submit a new pro bono session with $100 entered after checking it. The balance becomes $100. Edit just the note and the balance falls to zero. This requires a nonzero fee after the checkbox change.

**Fix.** Share the zero-fee rule across creation, draft, finalization and amendment. Disable incompatible fee inputs and flag existing inconsistent records for review.

### 11. High · An empty first file field silently drops later selections

**Where** — `web/static/js/file-upload.js:25–39, 47–63`, `web/utils.py:433–447`, `web/templates/entry_forms/communication.html:157–160`, `item.html:207–210` and `upload.html:129–133` in the same directory.

**Evidence — `test_empty_first_picker`.** Submit an edit with an empty first file field and a selected file in the second. Communication, Item and Upload all return the usual success redirect with no new attachment. The common order of two files followed by an empty row works. I reproduced the multipart input at the route. Whether cancelling a replacement selection clears the first picker depends on the browser. The original source file is unaffected.

**Fix.** Skip empty rows individually, preserving each description's original index. Report the number saved and warn when it differs from the selection.

### 12. Medium · Correcting a consultation note can change its duration

**Where** — `web/templates/entry_forms/session.html:195–199`, `web/static/js/session.js:8–10, 159–175`, `web/blueprints/entries/sessions.py:212, 291–293`.

**Evidence — `test_consultation_note_preserves_duration`.** Open a saved 35-minute consultation with a 20-minute practice default. The real template renders 35. Running the settings callback in Node changes it to 20. A note correction submitted with that value stores 20, and the history records both changes. The previous duration is recoverable there.

**Fix.** Populate defaults on new forms or an explicit switch to consultation. Ignore a late response if the user has edited the fields or an existing consultation is being opened.

### 13. Medium · Two locked fields can change without an amendment

**Where** — `web/blueprints/entries/absences.py:122–135, 152–164, 201–206`, `web/blueprints/entries/items.py:128–143, 193–213`.

**Evidence — `test_absence_format_history`, `test_item_split_history`.** Clear Individual on an unbilled absence without changing fees, or move a locked item's split from $50/$50 to $70/$30. The new values persist with empty edit histories. These are accepted edits. The defect is the missing record of the change.

**Fix.** Compare the actual persisted format and both guardian amounts. Add a parameterized test that changes each editable field in isolation and checks the resulting history.

### 14. Medium · A meeting link disappears on the first profile save

**Where** — `web/templates/entry_forms/profile.html:282–286`, `web/blueprints/entries/profile.py:71, 324–327`, `core/db/entries.py:30–63`, `core/db/clients.py:106`.

**Evidence — `test_first_profile_link`.** Enter a meeting URL on a client's first profile and save. The database contains null and the reopened form lacks the link. The same URL persists when added on a subsequent edit. I rated this a missing scheduling default because it can be re-entered and no previously stored note is erased.

**Fix.** Include the field in the insert list. Round-trip the same profile fields on create and edit.

### 15. Medium · An empty item note becomes the word “None”

**Where** — `web/blueprints/entries/items.py:59, 137, 193–206`, `web/templates/entry_forms/item.html:148–150`.

**Evidence — `test_item_blank_note_roundtrip`.** Create an item with empty notes. The edit textarea renders “None”. Correct only the description, leaving the rendered text alone. The database now contains the four letters and history reports “Content: Added”.

**Fix.** Render null as empty and normalize both sides before comparing or saving optional text.

### 16. Medium · A one-guardian profile fails validation on a hidden percentage

**Where** — `web/templates/entry_forms/profile.html:366–374, 430–437`, `web/static/js/profile.js:239–252, 263–283, 318–330, 404–415`, `core/billing.py:72–77`.

**Evidence — `test_single_guardian_profile`.** Start from the blank percentage rendered for a new profile. Select Minor and enter one guardian. The actual profile script rejects submission with “Guardian percentages must equal 100%”. The percentage field is hidden unless a second guardian is selected. Billing already assigns the full amount to a single guardian.

**Fix.** Set a single guardian to 100% on both client and server. Validate entered percentages only when two guardians are active.

### 17. Medium · Failed profile validation removes the tab-close warning

**Where** — `web/templates/entry_forms/profile.html:9–12, 70`, `web/static/js/profile.js:360–369, 382–389, 409–416`, `web/static/js/form-guard.js:106–118`.

**Evidence — `test_profile_unload_guard`** (control and rejected save). Type a short phone number. Before any submit, the guard cancels a simulated unload. After Save, validation blocks submission and shows the phone error. The same unload event is no longer cancelled. Node confirmed listener behaviour. Actual closing and loss were not tested in a browser. The separate in-page Back modal was not implicated.

**Fix.** Disarm only on the successful submission path. The profile script calls native submit after validation, so coordinate that call with the guard. Keep the listener armed on every validation return.

### 18. Medium · Redacted sessions still inflate the file count and next number

**Where** — `web/blueprints/entries/sessions.py:90–98`, `web/blueprints/entries/common.py:93–109`, `web/blueprints/clients.py:457–459`, `web/templates/client_file.html:207–208`.

**Evidence — `test_preview_excludes_redacted`, `test_client_count_excludes_redacted`.** Redact the only session as misfiled. The new form previews Session 2 but saves Session 1. With one remaining session, the client header counts two. The stored numbering itself passed a separate renumbering check.

**Fix.** Share the same eligibility rule between numbering, preview and count. Keep the redaction marker visible in the file.

### 19. Low · Converting a session to consultation leaves its old number

**Where** — `web/templates/entry_forms/session.html:88–89`, `web/blueprints/entries/sessions.py:58–60, 233–237, 369–372`, `web/blueprints/entries/common.py:93–109`.

**Evidence — `test_consultation_has_no_number`.** Convert Session 1 to a consultation and add a regular session. Both rows retain number 1. The converted row displays “Consultation”. I found no duplicate charge resulting from the stale number.

**Fix.** Clear the number on conversion, just as on new consultations. Recalculate it if the entry returns to regular status.

## Design disagreement

**An amendment summary cannot reconstruct the original note.** The design emphasizes readable diffs (`docs/Architecture_Decisions.md:343–353, 866`). That is useful on screen. The same abbreviated text is the stored history. In `test_design_history_recovers_replaced_text`, replacing a long note left the deleted text ending at “word71…” and omitted its final marker. The current note was saved correctly. See `web/blueprints/entries/sessions.py:342–359` and `web/utils.py:135–179, 346–416`.

I would retain complete revisions or lossless changes, then shorten them for display. An intentional redaction must still remove the superseded content and history under the documented rule at `docs/Architecture_Decisions.md:1867–1872`. This is a product recommendation. I did not assume a particular legal retention requirement.

## Questions

- Should consultations support a fee as Settings and the architecture document indicate, or is the older free-only assumption authoritative? The current interface and stored amount disagree either way.
- Should a previously used file number ever be assignable to another person? Payment reporting needs stable ownership under either policy.
- Is reconstructing earlier signed-off text a requirement, or is a readable change summary sufficient? That determines whether the design concern belongs in the release criteria.

## Reproduction and coverage

I used fresh local Git clones made from the supplied review snapshot. Both working trees were clean after testing. All clients, attachments, reports and database files were fictional and isolated. The tests use the repository's Flask test client and temporary database fixtures. The temporary write-failure trigger runs only against a test database. The Scribe check uses an edited result without running a model. No live practice files, services or email were used.

| Run | Result |
|---|---|
| Selected project cases on `3a83c3e` | 174 passed, 2 skipped |
| Independent checks on `3a83c3e`, twice | 34 failed as described, 9 passed on each run |
| Same independent checks on `v2.0.4` at `f979689b9e37313c37c37ff6524e6b3407921c5e` | 33 failed, 10 passed |
| Independent failures on this build | 33 defect cases across 19 findings, 1 design case |

The nine passing checks cover a later meeting-link save, a normal locked amendment, a successful multi-file edit, billed-field retention, renumbering after redaction, draft finalization, the original unload guard, balanced repricing and a 60/40 split. They help distinguish these findings from a general failure to save or bill correctly.

Run the companion file **outside the clone** in a fresh Python process from the repository root with the project test dependencies and Node.js. I used Python 3.14.8 and pytest 9.2.0. The file imports this repository's fixtures and test helpers. Expected failures are ordinary assertions to make subsequent fixes visible.

```sh
python -m pytest -p no:cacheprovider -q --tb=short /path/to/test_edgecase_editing_3a83c3e.py
```

The selected repository run used the following command.

```sh
python -m pytest -p no:cacheprovider -q -rs \
  tests/test_entries_forms.py \
  tests/test_entries_lifecycle.py \
  tests/test_entry_form_scripts.py \
  tests/test_entry_types_roundtrip.py \
  tests/test_save_button_first_click.py \
  tests/test_profile_phone_format.py \
  tests/test_review_records_integrity.py \
  tests/test_request_rollback.py \
  tests/test_reflections_fold.py \
  tests/test_review_scribe_truncation.py \
  tests/test_scribe_sections.py \
  tests/test_attachments_lifecycle.py \
  tests/test_wait_list.py \
  tests/test_review_small_fixes.py::test_profile_save_with_no_date_of_birth_logs_nothing \
  tests/test_review_small_fixes.py::test_item_edit_rounds_money_to_cents \
  tests/test_review_small_fixes.py::test_uploads_lock_on_save_and_later_edits_are_logged \
  tests/test_review_currency_symbol.py \
  tests/test_file_numbers.py \
  tests/test_database_layer.py::TestClientLifecycle \
  tests/test_database_layer.py::TestEntryLock \
  tests/test_payment_record_filter.py \
  tests/test_edgecase.py::TestProfileFeeOverride \
  tests/test_edgecase.py::TestGuardianBilling \
  tests/test_edgecase.py::TestSessionNumbering \
  tests/test_edgecase.py::TestEditHistory \
  tests/test_edgecase.py::TestDateParsing \
  tests/test_edgecase.py::TestContentDiff \
  tests/test_edgecase.py::TestFullContentDiff \
  tests/test_edgecase.py::TestGuardianSplitRounding
```

**Limits.** Python Playwright was unavailable and the local Chromium process could not start under macOS permissions. Both first-click browser tests skipped. The Node tests exercise production scripts with simulated controls and events. They do not verify WebKit, picker cancellation, focus, browser prompts or the packaged desktop shell. The two-editor checks submit sequential snapshots. They do not measure the frequency of conflicts. Forced write failures show committed state after specific errors, not full crash recovery.

This checkpoint covers functional editing and record integrity. I followed billing only where a form edit affected a balance, statement, payer or Payment Record. It does not cover the full billing or privacy reviews, security testing, AirLock, packaged installers or the full project suite. The backup checkpoint remains separate.

---

# EdgeCase Equalizer · Privacy in routine practice

28 December 2026 · Part 1, third checkpoint  
Reviewed `3a83c3e213d6fc09ab46dedbf15394521703825d` against `v2.0.4` at `f979689b9e37313c37c37ff6524e6b3407921c5e`. All source lines refer to the newer commit.

**Keep the release on hold.** Two ordinary workflows produce a PDF that differs from what a practitioner could reasonably expect from the controls. The attendance issue is new since v2.0.4. The attachment count was already wrong on the tag.

**Two High findings.** The unexpected contents were confirmed in the generated documents. Disclosure to another person would require a further step, such as forwarding a document without noticing a footer or appendix. I rated that plausible sequence High. No document was sent, and this review establishes no actual disclosure.

**Until fixed**, turn off both fee and payment-status options for an attendance-only report. Check the service and address too. For a records release, inspect the completed PDF through the last page, including the attachment headers. Deselecting Uploads alone does not exclude documents attached to Communications.

## Defects

### 1. High · The attendance report can show dollar amounts with fees turned off

**Confirmed by generating and reading the PDF on both versions.**

The report form offers separate fee and payment-status controls. Its help text says turning fees off produces an attendance record without financial information. On the reviewed build, selecting status also brings back a monetary summary for an outstanding statement, even when the fee column is hidden.

**Where** — `web/templates/session_report.html:79–93, 192–208`, `web/blueprints/clients.py:827–832, 848–858`, `pdf/generator.py:974–1008, 1128–1134, 1282–1303`. The rationale for computing totals per statement is recorded in `docs/Architecture_Decisions.md:237–247` and `CHANGELOG.md:1358–1367`.

**Reproduction — `test_attendance_display_choices`.** Create one $145 session, generate its June statement and use the generate-only option. Leave it unpaid. In Client File → Report, select Sessions and the June date range. The four combinations produced the following output on this build.

| Include fees | Include payment status | What appeared |
|---|---|---|
| Off | Off | Date, service and duration. No financial columns or amounts. |
| On | Off | Fee and total of $145.00. |
| On | On | Fee, total, Owing and the statement balance summary. |
| Off | On | Owing plus **$145.00 billed, $0.00 paid, $145.00 owing** beneath the table. |

The last combination printed only the status label on v2.0.4. An unbilled control on the current build also printed only its label. The new balance paragraph explains the difference. The choice to compute a balance at statement level makes sense. The problem is displaying it when amounts were expressly omitted.

**Fix.** Require both fee and status selections before displaying a monetary summary. Keep status labels available independently. Describe both choices in the form and offer an attendance-only preset that clears both. Keep the four test cases and cover partially paid and settled statements as well.

### 2. High · The export summary omits attached documents from Communications

**Confirmed by comparing the Calculate response with each PDF on both versions.**

The preview counts attachments only for Upload entries. The PDF builder also includes attachments from Communications. The page hides the attachment count when the preview returns zero. A practitioner can therefore see one Communication with no attachment indication, then generate a document containing a whole statement.

**Where** — `web/templates/export.html:104–112, 143–146`, `web/static/js/export.js:159–176`, `web/blueprints/clients.py:977–991`, `pdf/client_export.py:713–767, 982–993, 1045–1052, 1083–1109`. The statement workflow creates the Communication and copies its PDF in `web/blueprints/statements/delivery.py:170–184, 192–225, 241–252`.

**Reproduction — `test_preview_matches_appended_documents` and `test_preview_includes_generated_statement`.** Attach a one-page letter to a Communication and a one-page form to an Upload. Calculate the all-time export and generate it with the same selections. The tests read the actual appended page text, so mentions of filenames alone do not count.

| Selection | Preview attachments | Documents in the PDF |
|---|---:|---|
| Uploads only | 1 | 1 form |
| Communications only | 0 | 1 letter |
| Both | 1 | 2 documents, the letter and form |
| Communications only, after generating a statement on a fresh file | 0 | 1 complete statement |

The final case uses the application's own generate-only path. The three-page export contained the Communication, an attachment heading with the original filename and the statement showing the synthetic client's name, address, service and $145 fee. It required no manual file upload.

**Fix.** Build one list of records and supporting documents for both Calculate and Generate PDF. Identify each attachment by its parent, date and display filename. Distinguish embedded images, appended PDFs and references that cannot be included. If the selection changes between preview and generation, show the revised contents before release.

## Design disagreements

These are product choices. I would change the defaults or presentation without counting them as additional defects.

### Calendar contact details deserve an explicit choice

The design deliberately puts contact details in event notes for the therapist's convenience (`docs/Architecture_Decisions.md:802–815, 836–848`). With an empty Notes box, both generated calendar files contained the preferred email plus cell, home and work numbers. The event title used the file number and modality. The video version included the meeting link in URL and Location. Neither fixture created an attendee.

A file-number title is useful, but a practitioner deciding which calendar to use also needs to see the event body. Offer “No contact details”, “Preferred contact only” and “All contacts”, defaulting to none. Preview the actual event. The Apple Calendar path uses the same contact string by inspection. I did not launch Calendar.

**Evidence** — `test_inventory_calendar`, `web/blueprints/scheduler.py:85–118, 144–162, 202–208, 408–429, 486–495`, `web/templates/schedule_form.html:156–170`.

### Distinguish the two guardian PDFs at download time

For a $145 session split 60/40, the two statement PDFs correctly addressed the fictional guardians at their respective addresses for $87 and $58. Both email previews selected the expected addresses. Both downloads suggested the identical filename, `Statement_EX701_20261228.pdf`. The same behaviour appeared on the older tag. I observed neither an overwrite nor a misdirected email.

Use a neutral portion identifier in the suggested filename, and show the intended payer and amount beside the attachment in the review screen. Avoid adding a person's name to the filename.

**Evidence** — `test_inventory_guardian_statements`, `web/blueprints/statements/delivery.py:63–89, 160–162, 320–336`, `pdf/generator.py:270–292`.

### Make the document's purpose clear before generation

The clinical export opens with all time and all six categories selected. That fits a complete transfer. A narrow request deserves a visible summary of what else travels with each category. For an attendance letter, I would make the home address optional and show the service label before generation.

| Ordinary output tested | Contents observed in the fictional example |
|---|---|
| Session-only clinical export | Client name and file number, date, time, duration, service, clinical assessment, current narrative and amendment text including prior wording. |
| Full clinical export | Six entries produced ten pages, including an emergency contact, profile details, both appended documents and their original filenames. |
| Attendance report, both financial options off | Client name and home address, date, service, duration, attestation and signature label. Neither narrative appeared. |
| Payment Record | Client name, file number, period, payment line, payor reference and totals. |
| AirLock intake and consent renderers | The intake included submitted contact and guardian fields. Both PDFs showed typed signer, agreement, received time and invitation reference. The consent included its version and terms. Only local rendering was exercised. |

**Evidence** — `test_inventory_clinical_export`, `test_inventory_export_all`, `test_inventory_session_report`, `test_inventory_billing_documents`, `test_inventory_airlock_paperwork`. See `web/templates/export.html:44–104`, `pdf/client_export.py:389–403, 605–658`, `pdf/generator.py:1080–1085, 1151–1191`, `web/blueprints/ledger.py:677–709`, `pdf/airlock_records.py:55–102, 133–143`.

## Questions for the owner

- Should a clinical transfer offer a separate choice for supporting documents, or should the selected entry always travel with its attachments? Either choice needs an accurate preview.
- Should the attendance preset include a home address or practice-specific service name by default? The present report prints both from the sample record.

## Verification and limits

| Run | Result |
|---|---|
| Selected repository tests, current build | 52 passed |
| Independent checks, current build, two runs | 14 passed and 4 failed each time |
| Identical checks, v2.0.4 | 14 passed, 3 failed, 1 skipped because the AirLock PDF module was absent |

Three failures cover the same attachment-count defect. The fourth covers the new attendance behaviour. The passing inventory checks describe the present product. Adjust them when deliberately changing a default.

The selected tests covered export attachments, payment labels, provider details, Payment Records, Scribe section handling, report temporary-file conventions, stored attachment names, disposal and redaction. In particular, disposal retains an archive entry with file number, full name, contact dates and retention/deletion dates (`core/db/retention.py:230–242`). The archive is identifiable. The earlier editing review's file-number reuse finding remains separate and is not counted again.

The review used fresh local clones, fictional data and the repository's isolated Flask fixtures. I read the PDFs with pypdf and inspected generated calendar text. I used email previews and the generate-only statement action. No email, calendar event or real practice data was used externally. Both Git working trees remained clean.

**Scope.** This is a functional privacy review of ordinary document choices and data handling. It does not establish legal compliance or cover adversarial security testing, production storage, network behaviour, live email delivery, operating-system caches, the packaged desktop shell, a running language model or the AirLock server. The Scribe checks cover text sectioning only. This is not a security sign-off.

### Reproduce

Keep the companion file outside a clean checkout. From the repository root, with the project test dependencies installed, run each command in a fresh process. I used Python 3.14.8 and pytest 9.2.0. The first command prints the synthetic selections and extracted text.

```sh
python -m pytest -p no:cacheprovider -q -s --tb=short /path/to/test_edgecase_privacy_3a83c3e.py
python -m pytest -q -p no:cacheprovider -rs \
  tests/test_client_export_attachments.py \
  tests/test_report_payment_status.py \
  tests/test_provider_on_documents.py \
  tests/test_payment_record_filter.py \
  tests/test_scribe_sections.py \
  tests/test_report_temp_privacy.py \
  tests/test_attachment_filename_privacy.py \
  tests/test_retention_disposal_sweep.py \
  tests/test_review_records_integrity.py::test_redaction_removes_history_and_attachments
```

---

# EdgeCase Equalizer · Billing, first pass

28 December 2026, by Gemini, from commit `f4f93fe`. It read about half of the
billing code (not the ledger, the reports or the PDF generator) and could not
run it. Its tests were run here on `19ded85`. Summarized rather than kept as
delivered.

| # | Claim | Outcome |
|---|---|---|
| 1 | A credit item's tax is ignored, so a statement records too much tax | **Real, fixed.** Worse than claimed: the PDF's total was too high as well |
| 2 | Find Unbilled adds up in floating point | **Real, fixed.** The page rounded it, so it never showed |
| 3 | An absence or item with a base price and a $0 total is billed at the base price | **Cannot happen through the forms:** a total of 0 sets the base to 0. The fallback is for old entries |
| 4 | Reversing a payment on an unsent statement marks it sent | **Wrong.** An unsent statement takes no payment |
| 5 | Marking a statement sent twice files a second Communication and PDF | **Real, fixed** |
| 6 | Two guardians' payments can add up to a cent more tax than the statement's | **Real, fixed.** Still true: when only one guardian's share holds the taxed item, tax is spread over both by amount, so it can fall in the wrong period if they pay in different ones. The total is right |
| 7 | Several part payments can miss the statement's tax by a cent | **Real, fixed** |
| 8 | A session with a total and no base price is recorded as all tax | **Cannot happen through the forms:** the base is filled in from the total |
| 9 | Writing off as a billing error strands a part payment or applied credit, and the client is charged twice | **Real, fixed.** The most serious |
| 10 | Writing off as uncollectible books a Bad Debt expense for income that was never booked | **Real, fixed.** Richard decided: nothing is booked. Old entries are left alone |

---

# EdgeCase Equalizer · Billing, second pass

28 December 2026, by ChatGPT, from commit `f4f93fe`, running the code. Its
file of 36 tests was run here on `f2f1067`, after the first pass's fixes: 14
failed. Its tests are kept in `tests/test_outside_review_billing_2.py`.

| # | Rating | Finding | Outcome |
|---|---|---|---|
| 1 | High | Correcting a part-paid statement loses the payment | Fixed in the first pass |
| 2 | High | Reversing a payment revives a cancelled statement | Fixed in the first pass for corrected statements; fixed now for the other write-offs |
| 3 | High | A guardian who owes $0 blocks a correction | **Fixed** |
| 4 | High | Changing the split changes a statement already generated | **Fixed** |
| 5 | High | Removing the second guardian leaves an old item split on the PDF | **Fixed** |
| 6 | High | A credit's tax stays on the bill | Fixed in the first pass |
| 7 | High | A bad debt shows as a refund on the Payment Record | Fixed for new write-offs in the first pass, for old ones now |
| 8 | High | Ticking Consultation early saves a paid one as free | **Fixed** |
| 9 | High | An item or absence with only a base price prints as $0 | **Fixed.** Needs an entry the forms no longer make |
| 10 | Medium | The forms round half a cent down | **Fixed** |
| 11 | Medium | Tax collected can be a cent out | Fixed in the first pass |
| 12 | Medium | Two guardians' item tax can lose a cent on the PDFs | **Fixed** |
| 13 | Medium | An equal credit can leave a guardian a cent out and block billing | **Fixed** |
| 14 | Medium | To-date figures include future entries | **Fixed** |
| Design | | Whose tax has been collected? | **Changed as suggested:** each guardian's payment carries the tax on their own statement |

---

# AirLock · Functional review

28 December 2026, by ChatGPT, from AirLock `690d3c2` and EdgeCase `22240b4`,
running both. It declined to look for security weaknesses. All thirteen
findings reproduced. Its tests are kept in
`tests/test_airlock_outside_review.py`.

| # | Rating | Finding | Outcome |
|---|---|---|---|
| 1 | High | Replacing an expired link deletes forms EdgeCase hadn't collected | **Fixed,** and for revoking and dismissing too |
| 2 | High | On a link longer than 30 days, a form can be removed and the client still told all is received | **Fixed** (server): the link asks for it again |
| 3 | High | A correction sent after a lost reply is dropped behind a success message | **Fixed** (page): the client is told it wasn't sent |
| 4 | Medium | A long multi-line answer blocks the import | **Fixed** |
| 5 | Medium | A Chinese name is black boxes on the signed PDFs | **Fixed** on every PDF, for any alphabet |
| 6 | Medium | Both PDFs carry the later form's time | **Fixed** |
| 7 | Medium | "Don't text me" leaves text as the preferred method | **Fixed** |
| 8 | Medium | Consent wording can be saved that no client can send back | **Fixed:** refused when it is saved |
| 9 | Low | A cut-off reply strands the page | **Fixed** (page) |
| 10 | Low | Rejecting the second guardian's name still adds one | **Fixed** |
| 11 | Low | A failed write leaves a partial file | **Fixed** |
| 12 | Low | Forms can stay up to an hour past 30 days | Removed at 30 days rather than after; still checked hourly, and the README says so |
| 13 | Low | The service won't start on an IPv6 private address | **Fixed** (server) |

---

# AirLock · Security review

28 December 2026, from AirLock `690d3c2` and EdgeCase `22240b4`. Two separate
reviews: **F**, by Fable (Claude, started without this project's history), which
ran the code and wrote 43 tests; **G**, by Gemini, which read 26 files. Neither
rated anything High. Fable also rebuilt `mlkem768.js` from its pinned packages
and got the same file, byte for byte, and judged the way the two secrets are
combined sound. 40 PIN guesses at once stopped at five.

| By | Rating | Finding | Outcome |
|---|---|---|---|
| F, G | Medium | A form opens with any key EdgeCase holds, so a new link can be moved to an old P-256-only key | **Fixed** |
| F, G | Medium | A long answer can't be imported | Fixed with the functional review |
| F | Medium | A first name can run as script on Manage Links | **Fixed** |
| G | Medium | Import doesn't check that the forms are the ones reviewed | **Fixed** |
| G | Medium | Imported PDFs are on disk unencrypted for a moment | **Fixed,** and for uploads and statements too |
| G | Medium | No IPv6 in the nginx setup | **Fixed** (server) |
| F, G | Low | nginx's error log records addresses while the file says it doesn't | **Fixed** (server) |
| G | Medium | The README has no firewall step; on some networks a neighbour could reach the admin port, though not without its key | **Fixed** (README) |
| F | Low | Deleted forms stay in the database file, encrypted | **Fixed** (server) |
| F | Low | An impossible time of arrival crashes the review | **Fixed** |
| F, G | Low | EdgeCase follows redirects, with the admin key. (Gemini thought the key was dropped; Fable's test shows it wasn't) | **Fixed** |
| F | Low | The CSRF check can be skipped with an odd Content-Type | **Fixed** |
| F | Low | A name of invisible characters is accepted | **Fixed** |
| F | Design | Retired keys are never deleted | **Changed:** deleted 31 days after their last link expires |
| F | Design | A full rate-limit table refuses newcomers | **Changed** (server): the oldest entry goes |
| F, G | Low | A guessable ntfy.sh topic can be read by anyone | README says to make it long and random |
| G | Medium | The service won't start with a host name as its private address | **Not changed.** The README asks for the address |
| F | Low | A form that can't be decrypted still marks the invitation complete | **Not changed.** That is what brings it to the review screen, which says so and offers Discard; ignoring it would hide a problem |
| F | Design | Changing the server's address should ask for the admin key again | **Not changed.** Only the practitioner can change it, and the key is shown once, so it would mean making a new one |
