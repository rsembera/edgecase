# AirLock Post-Quantum Plan

**Status:** built 2026-12-28 (steps 2 to 6 and 8). Left: the Linux check in
step 1, and step 7 on real phones and browsers once the server is updated.

**Where the build differs from the plan below:**

- The server checks the shape of every envelope as well as the public key;
  the plan mentioned only the key. It now accepts version 2, with a `kem` of
  exactly 1088 bytes, and only for a hybrid key.
- The key settles the version on all three sides. A hybrid key never opens a
  version 1 envelope, so the ML-KEM half cannot be stripped off.
- No manual rotation. EdgeCase makes a hybrid key the first time it needs an
  active key and finds an older one; the older key is kept.
- noble-post-quantum no longer publishes a standalone file, so ours is built
  from its npm package at a pinned version (0.8.1) with registry signatures
  checked (`tools/build_mlkem.sh` in the AirLock repository). The file's
  SHA-256 is held by a test.
- The page loads that file before asking for the PIN, so a browser that
  cannot run it says so before anything is typed.
- Retired keys are deleted once nothing can need them: 31 days after their last
  link expired, and not while a submission waits for review. (Changed after
  the outside review, 2026-12-28; they used to be kept for good.)
- A form opens only with the key its invitation was issued under. EdgeCase used
  to try any key it held, so a changed row on the server could have moved a new
  link to an old P-256-only key without anyone seeing it.

## Why

AirLock submissions are encrypted in the client's browser to a P-256 key
EdgeCase generated (`core/airlock_crypto.py`, envelope v1). P-256 is
public-key cryptography, which a future quantum computer breaks. The risk is
"harvest now, decrypt later": someone who copies encrypted submissions today
could read them years from now, and intake forms are health information that
stays sensitive for decades.

The exposure is already small:

- **In transit:** already post-quantum. Sentinel's nginx (OpenSSL 3.5)
  negotiates the hybrid `X25519MLKEM768` TLS group; verified 2026-12-03.
- **On the server:** a submission is deleted once EdgeCase imports it, and
  AirLock purges anything older than 30 days (`RETENTION_SECONDS`).

What's left is the envelope itself, for the window a submission waits on
Sentinel. This plan closes that.

**Out of scope:** everything at rest (SQLCipher, AES-GCM, Argon2id, HKDF) is
symmetric and not meaningfully weakened by quantum computers. The TLS
certificate's ECDSA signature only matters against a live attacker, not
harvested data.

## Design: envelope v2, hybrid P-256 + ML-KEM-768

The form stays safe as long as either half holds up.

    browser (as v1)      ephemeral P-256 keypair; ss_ec = ECDH(eph, recipient_ec)
    browser (new)        (kem_ct, ss_pq) = ML-KEM-768.encapsulate(recipient_pq)
    key = HKDF-SHA256(ikm  = ss_ec || ss_pq,
                      salt = SHA-256(epk_raw || kem_ct || recipient_ec || recipient_pq),
                      info = b"AirLock v2 " + key_id, length = 32)
    ct  = AES-256-GCM(key, iv, aad)          # aad exactly as v1

    envelope: {"v": 2, "kid", "epk", "kem": kem_ct (1088 B), "iv", "ct"}

**We combine the two secrets ourselves; we don't use a library's ready-made
hybrid.** Both sides are ours, so a combiner we wrote is trivially identical
in JS and Python. A packaged hybrid (e.g. noble's `ml_kem768_p256`) would
have to match a Python implementation byte for byte. Binding both
ciphertexts and both recipient keys into the salt follows the X-Wing
approach.

**Libraries:**

- **Python:** `cryptography` ≥ 48 ships ML-KEM (`asymmetric.mlkem`). On
  2026-12-03, 51.0.0 did an ML-KEM-768 round trip on the Mac from the stock
  wheel, with no compiled extras and no packaging changes. EdgeCase was
  upgraded to 51.0.1 on 2026-12-26.
- **Browser:** `noble-post-quantum` (paulmillr), only its `ml_kem768`,
  vendored as the standalone file at a pinned exact version with its
  checksum recorded. It's pure JS, so it runs the same on any modern
  browser, old phones included. We don't depend on native WebCrypto ML-KEM.
  P-256, HKDF and AES-GCM stay on WebCrypto. Its stated lack of side-channel
  protection doesn't matter for one encapsulation in the client's own
  browser.

## Cutover without a flag day

The form page picks the envelope version from the public key it's given:
a P-256-only key means v1, a hybrid key means v2. Invitations already bind
a `key_id`, and EdgeCase already rotates keys and keeps retired ones for
decryption (`airlock_rotate_keypair`, `airlock_private_keys`).

1. Deploy the AirLock page and server first. They still produce v1, because
   every published key is still P-256.
2. Release EdgeCase with v2 decryption, then rotate to a hybrid key. New
   invitations get v2. Pending ones keep their old key and stay v1, and
   they still decrypt.
3. 30 days later no v1 submission can exist. **Richard decides** whether to
   remove v1 decryption or keep it.

## Steps

1. **Done on the Mac 2026-12-26 (to 51.0.1); the Linux wheel on Apollo is
   still to check.** Upgrade `cryptography` in EdgeCase.
   Versions 47–49 removed old algorithms (binary curves, CFB/OFB/Camellia
   modes, the private HKDF extract). Full suite plus `test_migrate_crypto` /
   `test_migrate_v3`, since the v1 Fernet migration code must keep working.
   Check the Linux wheel on Apollo.
2. **Hybrid keypair:** `airlock_ensure_keypair` / `rotate` generate an
   ML-KEM-768 key alongside P-256. The private seed goes in the same
   encrypted store, and the public key is published as one string carrying
   both halves.
3. **Python v2:** `decrypt` accepts v1 and v2. Add v2 to `encrypt_for_testing`.
   Size checks: `kem` must be exactly 1088 B.
4. **AirLock server:** the public-key validator (`admin.put_public_key`)
   accepts the hybrid format.
5. **AirLock page:** vendor noble, encrypt v2 when the key is hybrid.
6. **Cross-language tests:** extend the existing Node WebCrypto test in
   `tests/test_airlock_crypto.py` so the browser code plus vendored noble
   encrypts and Python decrypts. Red against current code first.
7. **Manual round trip** on the testing database: Safari on iPhone, Chrome,
   and Firefox each submit, and each imports.
8. **Record the decision** in `Architecture_Decisions.md`.
