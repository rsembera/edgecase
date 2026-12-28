# EdgeCase Equalizer - Project Status

**Owner:** Richard  
**Development Partner:** Claude  
**Last Updated:** December 26, 2026  
**Status:** v2.0.5 released November 11, 2026 - In Production Use Since January 3, 2026

---

## QUEUED FOR 2.0.6 (in git, not yet released)

**Plan as of 2026-12-23 (Richard):** one last packaged release carrying
everything on `main`, preceded by an outside review (ChatGPT, brief in
`docs/Outside_Review_Brief.md`); after it, source-only, no more installers.
The AirLock server is to be published as source too. AirLock's post-quantum
envelope is part of this release (changed 2026-12-28); how stored data is
encrypted does not change. The step-by-step
holiday workplan, with who does what, is the Claude project document
`claude/Workplan_Holidays_2026-12.md` (EdgeCase PlayLab project).

Fixes that have landed on `main` since 2.0.4 and are being lived with in
production before a release carries them. Not urgent; ship when there's a
reason to, or once these have a few weeks of daily use behind them.
1258 tests as of 2026-12-26.

**2.0.5 released 2026-11-11** — branch `hotfix-2.0.5`, tag `v2.0.5`: only
the desktop View PDF/Download fix, the honest macOS floor (27), and a clean
Mac bundle. Notarized dmg and the `.deb` (built on Apollo from a clean
checkout of the tag) are on the website and the GitHub release; packages
also kept in `dist/release-2.0.5/`. Richard viewed and downloaded a PDF
attachment in the packaged app on a copy of `edgecase-testing` before
publishing. `main` carries version 2.0.5 until it is released as 2.0.6.
The 2.0.4 packages are off the site docroot and the older Mac dmgs are no
longer offered. The GitHub repository was recreated on 2026-11-11 from a
rewritten history: every commit ID from before that date changed, release
dates on GitHub show that day, and any older clone must be re-cloned, not
pulled. 2.0.5 is installed on both the Mac (/Applications) and Apollo.

**For the 2.0.6 release (website):** `features.html` lists "No waitlist
management" among the things EdgeCase does not do; remove that line and
document the Wait List when 2.0.6 ships. The website working copy is at
`/Users/rick/Websites/edgecase-website`.

**Landed since 2.0.5, being lived with (decided 2026-11-28: no urgency,
wait a few weeks before 2.0.6):**

- **2026-12-26 — Libraries with known security problems updated**, mainly
  Pillow 13.0.0, pypdf 7.4.2 and `cryptography` 51.0.1. GitHub's
  vulnerability alerts are now on for this repository. Not an encryption
  change: files made with the old library open with the new one. The
  installed 2.0.5 apps on the Mac and Apollo still contain the old
  libraries until 2.0.6. On Apollo, run `pip install -r requirements.txt`
  in the EdgeCase venv before using it from source there.
- **2026-12-27 — Security fix: a backup's deleted-files list could
  delete files outside the restore.** A restore from an altered backup is
  now refused before anything is staged. Found by comparing the three
  apps' backup code (survey: Claude project document
  `claude/Shared_Library_Survey_2026-12.md`). The released 2.0.5 has the
  fault; the next release fixes it.
- **2026-11-29 — Automatic backups prune old backups.** The retention
  setting used to be applied only by Back Up Now. The first automatic
  backup after this lands removes whatever the setting says is overdue.
- **2026-11-28 — A failed post-backup command says so**, is shown at the
  next login and is run again at the end of the next session. MailRepo was
  checked the same day and does not have the fault (it checks the exit
  status, runs the command in its own process group, and has its own
  catch-up job); nothing changed there.
- **2026-11-21 — AI Scribe takes a long note in sections.** Richard has
  since proofread at least one long note with it: the result read fine,
  with a visible pause of a second or two at a section boundary (the model
  reading the next section). Write Up and Expand across a seam are still
  untried on the real model.
- **2026-11-16 — Stat cards no longer jump into place** on the main view
  and the Ledger.
- **2026-11-11 — Client file New menu stays on screen; AirLock review
  fixes** on the EdgeCase side.

**To reconsider (no decision yet, raised 2026-11-28): the AI Scribe's
buttons.** Richard finds Proofread useful and Write Up, Expand and Condense
of limited value for the full-prose notes he writes. Ideas on the table,
none agreed: keep Proofread; add a Summarise that sits beside the note and
never replaces it; add a comments-only "reader check"; or a free
instruction box. Cautions noted: a free instruction is an unverified prompt
every time (see AI SCRIBE PROMPT ENGINEERING in Architecture Decisions), and
anything that needs the whole note (a summary) cannot simply run section by
section. Start from a list of what Richard would actually ask it to do.

**2026-11-11 code review** — every finding is fixed (CHANGELOG, "Code
review fixes"). Before 2.0.6 is built:

- **View PDF and Download attachment: fixed in 2.0.5 (released).**
  Confirmed 2026-11-11 against real servers on scratch data: the 2.0.4
  code (tag `v2.0.4`, and the installed 2.0.4 bundle carries the same
  `desktop.py`) returns the LOGIN PAGE for both fetches — **View PDF and
  Download are broken in the released 2.0.4 desktop app** — and `main`
  returns the PDF. Clicked in the packaged 2.0.5 window 2026-11-11.
- **Look at the new in-app dialogs.** `showMessage()` / `confirmDialog()`
  replaced sixty `alert()` calls and are tested for presence and wiring,
  not appearance. Easy ones to trigger: delete an attachment (confirm),
  Settings → AirLock → Turn off (confirm), a report with no entry types
  ticked (message).
- **Behaviour changes to live with:** Inactive clients appear in Find
  Unbilled; uploads lock on save; retention years are calendar years;
  logout from a stale tab no longer locks the practice; a "billing error"
  write-off on a guardian split unlinks entries only once both portions
  are written off; tax on credit is counted in reports when the credit is
  applied; redaction also removes the entry's edit history and files.

Audit coverage: all Python outside `tests/` was read except PDF page
layout (the money and escaping paths in the PDFs were). JavaScript was
read for the session timer, statements page, AI Scribe and dialogs, and
swept for HTML injection; the rest (pickers, settings page, form guards)
was not read line by line.

**macOS floor — decided 2026-11-11: accept 27 (option a).** The bundle's real minimum
macOS is whatever the build machine's Homebrew Python was compiled for.
2.0.4 needs 26.0 (it declared 10.15; the site said 12+, corrected
2026-10-09). The build Mac is now on macOS 27 and its Python targets 27, so
a 2.0.5 built as-is needs **27** and drops anyone still on 26.
`setup_app.py` now declares the build Python's target automatically and
`packaging/check_macos_floor.sh` verifies the built .app, so whatever we
choose, the label will be honest. Options: (a) accept 27: every Apple
Silicon Mac can run it, and that's simplest; (b) build with python.org
Python (targets old macOS) plus low-target native libs (sqlcipher via
conda-forge), tested in a UTM VM; (c) build on a macOS 26 UTM VM. Update
README + site (download.html, docs/installation.html) to the measured floor.

- **2026-11-11 — Wait List (feature — subject to the lived-with rule).**
  An "On wait list" checkbox and note on the Profile, shown only for
  Inactive clients; Manage → Wait List page, longest-waiting first, with
  remove. Stored as `clients.waitlisted_at` / `waitlist_note`, cleared
  when the type leaves Inactive, so retention runs untouched. Built for
  the first real wait-list inquiry; not yet used in production. 1113
  tests.
- **2026-10-28 — Statements: osascript email timeout 60s (was 10s);
  Automation denial explained.** A send failed with "AppleScript timed
  out" because Mail.app had stopped answering Apple events (it crashed
  shortly after); the mailto fallback did its job. Ten seconds left no
  slack for a cold Mail launch or the first-run "allow EdgeCase to control
  Mail" dialog, which is attached to the osascript process and dies with
  it. osascript's -1743 is now translated into instructions naming the
  System Settings pane. Running from source, so not yet lived with.
- **2026-10-24 — Statements: View-only generation logs Internal Note /
  Administrative, not To Client / Email.** Nothing is sent in that mode;
  the old labels claimed a delivery that never happened. Email path
  unchanged. Existing mislabelled entries left alone (description already
  says "Generated"; a raw fix would bypass edit history on locked
  entries). Rick confirmed the reasoning same day.
- **2026-10-13 — Statements: an inverted date range (To before From) is
  named, not reported as "No unbilled sessions found".** Find Unbilled
  checks before the request and says which date is wrong; find-unbilled
  and generate refuse an inverted range with a 400. A failed search shows
  the server's message in place of results instead of a generic alert.
  Same day: the "unbilled entries from before this range" note was
  unstyled on that page (its class lived only in login.html) — now the
  shared amber warning box; all Find Unbilled notices share the results
  area's divider and spacing. Rick confirmed working same day.
- **2026-10-09 — Save Edits needed a second click after editing a field
  (WebKit).** Pressing Save blurred the field, whose `change` re-wrote the
  button label mid-click, and WebKit dropped the click. Affected every
  dirty-state Save button (communication, absence, item, upload, profile,
  locked session). Reproduced in WKWebView; the regression test drives the
  real forms in Chromium (tests/test_save_button_first_click.py). Rick
  confirmed working same day.
- **2026-09-23 — Backups: same-second names can't collide; concurrent
  backups serialize.** Ported from Hermanubis. Two backups of one type in
  one second shared a name, and the second silently replaced the first zip
  (a lost incremental dropped out of the restore chain with no error).
  Names are now claimed atomically with `O_EXCL`, and a full's chain_id
  comes from the claimed name. All backup and manifest writes run under
  one lock, and the session-timeout path claims the db the way `/logout`
  does, so overlapping backups can no longer drop each other's manifest
  entries. Installed 2.0.x users are affected; Rick judged it not worth a
  point release on its own. See Architecture_Decisions "Backup name
  reservation and serialization". MailRepo is affected too — handed to
  the MailRepo project.
- **2026-09-19 — Service prefill no longer inherits "Consultation".** The
  first real session after a consult was prefilled with the wrong service.
- **2026-09-16 — Duplicate logout no longer runs a second backup check.**
  `/logout` claims the db under a lock before backing up; the timeout
  warning modal stops its countdown once Log Out is pressed.
- **2026-09-12 (night) — Payment reversal.** `POST
  /statements/reverse-payment` unwinds a recorded payment in one
  transaction; refuses if its credit has since been consumed. Closes the
  "no reversal path" gap noted below. Feature — subject to the lived-with
  rule before release.
- **2026-09-12 (latest) — `Cache-Control: no-store` on all non-static
  responses.** Browsers could cache client pages and PDFs; Safari replayed a
  stale PDF response. Empty the browser cache once after upgrading.
- **2026-09-12 (night) — Client Report shows Partial and a billed/paid/
  balance line when the period isn't settled.** A half-paid statement used
  to read as fully owing.
- **2026-09-12 (evening) — Record Payment modal: drag-select no longer
  closes it; a payment that would hold money as credit needs a second
  Confirm.** The pre-existing defects behind the day's phantom $300.
- **2026-09-12 — Bill Now built, used, withdrawn the same day; production
  restored to the 11:43 backup.** See CHANGELOG. Open gaps it exposed, now
  on the list below: no reversal path for a mis-recorded payment; Restore's
  two-stage apply-at-restart needs a dialog, not just a banner.
- **2026-09-09 — Format change on an existing Absence/Session auto-loads the
  fee again.** Both forms' fee logic bailed out in edit mode, so choosing a
  format on a saved entry did nothing. Page-load behaviour (saved fees shown,
  never recomputed) unchanged. Rick confirmed working same day.

## v2.0.4 — RELEASED 2026-09-08

Fix release. The Absence and Item entry forms rendered their date/time
pickers as empty divs: `{% block extra_js %}` nested inside `content`, so
Jinja emitted the form script twice — once before `shared_utils.js` (died at
`autoResizeTextarea`, a dependency since June's L10 consolidation) and once
after (top-level `const` redeclared, SyntaxError). Old fault, masked by
Safari's cache until 2.0.1's `?v=` busting. Both templates fixed;
`backups.html` (script inside `content`, working by luck) moved to `extra_js`;
template-sweep tests forbid nested blocks and scripts inside `content`.
798 tests. Signed/notarized `EdgeCase-2.0.4.dmg` (Accepted, stapled, `spctl`
ok), `edgecase_2.0.4_amd64.deb` (Apollo). Tag `v2.0.4`. Website deployed,
external download hashed against SHA256SUMS.txt; 2.0.3 binaries removed from
the docroot, archived in `~/releases/`. GitHub: 2.0.4 Latest.

Consistent with the lived-with rule: fix only, no feature content.

## v2.0.3 — RELEASED 2026-09-04 (same night)

A same-day correction: the two-note system shipped in 2.0.2 is withdrawn.
It was built, released and used for two entries within one day, which is the
wrong order. Every two-note change is reverted to `5c0e8a8`; on open, any
text in `entries.reflections` is folded into `content` under a divider (column
left inert, `modified_at` untouched); 792 tests. Signed/notarized
`EdgeCase-2.0.3.dmg` (Notarized Developer ID, stapled), `edgecase_2.0.3_amd64.deb`
(Apollo). Tag `v2.0.3`. Website deployed, download hashed from outside
against SHA256SUMS.txt; 2.0.2 binaries removed from the docroot, all
releases archived in `~/releases/` on Sentinel. Site reference pages
regenerated (15 tables, 122 routes). 2.0.2 stays published on
GitHub, 2.0.3 is Latest — its unaccounted-for downloads (1 dmg, 1 deb) may be
scanners, but the fold is built as if they are a person.

**New rule, recorded in Architecture Decisions:** nothing ships in a public
release until it has been used in production for several weeks.

## v2.0.2 — RELEASED 2026-09-04

Signed/notarized `EdgeCase-2.0.2.dmg` (notarization Accepted, stapled, `spctl`
reports Notarized Developer ID) and `edgecase_2.0.2_amd64.deb` (built on
Apollo). Tag `v2.0.2`. Website deployed and verified from outside; GitHub
Release published with both packages and `SHA256SUMS.txt`. 2.0.1 binaries
removed from the Sentinel docroot, archived copies retained in
`~/releases/` and hash-verified before removal.

Codebase (cloc, code only): **50,596 lines** — Python 21,375 / HTML 8,689 /
JS 7,108 / CSS 5,961. **122 routes. 792 tests.**

**Two privacy fixes, disclosed in the release notes.** Generated statement
PDFs were stored under filenames containing the client file number (contents
always encrypted; the filename travelled into backup indexes and cloud
folders). Financial reports and payment records were written unencrypted into
the shared system temp dir under a predictable name and never deleted.

**Retention disposal was broken** since 2026-08-09: `archive_and_delete_client`
never deleted `payment_allocations`, and with `PRAGMA foreign_keys=ON` (which
`core/database.py:57` enables on any healthy install) the constraint failure
rolled back the whole disposal for every client who had ever paid.

New: ~~two-note system~~ (withdrawn in 2.0.3); insurance provider numbers (many networks,
per-client assignment, per-insurer print format); master-key rotation
(at login, forward-resume, export-and-verify DB rebuild) — **verified
end-to-end against a copy of the live install**: 80 files re-encrypted,
plaintext byte-identical, old key opens nothing, new recovery key works.

Also: `ledger_date` normalized to local midnight across all six writers;
attachment reports say their piece once rather than every launch.

**Open items.**
- Desktop testing checklist was not run in full against the packaged 2.0.2
  build. Rick installed the dmg but runs from source day to day.
- `verify_backup()` deletes a zip that fails its CRC, and the rotation gate
  calls it — existing contract, but undecided whether it should say so.
- The v1→v3 upgrade could get a real progress bar from rotation's
  worker/queue plumbing. One call site. Nobody is waiting for it.
- Website clone on Apollo pulled at 2.0.3. The `~/Applications/websites/edgecase-website` entry is a dangling
  symlink to the pre-move Desktop path, not a clone — `~/Websites/
  edgecase-website` is the only working copy on the Mac, and it is current.
- Three attachment rows on the live install were traced to a filesystem-level
  deletion on 2026-06-15, outside any EdgeCase code path; files restored from
  the 2026-06-14 backup. Evidence preserved in
  `~/EdgeCase_Incident_2026-06-15/`, deletable once Rick is satisfied.

---

## v2.0.0 STRUGATSKY — RELEASED 2026-08-22

Signed/notarized `EdgeCase-2.0.0.dmg` (macOS) and `edgecase_2.0.0_amd64.deb`
(Debian 13, built with the new `packaging/build_deb.sh`). Both installed and
smoke-tested clean. Tag `v2.0.0` at `5100af3`. Website overhauled against the
code (every page read; schema/routes now generated by
`tools/gen_site_reference.py`), reviewed cold by Opus 5, and **pushed live
2026-08-22 evening** (`2d386a6`). Website clones on Apollo and
`~/Applications/websites/` need a `git pull`.

Headline changes since 1.0 (March 2026): crypto v3 envelope encryption with
recovery keys; payment allocation (one deposit → many statements, credit
balances); disaster recovery reachable before login; restore-point credential
notes; Gemma 4 12B QAT as the AI Scribe model; god-file refactors and ruff gate;
suite 43 → 652.

Open: nothing scheduled. GitHub Releases created 2026-08-29 (v2.0.0 notes-only,
v2.0.1 latest with dmg/.deb/SHA256SUMS attached; sums match the website's
"Verify your download" section). Release-day checklist gains one line:
`gh release create vX.Y.Z <dmg> <deb> SHA256SUMS.txt --notes-file ...`.

---

## RECENT POST-LAUNCH WORK (July-August 2026)

Full detail in `CHANGELOG.md`; suite currently **652 passing**, `ruff check` clean.

- **Crypto v3 — envelope encryption + recovery keys (2026-08-09):** the master
  key is now 32 random bytes wrapped twice, under the password and under a
  printed recovery key, so a forgotten master password stops being terminal
  (CRPO ten-year retention) and a password change becomes a 190-byte rewrap
  instead of a full file walk plus DB rebuild. Single-pass migration from v1
  *or* v2. Recovery-key login (`/recover`), non-destructive verification and
  regeneration from Settings → Security. Also fixed a packaging manifest that
  had rotted through three refactors — `argon2` was undeclared and would have
  failed at login in a packaged build. Verified end-to-end on the testing
  instance. Suite 242 → 454.
- **Per-client Payment Record (2026-08-05):** Financial Report gained a client
  dropdown (grouped Active/Inactive); selecting one produces a Payment Record
  PDF — the client's payments and refunds only, matched by source file number
  or the statement chain. Closes the "per-client payment history must be
  producible" records gap. Same day: report text columns now wrap via
  Paragraph cells (long descriptions no longer collide with adjacent columns).
- **Scheduler Calendar cold-launch fix (2026-08-04):** shell-launch via
  `open -gj` before AppleScript; fallback page copy made honest ("Couldn't
  add to Calendar" + actual error detail, was "Calendar not found" for
  every failure).
- **Dashboard Unbilled card (2026-08-01):** date-unbounded via canonical
  `get_unbilled_total`; no longer reads $0.00 on the 1st of the month while
  statements are ungenerated.
- **Scribe first-person voice fix (2026-07-27):** ambiguous third-person
  prompt rule split in two; Gemma no longer rewrites the clinician's "I" as
  "the clinician". Gap added to bake-off methodology: trap set needs a
  first-person clinician-voice note.
- **AI Scribe model swap (2026-07-19):** Hermes 3 8B → Gemma 4 12B QAT;
  llama-cpp-python 0.3.34, embedded chat template, structural stop tokens,
  per-action temperature (proofread 0.1), flash_attn (2026-07-20). Hermes
  retained on disk; rollback = `git revert` of the swap commit.

- **Client-file balance summary (2026-07-01):** Unbilled + Outstanding figures
  in the client-file header, reusing the statement generator's exact predicate
  (`get_unbilled_total`) and portion arithmetic (`get_outstanding_balance`) in
  `ClientMixin`.
- **Dirty-state Save button everywhere (2026-07-02):** the session form's
  "No Changes" disabled-Save behaviour extended to communication, absence,
  item, upload, and profile edit forms via a shared `form-guard.js`
  (data-attribute opt-in; session.js untouched).
- **Pre-send email review modal (2026-07-02):** statement emails are reviewed
  and editable before anything is recorded; the approved text becomes the
  Communication entry verbatim, and Cancel truly aborts (new read-only
  `/statements/email-preview/<portion_id>` route).
- **Previous balance on statement PDFs (2026-07-02):** display-only
  Current charges / Previous balance / TOTAL AMOUNT DUE block when the payer
  still owes on earlier sent/partial statements (`get_prior_outstanding`,
  guardian-scoped; payment machinery untouched).
- **Unsaved-changes protection on all entry forms (2026-07-02):**
  `form-guard.js` extended with the session form's leave protection —
  beforeunload guard plus the Cancel/Back/Prev/Next confirmation modal
  (shared `components/unsaved_changes_modal.html`), in create and edit
  modes alike; session pages keep their bespoke session.js version.
- **Calendar AppleScript resilience (2026-07-03):** transient error -600
  ("Application isn't running", seen in production with Calendar open) now
  retried up to 3×; the post-`launch` fixed delay replaced with a readiness
  poll; 60s subprocess timeout added.
- **AI Scribe per-change review (2026-07-05):** Show Changes chunks are
  clickable accept/reject toggles (accepted by default) with an
  Apply N of M Changes button. `/api/ai/diff` returns char-faithful
  segments (`generate_diff_segments`) whose tiling invariant makes
  accept-all/reject-all reconstruction byte-exact; mixed selections
  resolve untouched runs to the user's original text.

---

## PROJECT OVERVIEW

EdgeCase Equalizer is a web-based practice management system for independent therapists, built using AI-assisted development. The system uses an entry-based architecture where all client records are stored as unified entries in SQLite with SQLCipher encryption.

**Philosophy:** Every practice is an edge case - this software is built specifically for solo practitioners who need complete control, flexibility, and data ownership.

---

## CURRENT WORK IN PROGRESS

### AirLock online intake & consent — in production since 2026-09-30 (merged to main)

Clients fill in the intake (the client-facing part of the Client Profile)
and sign the consent online; answers are encrypted in their browser, held on
Sentinel as ciphertext, and imported into their existing client file after
review. Design and decisions: `docs/Intake_Service_Plan.md`; day-by-day
detail: CHANGELOG. Server: private repo `rsembera/edgecase-airlock`, live at
airlock.lightinextension.ca (deploy: `git push sentinel main`).

**State (2026-09-30):** live testing done — review screen (Reject, one blank
mark, phones compared by digits), client-file button states (Send / Waiting
for client / Review intake forms), one invitation per client, phone tidying
and checks on the client page, logo blend and website link, minor with
guardians. Expired/Dismiss and Discard are covered by tests.

**Security pass (2026-09-30):** done on Apollo against a local instance;
findings, fixes and tests in CHANGELOG (parts 1–5) and the threat model in
`docs/Intake_Service_Plan.md`. The server fixes are deployed to Sentinel
(`b416e46`, 2026-09-30 11:52; service up on the Tailscale admin address,
pinned dependencies installed, public page 200, admin 401 without the key).
In that repository `main` tracks `sentinel`, so a bare `git push` is a deploy.

**Monitoring (2026-10-20):** Homepage tile "AirLock" (Apps; status dot on
`https://airlock.lightinextension.ca/i`, which AirLock itself serves: a 200
there proves DNS, certificate, nginx and app; `/` is a deliberate nginx 404).
Uptime Kuma: "AirLock (client page)", keyword `Secure client forms` with
certificate-expiry notification, and "AirLock (admin)",
`http://<tailscale>:8094/` accepting **401** (up and still demanding its key).
Boot race fixed the same day: on 2026-10-16 the service started before
tailscaled had the admin address and failed once; the unit now waits up to
60 s for that address (`ExecStartPre`), installed on Sentinel.

**Before real clients:**
1. ~~Finish the tests above.~~ Done 2026-09-30.
2. ~~Adversarial security pass.~~ Done 2026-09-30. The recorded "known gap"
   was the wrong way round: PIN guesses were already limited per link (five
   wrong, ever, from any address); it was the per-address limit that did not
   work in production. Remaining before the server repo goes public: deploy
   the fixes (done 2026-09-30); ~~decide whether the Tailscale address in
   `deploy/airlock.service` should be a placeholder~~ — removed 2026-09-30
   (it now lives in Sentinel's `~/.config/airlock/env`; still in both repos'
   history, where it is harmless: reachable only inside the tailnet, and the
   admin API needs its key). The server repo stays private for now (Richard,
   2026-09-30). Still open for going public: generalizing the README and
   `deploy/` for other servers (they are written for Sentinel; fine until
   then), and the website's
   security page (not started). Distribution, when public: source only, for
   practitioners who run their own server. Richard will not host AirLock for
   anyone else (decided 2026-09-30).
3. Richard's real consent text: prepared 2026-09-30 from
   `~/Nexus/intake-consent-forms/Consent.pdf` (letterhead and signature lines
   dropped; the online form has both). Entered on the Mac's Consent page
   2026-09-30.
4. Online-forms wording: drafted 2026-09-30 as an "Online forms" section in
   that consent text; Richard's decision as PHIPA custodian.
5. ~~Merge `airlock` into main; back up; bring up on the Mac.~~ Done
   2026-09-30: fast-forward, 1077 passed on the Mac, file snapshot in
   `~/edgecase-pre-airlock-20260930`; admin key regenerated (old one void;
   the Apollo test install needs the new one); Test connection OK. Round trip
   on the Mac's `edgecase-testing` done 2026-09-30. **AirLock is in
   production use from 2026-09-30.** First real intake and consent received
   and imported the same evening (18:29); the real install's own key is
   proven.

Notes: every EdgeCase that talks to the server (the Mac, `edgecase-testing`,
the Apollo test install) pushes its own setup (letterhead, consent text, key)
with each invitation, consent save or Test connection; the latest push wins.
**Never send a test invitation while a real client has forms out:** their
page would change under them and their forms could fail to import. The next
real invitation puts the real setup back, so testing between clients needs
no clean-up.

From inside the home network the public hostname doesn't load
(router loopback); a Pi-hole local record `airlock.lightinextension.ca →
192.168.0.200` fixes that and is in place (added 2026-09-30). Phones on mobile data (or iCloud
Private Relay) are unaffected.

### Attachment Encryption v2 (Argon2id / AES-256-GCM) — started June 14, 2026

A post-launch security enhancement (does **not** change the "all phases complete
/ in production" status): migrating attachment, asset, and statement-PDF
encryption from Fernet to Argon2id → HKDF → AES-256-GCM, with SQLCipher rekeyed
to a raw Argon2id-derived key. Full rationale in `Architecture_Decisions.md`;
packaging implications in the Mac/Linux packaging guides.

**Stages:**
1. ✅ v2 primitives module + 16 unit tests (`core/encryption_v2.py`) — committed 2026-06-14
2. ✅ Dry-run migration harness — validated on real data (39 files, 364 rows, integrity ok, 0.74s derive, PASS) 2026-06-14
3. ✅ SQLCipher raw-key keying in `database.py` — gated on `.keyinfo`; v1 installs open unchanged (full suite 100 passed) 2026-06-14
4. ✅ Migration runner + login-flow wiring (4a + 4b, 2026-06-14). Runner `core/migrate_crypto.py` (crash-safe finalize/rollback, 5 tests). `login()` runs `recover_if_interrupted()` first, then after password verification migrates an existing v1 install via an `upgrading.html` interstitial + `/migrate/stream` SSE route that completes the login. 5 wiring tests. Full suite 110 passed.
5. ✅ Password-change flow updated for v2 (2026-06-14). `migrate_crypto.change_password()` re-encrypts files with a new file key and rebuilds the DB under a new raw key, committing with a new `.keyinfo` — crash-safe via the same marker + rollback machinery as the migration (recovery for a `rekey_v2` marker compares the on-disk `.keyinfo` salt to the marker's new salt). `change_password_progress` runs it for v2 installs and forces a fresh login. Also fixed: backups now include `.keyinfo` (essential to open a restored v2 install). 6 new tests. Full suite 116 passed.
6. ⬜ Remove v1 Fernet path — DEFERRED across a release cycle or two (distributed-user safety; see `Architecture_Decisions.md`)

The migration is now wired into login: on the next app **restart** followed by a
login, an existing v1 install is automatically migrated to v2 (full backup first,
crash-safe, rolls back on any failure). A currently-running instance is unaffected
until it restarts. A migrated install is now fully functional, password change
included (Stage 5). What remains is Stage 6 — removing the v1 Fernet read path —
which is deliberately deferred across a release cycle or two for distributed-user
safety.

**Post-launch (2026-06-14):** stages 1–5 plus three first-migration fixes (`.keyinfo` in backups, backup-verify keying, and the `core.encryption` v2 read/write dispatch) are committed, and the migration was verified end-to-end on a real install — attachments, logo, signature, statements, and backups all working on v2.

### Next-release checklist (when the distributed artifacts are rebuilt)

- **Bump the version + codename** in all five hand-synced places: `pyproject.toml`, `setup_app.py` (`CFBundleVersion` and `CFBundleShortVersionString`), the About modal in `web/templates/settings.html`, and the `.deb` control `Version` in `docs/Linux_Packaging_Guide.md`. Current: **1.0.0 / "v1.0 Simak"**.
- **Settings → About** updated as part of that bump (version + codename; the "Coded by …" credit line lives there too).
- **Website** — review and update edgecaseequalizer.ca and lightinextension.ca: the encryption description (now **Argon2id → HKDF → AES-256-GCM** for files and a raw Argon2id-derived SQLCipher key, previously PBKDF2/Fernet), the version, and any security/feature claims the v2 work changes.
- **Packaging** — per the Mac/Linux guides: py2app needs `core.encryption_v2` and `core.migrate_crypto` in `includes`, and `argon2` + `_argon2_cffi_bindings` in `packages`; the `.deb` picks up `argon2-cffi` from `requirements.txt` automatically.
- **Tag** the release once built.
- Optional: make `tools/audit_orphans.py` / `tools/audit_typed_columns.py` v2-aware (raw key when `.keyinfo` exists) so the maintenance scripts work on migrated installs.
- Stage 6 (remove the v1 Fernet read path) stays deferred for now.

---

## DONE: DATA-LAYER + BLUEPRINT REFACTORS (core/database.py, entries.py, statements.py)

**Status:** ✅ complete (June 20, 2026). All three god-files split behind unchanged public interfaces; suite 201 green. The plan detail below is retained as the historical record of how it was sequenced.

`core/database.py` **was** the largest piece of structural debt: a ~2,350-line,
60-public-method god-object that nearly every blueprint imports. It works and is
well-behaved, so this is a maintainability tidy-up, **not** a fix for any bug.
Sequencing matters: do it as its own focused session, and only after the v2
crypto migration has had real-world runtime — refactoring the file the new DB
keying lives in, right after a risky landing, is the wrong order.

**Step 1 (done, 2026-06-14):** add a data-layer safety net so a behaviour-changing
refactor gets caught. `tests/test_database_layer.py` — 31 round-trip/behavioural
tests covering the previously-untested client lifecycle, client-type CRUD (incl.
the system-type rename/delete guards), the PHIPA retention/deletion lifecycle,
and the ledger queries. Full suite now 152.

**Step 2 (done — see completion record below):** widen coverage at the route/integration level for the larger
blueprints (entries, statements) — currently the thinnest spot — so the split is
done against a net that exercises the data layer end-to-end, not just in isolation.

*Concrete plan (mapped 2026-06-18):*

- **Prerequisite — route-test harness.** No `conftest.py` / Flask `test_client`
  exists yet; the whole suite drives a `db` object directly. Add `tests/conftest.py`
  with a `client` fixture: import the module-level `app` from `web.app`; set
  `TESTING=True` and `WTF_CSRF_ENABLED=False` (the CSRF gate is a `before_request`
  calling `csrf.protect()`); build a temp-file test DB (reuse the `db` fixture setup
  in `test_edgecase.py`) and inject it as `app.config['db']` — routes read the live
  DB straight from there, so this sidesteps master-password/key derivation; mark the
  session authenticated in a `session_transaction()` block (`authenticated`,
  `login_time`, `last_activity`). Then each test is `client.get/post(...)` + assert
  status + DB side-effect.
- **Target A — `entries`** (highest value; runner-up god-object and a split seam).
  Exercise the `entries/edit-history` and `retention/deletion` methods through real
  routes: create→edit round trip per type (session, communication, absence, item,
  profile); locked-session no-op save leaves `modified_at`/amendment trail untouched
  while a real edit appends exactly one edit-history row; session numbering and
  consultation-exclusion end-to-end; redaction POST then redacted view; attachment
  upload→download→delete; one missing-required-field POST asserts the in-app error,
  not a silent dead save.
- **Target B — `statements`** (the statements/portions seam). Drive the billing
  lifecycle through routes: `find-unbilled` → `generate` → `mark-sent/<id>` →
  `mark-paid`, asserting status transitions (unbilled → pending → paid); partial
  payment stays pending; `write-off` resolves the portion; PDF routes (`/pdf`,
  `/view-pdf`) assert 200 + `application/pdf` (don't parse the body).
- **Breadth (quick wins).** Parametrized smoke test GETting every read-only route
  (client file, statements index, ledger, settings) asserting 200 — catches
  import/registration breakage from the split immediately.
- **Skip/stub:** `send-applescript-email` (mock the AppleScript call); AI-Scribe
  (not a split seam); never assert on PDF contents.
- **Order:** harness → entries create/edit round trips → lock/amendment → statements
  lifecycle → redaction/attachments → breadth. Harness + entries lifecycle +
  statements lifecycle alone is a real net; the rest is gravy. Adds files under
  `tests/` only, so the production checkout stays usable throughout.

**Step 2 — DONE (2026-06-19 → 06-20).** Suite 152 → 185, all green. Landed under
`tests/` only (production checkout untouched throughout):
`conftest.py` (authenticated `client` + temp-DB `app_db` fixtures),
`test_routes_smoke.py`, `test_entries_lifecycle.py` (session create/lock/no-op/
amendment, redaction, consultation-exclusion numbering),
`test_entry_types_roundtrip.py` (communication/absence/item/profile create→edit),
`test_statements_lifecycle.py` (find-unbilled → generate → mark-paid full/partial →
write-off ×3 → mark-sent), `test_attachments_lifecycle.py`
(upload→download→view→delete), `test_routes_breadth.py` (read-only pages render 200).

*Corrections to the mapped plan, worth knowing before Step 3:*

- **CSRF:** `WTF_CSRF_ENABLED=False` does **not** work — flask-wtf 1.2.2
  `csrf.protect()` (called manually in a `before_request`) ignores the flag, so form
  POSTs 400. The `client` fixture instead no-ops `validate_csrf` via a function-scoped
  monkeypatch.
- **Blueprint DB wiring:** blueprints capture `db` via `init_blueprint` at login, so
  the fixture also calls `init_all_blueprints(app_db)`; setting `app.config['db']`
  alone is not enough.
- **Portion statuses** are `ready → sent → paid` (plus `written_off`), not "pending";
  partial payment leaves a positive `amount_owing`.
- **mark-sent** is tested with `ATTACHMENTS_DIR` redirected to a temp tree and PDF
  generation stubbed (it writes a real attachment otherwise). Under `skip_email=1` the
  AppleScript email step is frontend-only and does not run, so no email mock was needed.
- A bare local `client` fixture already existed in `test_migrate_wiring.py`; the
  conftest fixture shadows cleanly (local wins), no collision.

*Follow-up pass (2026-06-20):* `test_links_layer.py` adds the mutating link
operations `test_edgecase.py` missed (`update_link_group`, `delete_link_group`,
`get_all_link_groups`). The other flagged seam, "backups/maintenance", is **not**
in `database.py` — that code lives in the backup module + `migrate_crypto`, both
already tested — so no additions were needed there. The data-layer net now covers
every domain block in `database.py`.

**Step 3 — DONE (2026-06-20).** `database.py` split by domain: 2,353 → 632 lines.
The remainder is base machinery only (`__init__`, `connect`, `_initialize_schema`,
`verify_password`, `_check_foreign_key_integrity`, `_create_default_types`,
`_migrate_typed_empty_strings`). Everything domain-specific moved to a new `core/db/`
package as mixins:

| Module | Mixin | Methods |
|--------|-------|---------|
| `core/db/settings.py` | `SettingsMixin` | 2 |
| `core/db/client_types.py` | `ClientTypeMixin` | 5 |
| `core/db/clients.py` | `ClientMixin` | 10 |
| `core/db/edit_history.py` | `EditHistoryMixin` | 5 |
| `core/db/links.py` | `LinkMixin` | 7 |
| `core/db/entries.py` | `EntryMixin` | 5 |
| `core/db/ledger.py` | `LedgerMixin` | 20 (payee + expense category + ledger) |
| `core/db/retention.py` | `RetentionMixin` | 5 |

`class Database(SettingsMixin, ClientTypeMixin, EditHistoryMixin, LinkMixin,
ClientMixin, EntryMixin, LedgerMixin, RetentionMixin)` composes them; all mixins
share `self` (so cross-domain calls and `self.connect()` work unchanged) and callers
still do `from core.database import Database`. Done in 8 commits, one per domain,
suite 185 green at every step. Verified post-split: 62 public + 5 private methods
preserved (identical names), class instantiates and exercises every domain.

Note: "statements/portions" and "backups/maintenance" from the original candidate-seam
list were never `database.py` methods — statement generation lives in the statements
blueprint (raw SQL), backup/maintenance in the backup module + `migrate_crypto`.

**Also done (2026-06-20):** `entries.py` (the runner-up god-file, ~1,924 lines)
split into a `web/blueprints/entries/` package — `common.py` (blueprint, `get_db`,
shared helpers) plus eight per-type route modules. Different mechanism from the
database.py mixin split (a blueprint, not a class): routes contribute to the shared
`entries_bp`, reading the db handle via `get_db()`. Endpoint set unchanged (16
`entries.*` routes), suite 195 green. See `docs/Entries_Refactor_Plan.md`.

**And done (2026-06-20):** `statements.py` (1,078 lines, 9 routes) split into a
`web/blueprints/statements/` package — `common.py` (blueprint + `get_db`) plus
`views` (index), `generation` (find-unbilled, generate), `payments` (mark-paid,
write-off, + the ledger category/payee helpers), and `delivery` (mark-sent, PDF
download/view, applescript-email, + `_private_pdf_dir`). Same blueprint-package
pattern as entries; endpoint set unchanged (9 `statements.*` routes), suite 196
green. **All three large files (`database.py`, `entries.py`, `statements.py`) are
now split — no remaining god-files.**

---

## PHASE STATUS

### Phase 1: Core Functionality ✅ COMPLETE (Nov 29, 2025)
- All 8 entry types (Profile, Session, Communication, Absence, Item, Upload, Income, Expense)
- Statement system with PDF generation and email
- Ledger system with financial reports
- Calendar integration (.ics + AppleScript)
- Export to PDF
- Billing features (profile fees, guardian splits, link groups)

### Phase 2: Professional Features ✅ COMPLETE (Dec 1, 2025)

| Feature | Status | Notes |
|---------|--------|-------|
| SQLCipher Encryption | ✅ Complete | Database fully encrypted |
| Attachment Encryption | ✅ Complete | Fernet encryption for all uploads |
| Master Password | ✅ Complete | Login system with session management |
| Password Change | ✅ Complete | Settings page |
| Session Timeout | ✅ Complete | 15/30/60/120 min or never |
| File Retention | ✅ Complete | Auto-prompts for expired inactive clients |
| Backup System | ✅ Complete | Full/incremental, auto-backup, restore, cloud folders |
| Performance | ✅ Complete | Persistent connections (4s → 100ms) |
| Code Quality | ✅ Complete | JSDoc comments, CSS deduplication |

### Phase 3: AI Integration ✅ COMPLETE (Dec 2, 2025)

| Feature | Status | Notes |
|---------|--------|-------|
| Local LLM Integration | ✅ Complete | llama-cpp-python with Gemma 4 12B QAT |
| AI Scribe UI | ✅ Complete | Integrated into Session form |
| Write Up Action | ✅ Complete | Point-form to prose |
| Proofread Action | ✅ Complete | Grammar/spelling fixes |
| Expand Action | ✅ Complete | Add clinical detail |
| Condense Action | ✅ Complete | Make concise |
| Model Download | ✅ Complete | Progress tracking via SSE |
| Platform Detection | ✅ Complete | Auto-configures for Mac/Windows/Linux |
| Model Management | ✅ Complete | Download/unload in Settings |

---

## DEVELOPMENT STATISTICS

| Metric | Value |
|--------|-------|
| Initial Development Period | Nov 7 - Dec 2, 2025 (26 days) |
| Total Lines of Code | ~46,600 |
| Python Lines | ~21,300 |
| HTML Lines | ~7,900 |
| JavaScript Lines | ~9,900 |
| CSS Lines | ~7,500 |
| Blueprints | 11 (+ app-level routes) |
| Database Tables | 13 |
| Templates | 33 |
| Entry Types | 8 |
| Routes | 104 |
| Automated Tests | 201 |

*(Line counts exclude `venv/`, `build/`, `dist/`. The "Initial Development Period" is the original Nov–Dec 2025 build; the codebase has grown since through post-launch work and the June 2026 refactors.)*

---

## RECENT ACCOMPLISHMENTS

### June 20, 2026

**God-file refactors + post-refactor bug hunt**
- Split all three oversized files behind unchanged public interfaces (no behaviour change, suite green at every step): `core/database.py` (2,353 → 632 lines, eight domain mixins in `core/db/`), `web/blueprints/entries.py` (~1,924 lines → package, 8 per-type modules), and `web/blueprints/statements.py` (1,078 lines → package, grouped by billing concern). No god-files remain. (Detail in the refactor section above and `CHANGELOG.md`.)
- Post-split cleanup: deduped the near-identical statement PDF download/view routes into a shared helper; added test coverage for the previously-untested `send-applescript-email` and PDF routes.
- Introduced **ruff** as a static-analysis gate (pyflakes `F` rules). It immediately caught one real latent bug: `EntryLockedError` was unbound in the extracted EntryMixin (would have raised `NameError` on a locked-entry update) — fixed via a leaf `core/db/errors.py` + regression test.
- Closed a real audit-trail gap: editing a *locked* upload now records field changes in edit history, like every other entry type.
- Removed dead scaffolding from descoped features (statement numbering, reset's `keep_ai_model`, mark-paid `payment_type`, write-off `amount`) after confirming none were bugs. Partial write-offs and stored statement numbers deferred (wait-until-asked).
- Tests: 185 → 201. `ruff check` clean.

### June 10–12, 2026

**Session Form Hardening + AI Scribe Change Review**
- No-change saves of locked sessions are true no-ops (modified_at stays coherent with the amendment trail); "Save Changes" disabled until the form is genuinely dirty; Cancel relabelled "Back" on locked entries
- Unsaved-changes protection: custom modal on in-app navigation (window-capture guard preempting the base disconnect handler — the root cause of a multi-browser native-dialog misfire), native warning restored for tab close/reload after its three misfire causes were fixed
- Silently-blocked form submissions made visible: invalid hidden (Choices-managed) required fields now raise an in-app modal naming the fields instead of a dead Save button
- AI Scribe "Show Changes": word-level diff overlay (red deletions / green insertions, punctuation-level) via new `generate_full_content_diff` + `POST /api/ai/diff`, sharing the amendment-history diff engine
  - June 13: overlay diff now preserves line/paragraph breaks (newline runs tokenized and rendered as `<br>`); the history diff stays single-line by design
  - June 15: overlay height now mirrors the AI Result textarea's live height (dropped auto-grow `min/max-height`; set inline from `offsetHeight`) so Show/Hide Changes no longer resizes the panel
- New verification practice: jsdom harness with base-template scripts included, and Playwright against live instances (real Chromium, real layout); per-restart static cache-busting (`?v=`)
- Tests: 77 → 83

### June 7, 2026 (second batch)

**Code Review Remediation — Completion Pass**
- Money arithmetic migrated to Decimal end-to-end (`core/money.py`, `core/billing.py`): exact-cent payment status (no epsilon fudge), per-line guardian splits that sum exactly, pro-rata tax reversal on refunds, 20 new non-tautological money tests (63 total)
- Master password no longer passes through the session cookie during password change
- Client deletion is transaction-safe (files deleted only after commit; related rows cleaned up); link-group writes roll back on error
- Backup system: broken incremental chains detected and refused, encrypted-DB integrity check after zipping, WAL handling, safety backups all visible
- CSRF on multipart uploads, entry-ownership checks on edit routes, rate-limiter spoofing fix, edit-history diff escaping, validation 500s fixed
- Decrypted PDFs moved to private 0700 temp dirs; desktop wrapper gets port fallback + readiness probe; AI generation properly locked; per-password KDF cache
- Shared helpers (link-group fees, payee/category get-or-create, currency formatting), packaging reconciled, dead code removed, attachment inline-rendering allowlist
- Deferred with documented rationale: L1 data-root detection, L13 timestamp storage, M5 dashboard N+1; M2 PRAGMA flip pending orphan audit

### June 7, 2026 (afternoon — H3, H5, M11)

**Three High-tier fixes from CODE_REVIEW.md**
- **H3**: Single-guardian minor billing inconsistency resolved by clarifying the UI — the "Pays (%)" field is now hidden when there's no second guardian, and the billing-side comment makes the intended behaviour explicit
- **H5**: Stopped coercing `None` → `''` in entry writes; added `TYPED_ENTRY_COLUMNS` set and `''` → `None` coercion for numeric/date/boolean columns in both `add_entry` and `update_entry`; added `tools/audit_typed_columns.py` to find and optionally fix any pre-existing `''` pollution in the live database
- **M11**: `update_entry` now raises `EntryLockedError` on locked entries unless the caller passes `allow_locked=True`; all existing callers updated explicitly so future code can no longer silently mutate locked clinical entries
- 43 tests still passing

### June 7, 2026 (follow-up)

**Ledger Report Receipt-Dropping Fix**
- Caught while reviewing the Cowork batch: `pdf/ledger_report.py` had the same path-resolution bug as C1/C2 — `att['filepath']` resolved against process CWD instead of DATA_ROOT, causing receipts to silently disappear from ledger reports in desktop/installed mode
- Promoted `resolve_attachment_path()` to `core/config.py` so both PDF modules share one implementation
- 43 tests still pass

### June 7, 2026

**Code Review Remediation — First Batch (CODE_REVIEW.md)**
- Fixed client-file PDF exports silently dropping all attachments (wrong on-disk path + missing decryption) — exports now include images inline and merge PDF attachments correctly
- Fixed PDF generation crashing on `&`, `<`, or `>` in any user-entered field (names, addresses, descriptions, payment instructions) — all user content now XML-escaped before ReportLab markup
- Restore now removes stale WAL/SHM sidecar files before replacing the database, eliminating a post-crash corruption risk
- `encrypt_file()` and the backup manifest now use atomic write-temp-then-replace, so a crash mid-write can't destroy an attachment or reset the backup catalog
- Added database indexes for the most common query patterns (auto-migrates existing databases at startup)
- Added `tools/audit_orphans.py` to audit foreign-key orphans ahead of a future `PRAGMA foreign_keys=ON` flip (deliberately deferred)
- Consolidated duplicated frontend utilities (escapeHtml ×4, autoResize ×6, three-way fee calc ×6, color palette) into new `shared_utils.js`; deleted dead `color_palette.js`
- All 43 automated tests passing; PDF fixes verified end-to-end with hostile test data

### May 16, 2026

**AI Scribe: Layout Polish**
- Removed the inline "Generating..." status indicator in favour of a Cancel button styled to match the action buttons
- Cancel button uses `visibility: hidden` to reserve layout space, eliminating jumpiness when it appears/disappears
- Converted the "Loading AI model..." banner from an inline element (which shifted page content) into a centered modal overlay with dimmed backdrop

### May 15, 2026

**AI Scribe: Cancel Button & Status Visibility Fix**
- Added Cancel button inside the AI Scribe modal that aborts in-flight generation via `AbortController`
- Resolves a hang where cancelling mid-stream (by navigating away) left the model locked, causing the next action to wait indefinitely
- Fixed pre-existing bug where the "Generating..." spinner never appeared — JS was using `classList.remove('hidden')` against a div hidden with inline `style="display: none;"`
- Renamed bottom "Cancel" link to "Back" with standard left-arrow styling to match the rest of the app

### March 28, 2026

**Scheduler: Calendar App Launch Fix**
- Fixed AppleScript calendar integration failing when Calendar.app not running
- Added explicit `launch` command with delay before creating events
- Prevents "Application isn't running" (-600) error

### March 23, 2026

**AI Scribe: Preserve Clinician Language**
- Updated system prompt to preserve profanity, slang, and colloquialisms
- Model was incorrectly substituting euphemisms (e.g., "shit" → "defecate")
- Prompt now explicitly instructs model to respect therapist's word choices

### March 9, 2026

**Simplified Email Options (Linux)**
- Removed Thunderbird/Betterbird email integration
- Linux now uses mailto: links only (same as fallback on all platforms)
- Reduces complexity and packaging issues with desktop mode
- Mac users retain Apple Mail integration with auto-attach PDF

### February 17, 2026

**Code Quality & Security Hardening**
- Extracted `_run_shutdown_backup()` in cli.py - eliminates duplicated backup logic across three shutdown paths (atexit, SIGINT/SIGTERM, session timeout). Single function, consistent behaviour, ~50 lines removed.
- Added `_atomic_reencrypt()` in auth.py - password change no longer writes plaintext to original file path. Uses temp file + `os.replace()` for atomicity; original encrypted file untouched if anything fails.
- Fixed broken safety backup in password change flow: was calling `create_backup()` with incorrect keyword arguments (would TypeError on first use). Now correctly calls `create_pre_restore_backup()`.
- Completed logout backup refactor: removed redundant `_run_auto_backup_check()` from auth.py, logout now uses shared `_run_shutdown_backup()`. All four shutdown paths unified.
- 43 tests passing, no regressions. Password change flow verified working in production.

### February 15, 2026

**Statement Email Font Consistency**
- Fixed inconsistent font rendering in Apple Mail statement emails
- Salutation ("Dear Name,") was rendering in different font than body text when exported
- Changed AppleScript email generation from plain text `content` to `html content`
- All text now wrapped in styled divs with explicit Helvetica font family

### February 5, 2026

**Code Review & Cleanup (Opus 4.6)**
- Comprehensive code review of full codebase — no critical issues found
- Removed 10 redundant in-method imports in database.py (json, time already imported at top level)
- Renamed `session` variable to `session_entry` in entries.py to avoid shadowing Flask's session import
- 43 tests passing, no regressions

### January 21, 2026

**View PDF Button for Sessions**
- Added View PDF button (eye icon) to locked Session entries
- Generates single-session PDF for sharing with supervisors or documentation
- Uses same format as client file export (practice header, signature, edit history)
- Button appears in entry header next to Redact button

### February 1, 2026

**Financial Report Enhancements**
- Added attachment appendix option to Financial Reports
- Receipts and invoices attached to ledger entries can now be included in tax reports
- Images rendered inline in appendix, PDFs merged at end of report

### January 6-7, 2026

**Backup System Improvements**
- Backup now runs on session timeout (not just explicit logout)
- Post-backup command (rsync) now runs on all shutdown paths: logout, Ctrl+C, atexit
- WAL checkpoint happens BEFORE backup (was after), ensuring recent changes are captured
- Renamed backup frequency `startup` → `session` to reflect logout-based backup behavior

**Desktop Mode Enhancements**
- Implemented Libram-style heartbeat monitoring for packaged apps
- Server auto-terminates after 30s without browser requests when `EDGECASE_DESKTOP=1`
- Repurposed existing `/api/session-status` polling (already runs every 30s)

**UI Consistency**
- Moved Back button to top-right in Settings and Backups pages
- Changed restore dropdown from chain hierarchy to flat reverse-chronological list

### December 27-30, 2025

**Security Hardening**
- Replaced fixed encryption salt with per-installation unique salts
- Added PRAGMA password escaping to prevent SQL injection
- Implemented persistent SECRET_KEY generation
- Created comprehensive input validators
- Added login rate limiting (5 attempts → 5-minute lockout)
- Replaced deprecated PyPDF2 with pypdf
- Created SECURITY.md for open-source release

**App Relocatability**
- Fixed hardcoded paths throughout codebase
- Added EDGECASE_DATA environment variable support
- Server port now configurable via --port flag or EDGECASE_PORT
- Added --help flag with usage information

**Theme System**
- Added Ink, Slate, Parchment themes (from Synesius)
- Removed underused themes (Ocean Breeze, Sunset Glow, Garden Path, Warm Stone)
- Final theme set: EdgeCase (default), Ink, Slate, Parchment, Tutti-Frutti

**Production Readiness**
- Server disconnect overlay when heartbeat fails
- Client names removed from page titles (browser history privacy)
- Canadian spelling preserved in AI Scribe prompts
- Database reset feature in Settings (requires password + typing "RESET")

### December 14-16, 2025

**Comprehensive Testing Complete**
- Completed comprehensive testing of all features
- Created fictional test dataset (8 clients covering all scenarios)
- Tested all entry types, billing workflows, statements, exports, backups
- Fixed 7 minor UX/logic issues discovered during testing
- All 41 automated tests passing
- System verified production-ready for January 2026 launch

**Final Polish**
- Updated info card logic (Active Clients count, Sessions This Month)
- Improved Main View column order (Created / Last Session)
- Fixed link group validation (switched from alerts to styled modals)
- Session timeout client-side protection (activity tracking, keepalive pings)
- Date dropdown arrow alignment fix (Choices.js CSS override)

### December 5, 2025

**Bug Investigation Complete**
- Systematic review of 41 potential issues from checklist
- 38 items confirmed resolved (fixed, handled, or by design)
- 3 minor theoretical edge cases that fail gracefully
- Created Bug_Investigation_Log.md for reference

**Double-Login Fix**
- Fixed Safari/Firefox requiring two logins
- Root cause: session cookie race condition on redirect

**Ledger Autocomplete Refactor**
- Unified architecture for all three autocomplete fields
- Added income_payors table to schema

### December 2, 2025

**AI Scribe Feature**
- Local LLM integration using llama-cpp-python
- Gemma 4 12B QAT model (Q4_0 quantization, quantization-aware trained)
- Four text processing actions with SSE streaming

---

## ARCHITECTURE SUMMARY

### Blueprints (11 + app-level routes)
1. **ai** - AI Scribe functionality
2. **auth** - Login/logout, session management, v2 crypto migration
3. **backups** - Backup/restore system
4. **clients** - Client management, file viewing, session reports
5. **entries** - Entry CRUD (6 client types; now a package)
6. **ledger** - Income/Expense, financial reports
7. **links** - Link group management
8. **statements** - Statement generation, PDF, email, payments (now a package)
9. **scheduler** - Calendar integration
10. **types** - Client type management
11. **settings** - Practice configuration

Plus **app.py routes** (not a blueprint) - session status, keepalive, heartbeat, restore messages, template filters

### Key Files
| File | Lines | Purpose |
|------|-------|---------|
| core/database.py | ~623 | Database facade (composes the core/db/ mixins) |
| core/db/ | package | 8 domain mixins (settings, client_types, clients, edit_history, links, entries, ledger, retention) + errors leaf |
| utils/backup.py | ~1,280 | Backup/restore system |
| web/blueprints/entries/ | package | Entry CRUD (common + 8 per-type modules) |
| web/blueprints/statements/ | package | Statements (common + views/generation/payments/delivery) |
| ai/assistant.py | ~380 | LLM model management |
| web/blueprints/ai.py | ~350 | AI Scribe routes |
| web/app.py | ~505 | Flask initialization |
| web/utils.py | ~390 | Shared utilities |
| web/static/css/shared.css | ~2,360 | Common CSS patterns |

---

## SUCCESS CRITERIA - ALL MET ✅

### Functional Requirements
- ✅ Manage clients via web interface
- ✅ Create and customize client types
- ✅ Create all entry types (6 client + 2 ledger)
- ✅ Link clients for couples/family therapy
- ✅ Generate invoices and track payments
- ✅ Track income and expenses
- ✅ Generate financial reports
- ✅ Export entries as PDF
- ✅ Calendar integration
- ✅ Encrypted database (SQLCipher)
- ✅ Encrypted attachments (AES-256-GCM v2; Fernet on un-migrated v1 installs)
- ✅ Backup/restore system
- ✅ Session timeout for security
- ✅ File retention compliance
- ✅ AI-assisted note writing

### Quality Requirements
- ✅ Clean, modular codebase (11 blueprints, no god-files)
- ✅ External CSS/JS (no inline code)
- ✅ JSDoc documentation for IDE support
- ✅ Consistent naming conventions
- ✅ Professional UI with responsive design
- ✅ Automated tests for critical business logic (201 tests)

---

## KNOWN ISSUES

None critical. System is in active production use.

### Features Not Yet Tested with Real Data

The following features were extensively tested with test data during development but have not yet been used in production with real clients:

- **Guardian billing / split payments** - For billing minors' guardians separately
- **Link groups** - Couples, family, and group therapy billing
- **Tax calculations** - HST/GST on session fees (current practice doesn't charge tax)

These features passed all automated tests and manual testing in December 2025. First real-world use should be verified carefully.

---

## PRODUCTION MILESTONES

- **January 3, 2026:** First real client session using EdgeCase
- **AI Scribe:** Working well in production, generating quality session notes
- **Backups:** Running reliably on logout with rsync to Sentinel server

---

## GIT STATUS

**Branch:** main  
**Total Commits:** 822 (as of June 21, 2026)

**Recent Commits:**
```
8da5bb2 docs: audit + sync all docs to the refactored structure
fae6415 docs: record post-refactor bug hunt + ruff in CHANGELOG and Project Status
28f66ef build: add ruff to dev deps + a high-signal lint config
```

---

## ACCESS

- **Mac:** http://localhost:8080
- **iPad (same WiFi):** http://Ricks-MacBook-Air-M4.local:8080

### Start Server
```bash
cd ~/Applications/edgecase
source venv/bin/activate
python main.py
```

---

## DOCUMENTATION

| Document | Purpose |
|----------|---------|
| EdgeCase_Navigation_Map_v5_5.md | Quick reference, directory structure |
| EdgeCase_Project_Status.md | This file - current state |
| Database_Schema.md | Table definitions |
| Route_Reference.md | All routes by blueprint |
| Architecture_Decisions.md | Design rationale |
| CSS_Architecture.md | CSS organization |
| Bug_Investigation_Log.md | Production readiness audit |
| Flask_Double_Login_Fix.md | Technical reference |

---

*EdgeCase Equalizer - Practice Management for Solo Therapists*  
*"Every practice is an edge case"*  
*All Phases Complete: December 2, 2025*  
*In Production: January 3, 2026*
