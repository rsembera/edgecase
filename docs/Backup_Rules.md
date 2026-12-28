# Rules every backup system must obey

For EdgeCase, MailRepo, Hermanubis, Libram and Daybook. Written 2026-12-27; rules
13 to 17 added 2026-12-28 from the outside review of EdgeCase, and not yet
checked in the other four.

These five apps share a backup design that was copied from one to the next
and then changed in each. The code has drifted too far to share, so a fix
made in one does not reach the others unless someone carries it. Three
faults in a month came from exactly that. This page is the short list to
check instead.

**How to use it.** When a fix or change in one app touches any rule below,
check the same rule in the other four before closing the work, and say in
each app's changelog what was found. When a new kind of fault turns up,
add a rule. Not every app is known to meet every rule today: check, do not
assume.

Where the code is: `utils/backup.py` in EdgeCase, MailRepo, Hermanubis and
Daybook; `core/backup.py` in Libram.

## A. Nothing that comes from the backup folder is trusted

Anyone who can write to the backup folder (a cloud account, a shared
drive) can write anything in it: zips, the lists inside them, the
manifest. Backups carry no proof of who wrote them.

1. **A path read from inside a backup is checked before it is used.** A
   backup's list of deleted files may only name files inside the restore's
   staging folder. A list that does not is a damaged or altered backup:
   refuse it before anything is staged.
   *(EdgeCase deleted files outside the restore, fixed 2026-12-27; MailRepo
   fixed September 2026.)*
2. **A manifest found in a backup folder never decides where the app reads
   or deletes.** From such a manifest, a file name is only ever a bare
   backup file name, and the folder is the one actually being searched,
   never the one the manifest claims.
   *(Libram adopted a folder's manifest whole, fixed 2026-12-27.)*
3. **Deleting backups deletes only backups.** Pruning and the delete button
   remove a file only if it is named like this app's backups, whatever the
   manifest says.
4. **Finishing a restore copies only the known things** (the database, key
   files, attachments, assets) out of staging. Anything else a zip holds
   goes nowhere.

## B. Every path that makes a backup behaves the same

Automatic (logout, timeout, exit) and manual (Back Up Now) must do the
same things in the same order. Faults hide where one path has a step the
other lacks.

5. **Old backups are pruned after every new backup, and at no other
   time.** Not on a logout that made no backup, and not when the settings
   are saved.
   *(EdgeCase's automatic backup never pruned, fixed 2026-11-29; Libram
   pruned at the wrong times, fixed 2026-11-29.)*
6. **The post-backup command's result is checked.** A command that fails,
   times out or cannot start is reported as failed, never as completed.
   *(EdgeCase, fixed 2026-11-28.)*
7. **Nothing that happens after the backup can fail the backup.** A
   pruning or command failure is reported; the backup just made stands and
   the remaining steps still run.

## C. The user is never left without a way back

8. **Pruning always keeps the newest chain that works**, however old, and
   removes a chain only when every backup in it is past the retention
   period and a newer chain has just been read through and is complete.
   *(EdgeCase kept the newest listed chain, usable or not, fixed
   2026-12-28.)*
9. **A restore takes a safety backup first**, and a backup that is refused
   leaves nothing staged and nothing pending.
10. **A chain with a missing file is not offered past the gap.** Restoring
    around a missing link rebuilds a state that never existed.

13. **A backup is added to a chain only if the whole chain is there.** A
    missing or unreadable file means the next backup is a full one.
    *(EdgeCase, fixed 2026-12-28.)*
14. **Nothing can be saved between preparing a restore and finishing it.**
    It would be in neither the restored data nor the safety backup.
    *(EdgeCase, fixed 2026-12-28.)*
15. **A restore is all or nothing.** The old files are kept until every new
    one is in place, and a crash at any step can be undone.
    *(EdgeCase, fixed 2026-12-28.)*
16. **A file that cannot be read is not a deleted file.** If the list of
    files cannot be completed, there is no backup, rather than one that
    records deletions.
    *(EdgeCase, fixed 2026-12-28.)*
17. **The recorded hash is of the bytes in the zip**, never of the live file
    read a second time.
    *(EdgeCase, fixed 2026-12-28.)*

## D. Failures are seen

11. **A backup is checked after it is written**: the zip opens, and the
    database inside it passes an integrity check.
12. **A failed automatic backup is not silent.** It runs as the session
    ends, with nobody watching, so the failure is kept and shown at the
    next login.

## Tests

Each rule should have a test in each app that fails if the rule is
broken. For rules 1 to 3 the test plants an altered backup or manifest
and checks that a file outside the backup survives.
