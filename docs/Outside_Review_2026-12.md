# Outside review, December 2026

By ChatGPT, against `docs/Outside_Review_Brief.md`. Reports are kept as
delivered; what was done about each finding is in `CHANGELOG.md`.

**Part 1, backup and restore: all 16 defects and D1 reproduced and fixed on
2026-12-28.** On D1's open question, older backups whose order can only be
worked out from their dates are still offered, with the existing warning.

---

# EdgeCase Equalizer · Backup and restore review

28 December 2026 · Part 1 checkpoint · Commit `139a085093242243d1bae86de08fb86e8c06bab1`  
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
python -m pytest -p no:cacheprovider -q /path/to/test_edgecase_backup_139a085.py
```

- Project selection — **159 passed, 1,131 deselected**. The counts refer to this checkout and test environment.
- Independent checks — **23 failed as expected, 2 controls passed**, repeated with the same outcomes. Some tests isolate different consequences of one defect. The controls restored an intact encrypted chain with its attachment and retried a failed command under Every Session.
- I ran Flask test-client routes, the shared shutdown helper, real on-disk SQLCipher and ZIP operations, and fresh Python processes for startup failure cases. The tests use the project's reduced-cost test settings. The independent command tests used stand-ins, and timing and I/O tests use deliberate fault injection. The supplied command tests also ran local subprocesses.

**Read.** The brief and twelve rules, security overview, relevant architecture, history and prior review sections, backup changes since v2.0.4, backup selection, verification, manifests, retention, safety copies, staging and completion, recovery discovery, manual and automatic call sites, reset and the rotation backup precheck. I traced browser logout, timeout, CLI exit and desktop close to the shared helper. I checked the restore prompts and pending-state UI in source.

**Not reached.** No packaged installer, interactive browser or desktop window, actual cloud sync, power cut, live disk exhaustion, Windows or Linux run. No full test suite, general security assessment, independent review of the other applications, or end-to-end migration or rotation. This checkpoint stops before the wider editing, locked-entry, privacy, billing and AirLock design reviews. The separate AirLock server is excluded.
