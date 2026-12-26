# Outside Review Brief — before the next release

**For:** an independent reviewer (a different AI model from the one that
wrote this code, or a person).
**Written:** 2026-12-23, updated 2026-12-26. **Reviewing:** `main` of
`github.com/rsembera/edgecase`, ahead of the release that follows 2.0.5.

## Why an outside review

Almost all of this code was written by Claude models working with the
owner, and every earlier review was done by Claude models too. An author
reviewing their own work shares their own blind spots. One example found
since the last review (2026-11-11), which read this code and missed it:
the backup retention setting was honoured by the manual "Back Up Now"
path and silently ignored by the automatic backup, the path nearly every
backup takes. Assume there are more like it. You are here to find what
the authors could not see.

## Ground rules

1. **Work only from a fresh clone of the public repository.** Never from
   the owner's working folder, which holds a live practice database,
   client attachments, keys, backups and a signature image. If you are
   offered access to anything but a clean clone, refuse it.
2. **Findings only.** Do not commit, push, open pull requests or change
   files. Deliver a report.
3. **No real data.** The repository contains none; create your own
   fictional data. Never ask for a real database, backup or client file.
4. **Claims need evidence.** Each finding must be something the owner can
   check without trusting you (see "What a finding looks like").

## What this is

EdgeCase Equalizer is a practice-management app for one psychotherapist
working alone: client files, session notes, billing, statements, backups.
It is a Flask app bound to localhost, wrapped in a desktop shell
(pywebview), with the database encrypted by SQLCipher and attachments
encrypted file by file. One user, one machine, no multi-user server. An
optional local language model ("AI Scribe") proofreads notes on the
machine. About 28,000 lines of Python and 23,000 of HTML/JS/CSS.

The data is health information under Ontario's PHIPA. The things that
must not happen, in order:

1. **Client data is lost or silently damaged** — a backup that cannot be
   restored, a restore that half-applies, an edit that vanishes, a locked
   record that changes.
2. **Client data reaches someone it should not** — on disk in the clear,
   in a log, a temp file, a cache, a PDF, a backup, or over the network.
3. **Money is wrong** — a payment, credit, tax line, statement total or
   report figure that does not equal what happened.
4. **The lock does not hold** — data readable without the password, a
   session that outlives logout or timeout, a route that answers without
   a login.

Read first: `SECURITY.md` (threat model), `docs/Architecture_Decisions.md`
(why things are the way they are), `CODE_REVIEW.md` (an earlier review),
`CHANGELOG.md` (dated record of every change), and for the online intake
feature `docs/Intake_Service_Plan.md` (its threat model is near the end).

## Scope

The whole repository is in scope. Spend most of your effort here:

**A. Everything changed since tag `v2.0.4`** (`git diff v2.0.4..main`) —
131 commits, none of it yet in a full public release:

- **AirLock, EdgeCase side** — online intake and consent forms: answers
  are encrypted in the client's browser, held on a separate server as
  ciphertext, then fetched, decrypted, reviewed and imported here.
  `core/airlock_*.py`, `core/db/airlock.py`, `web/blueprints/airlock.py`,
  `pdf/airlock_records.py`, the `airlock*.html` templates. Look hardest
  at the crypto (`core/airlock_crypto.py`), at import validation
  (`core/airlock_import.py`: everything in a submission is hostile input)
  and at key storage and rotation.
- **Payments** — payment reversal, credit handling, tax on credit,
  write-offs, guardian splits (`web/blueprints/statements/`, `core/db/`).
- **Backups** — name reservation, chains, retention pruning, the
  post-backup command, restore (`utils/backup.py`, `web/cli.py`,
  `web/blueprints/backups.py`).
- **Sessions and logout** — `web/session_state.py`, `web/app.py`,
  `web/blueprints/auth.py`, `desktop.py`.
- **AI Scribe** — long notes processed in sections (`ai/sections.py`,
  `web/blueprints/ai.py`): can text be lost, duplicated or reordered?
- **Wait List, file numbering, in-app dialogs** replacing every browser
  `alert()`/`confirm()`.

- **Library upgrades, 2026-12-26** — `cryptography` 46 → 51, pypdf 6 → 7,
  Pillow 12 → 13 (`CHANGELOG.md`). Look for behaviour that changed without
  a test noticing, above all in opening older encrypted files and in
  merging attachments into PDFs.

**B. What the last review did not read line by line:** the date/time
pickers, the Settings page script, the form-guard scripts
(`web/static/js/`), and PDF page layout (`pdf/`).

**C. A class of bug to hunt deliberately: two paths that should agree and
do not.** A setting, rule or safety check applied on one route and
forgotten on its twin: manual versus automatic, browser versus desktop
shell, create versus edit, logout versus timeout versus window close,
single client versus linked group. This is how the retention bug hid.

**D. A design not yet built: `docs/AirLock_PQ_Plan.md`.** AirLock's form
envelope uses P-256 today; this plan adds a hybrid with ML-KEM-768 after
the release under review. Review the design on paper: the way the two
shared secrets are combined, what is bound into the key derivation, the
choice of libraries, and the cutover that lets old and new envelopes
coexist. A flaw found now costs nothing to fix. The P-256 envelope being
"not post-quantum" is known and is not a finding.

## What a finding looks like

For each finding give:

- **Title and severity.** Critical: data loss, data exposure or the lock
  failing, reachable in normal use. High: the same, needing an unusual
  but plausible sequence; or wrong money. Medium: wrong behaviour without
  loss or exposure; a safety check that can be bypassed locally. Low:
  everything else worth fixing.
- **Where:** file and line, at a named commit.
- **What happens,** in one or two plain sentences, and who is affected.
- **How to see it:** exact steps or, better, a failing test. The suite
  runs with `pip install -r requirements-dev.txt` then `python -m pytest -q`
  (Python 3.14; some browser tests need Playwright and skip without it).
- **Confidence:** confirmed by running it, or inferred from reading. Say
  which. An inferred finding is welcome but must be labelled.

Keep three lists apart: **defects** (the code does not do what it means
to), **design disagreements** (it does what it means to and you think
that is wrong — say why, having read the recorded reason), and
**questions** (you could not tell). Do not pad. Ten real findings are
worth more than fifty maybes, and "I looked here and found nothing" is a
useful sentence: say what you covered and what you did not.

## What happens to your report

Each defect will be reproduced with a failing test before anything is
changed, then fixed and recorded in `CHANGELOG.md`. Where the authors
disagree with a finding, the owner sees both sides and decides. Findings
that do not reproduce will be recorded as such, with the reason.

## Part 2 — the AirLock server (only if you are given access)

The server half of AirLock lives in a separate, private repository. If
the owner gives you a clean copy, review it under the same rules. It is a
small Python service that issues invitation links, serves the client form
page, stores submissions it cannot read, and hands them to EdgeCase over
an authenticated admin channel on a private network. Its promises: the
server never holds plaintext answers or the private key; a link works
only with its PIN and only until its forms are in; five wrong PINs kill a
link; stored submissions are deleted after import or after 30 days. Try
to break each one. The client page's JavaScript does the encryption, so
read it as carefully as the Python.
