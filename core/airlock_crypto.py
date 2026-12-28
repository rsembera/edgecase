"""AirLock submission crypto (EdgeCase side).

AirLock is the online intake & consent service (notes/Intake_Service_Plan.md).
The one rule: the server that receives submissions can never read them. The
client's browser encrypts each completed form to a public key EdgeCase
generated; the private key lives only in EdgeCase's encrypted database.

Scheme, version 2 (notes/AirLock_PQ_Plan.md). A hybrid: two shared secrets, one
from P-256 and one from ML-KEM-768, feed one key. A form stays private as long
as either holds, so a future quantum computer that breaks P-256 still cannot
open a copy taken today.

    ephemeral P-256 keypair (browser)
    ss_ec        = ECDH(ephemeral_private, recipient_p256)  # 32-byte x-coordinate
    (kem, ss_pq) = ML-KEM-768 encapsulate(recipient_mlkem)  # 1088 B, 32 B
    key = HKDF-SHA256(ikm  = ss_ec || ss_pq,
                      salt = SHA-256(epk || kem || recipient_p256 || recipient_mlkem),
                      info = b"AirLock v2 " + key_id, length=32)
    ct  = AES-256-GCM(key, iv=12 random bytes, aad=build_aad(...))

Envelope (JSON, all binary fields base64url without padding):

    {"v": 2, "kid": key_id, "epk": raw uncompressed ephemeral point (65 B),
     "kem": ML-KEM ciphertext (1088 B), "iv": 12 B,
     "ct": ciphertext || 16-byte tag}

Version 1 is the same without ML-KEM: no "kem", ikm = ss_ec, salt = epk, info
"AirLock v1 ". It is what links issued under a P-256-only key produce. The key
settles the version: a hybrid key opens only version 2, so nobody can strip
the ML-KEM half off, and a P-256 key opens only version 1.

The browser uses WebCrypto and, for ML-KEM alone, noble-post-quantum; this
side is `cryptography` alone. tests/test_airlock_server_integration.py runs
the form page's own code against this file.

Associated data binds a ciphertext to the invitation, the form, and the exact
form-config and consent versions the client saw, so a blob cannot be replayed
under another invitation or relabelled as another form.

encrypt_for_testing() is the Python mirror of what the browser does. It exists
so the import side can be tested end to end before the AirLock server exists;
EdgeCase itself never encrypts submissions.
"""
import base64
import hashlib
import json
import os
import re
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, mlkem
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

AAD_PREFIX = "airlock/v1"
P256_BYTES = 65
MLKEM_BYTES = 1184
MLKEM_CIPHERTEXT_BYTES = 1088

# A one-page form encrypts to a few KB. Anything far past that is not a form.
MAX_ENVELOPE_BYTES = 64 * 1024

TOKEN_BYTES = 16      # 128-bit link token: 22 characters (was 32 bytes / 43 until 2026-09-29)
PIN_DIGITS = 6
FORMS = ("intake", "consent")


class AirLockDecryptError(Exception):
    """Any reason an envelope cannot be opened. Deliberately one type: the
    import screen reports "could not be decrypted" and never partially
    imports, whatever the cause."""


# ---------------------------------------------------------------------------
# encoding helpers
# ---------------------------------------------------------------------------

def b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64u_decode(text: str) -> bytes:
    if not isinstance(text, str):
        raise ValueError("expected base64url text")
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


# ---------------------------------------------------------------------------
# tokens and PINs
# ---------------------------------------------------------------------------

def new_token() -> str:
    """128-bit random invitation token, URL-safe: 22 characters, keeping the
    link short. Unguessable on its own; the PIN and its lockout sit on top."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def token_hash(token: str) -> str:
    """What the server stores and what the AAD carries. Plain SHA-256: with
    256 bits of entropy a slow hash buys nothing."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_pin() -> str:
    return f"{secrets.randbelow(10 ** PIN_DIGITS):0{PIN_DIGITS}d}"


# ---------------------------------------------------------------------------
# keypairs
# ---------------------------------------------------------------------------

def generate_keypair(hybrid=True):
    """Returns (key_id, private_pem, public_b64u).

    private_pem is two PEM blocks, P-256 then ML-KEM-768. public_b64u is the
    raw uncompressed point followed by the ML-KEM key. hybrid=False gives the
    P-256 halves alone, as every key was before version 2; tests use it to
    check that older links still work."""
    private_keys = [ec.generate_private_key(ec.SECP256R1())]
    if hybrid:
        private_keys.append(mlkem.MLKEM768PrivateKey.generate())
    private_pem = "".join(key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode("ascii") for key in private_keys)
    return secrets.token_hex(8), private_pem, public_from_private_pem(private_pem)


def is_hybrid(public_b64u: str) -> bool:
    return len(b64u_decode(public_b64u)) == P256_BYTES + MLKEM_BYTES


def _point(public_key) -> bytes:
    return public_key.public_bytes(serialization.Encoding.X962,
                                   serialization.PublicFormat.UncompressedPoint)


def _public_bytes(ec_key, kem_key) -> bytes:
    raw = _point(ec_key.public_key())
    return raw if kem_key is None else raw + kem_key.public_key().public_bytes_raw()


def public_from_private_pem(private_pem: str) -> str:
    return b64u_encode(_public_bytes(*_load_private(private_pem)))


_PEM_BLOCK = re.compile(r"-----BEGIN PRIVATE KEY-----.+?-----END PRIVATE KEY-----", re.S)


def _load_private(private_pem: str):
    """(P-256 key, ML-KEM key), the second None for a key from before the
    hybrid envelope."""
    keys = [serialization.load_pem_private_key(block.encode("ascii"), password=None)
            for block in _PEM_BLOCK.findall(private_pem)]
    if not keys or len(keys) > 2:
        raise ValueError("not an AirLock private key")
    if not isinstance(keys[0], ec.EllipticCurvePrivateKey) or keys[0].curve.name != "secp256r1":
        raise ValueError("not a P-256 private key")
    if len(keys) == 2 and not isinstance(keys[1], mlkem.MLKEM768PrivateKey):
        raise ValueError("not an ML-KEM-768 private key")
    return keys[0], keys[1] if len(keys) == 2 else None


# ---------------------------------------------------------------------------
# associated data and key derivation
# ---------------------------------------------------------------------------

def build_aad(invitation_hash: str, form: str, config_version: str,
              consent_version: str) -> bytes:
    """Newline-joined, so both sides can build it without a JSON canonicaliser.
    Fields may not contain newlines, which keeps the join unambiguous."""
    fields = [invitation_hash, form, config_version, consent_version]
    for f in fields:
        if not isinstance(f, str) or "\n" in f or "\r" in f:
            raise ValueError("AAD fields must be single-line strings")
    return "\n".join([AAD_PREFIX] + fields).encode("utf-8")


def _derive_key(ss_ec: bytes, epk_raw: bytes, key_id: str, ss_pq: bytes = None,
                kem_ct: bytes = None, recipient: bytes = None) -> bytes:
    """Version 1 with the first three; version 2 with all six. Both shared
    secrets are always 32 bytes, so joining them is unambiguous, as is
    joining the fixed-length parts of the salt."""
    if ss_pq is None:
        version, ikm, salt = 1, ss_ec, epk_raw
    else:
        version, ikm = 2, ss_ec + ss_pq
        salt = hashlib.sha256(epk_raw + kem_ct + recipient).digest()
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=f"AirLock v{version} {key_id}".encode("utf-8"),
    ).derive(ikm)


# ---------------------------------------------------------------------------
# decrypt (the only direction EdgeCase needs in production)
# ---------------------------------------------------------------------------

def decrypt_envelope(envelope, private_keys: dict, aad: bytes) -> bytes:
    """Open one submission.

    envelope: the JSON text (or already-parsed dict) received from AirLock.
    private_keys: {key_id: private_pem}; retired keys stay here until every
        invitation issued under them has closed.
    aad: build_aad(...) from EdgeCase's OWN record of the invitation, never
        from anything the server says about it.

    Raises AirLockDecryptError on every failure.
    """
    try:
        if isinstance(envelope, (str, bytes)):
            raw = envelope.encode("utf-8") if isinstance(envelope, str) else envelope
            if len(raw) > MAX_ENVELOPE_BYTES:
                raise AirLockDecryptError("envelope too large")
            envelope = json.loads(raw)
        if not isinstance(envelope, dict):
            raise AirLockDecryptError("envelope is not an object")
        if type(envelope.get("v")) is not int or envelope["v"] not in (1, 2):
            raise AirLockDecryptError("unsupported envelope version")

        kid = envelope.get("kid")
        if not isinstance(kid, str) or kid not in private_keys:
            raise AirLockDecryptError("unknown key id")
        ec_key, kem_key = _load_private(private_keys[kid])
        if envelope["v"] != (1 if kem_key is None else 2):
            raise AirLockDecryptError("envelope version does not match its key")

        epk_raw = b64u_decode(envelope.get("epk"))
        iv = b64u_decode(envelope.get("iv"))
        ct = b64u_decode(envelope.get("ct"))
        if len(epk_raw) != P256_BYTES or epk_raw[0] != 0x04:
            raise AirLockDecryptError("malformed ephemeral key")
        if len(iv) != 12:
            raise AirLockDecryptError("malformed iv")
        if len(ct) < 16 or len(ct) > MAX_ENVELOPE_BYTES:
            raise AirLockDecryptError("malformed ciphertext")

        # from_encoded_point rejects points not on the curve, which is what
        # stops invalid-curve attacks on the static key.
        epk = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), epk_raw)
        shared = ec_key.exchange(ec.ECDH(), epk)
        if kem_key is None:
            key = _derive_key(shared, epk_raw, kid)
        else:
            kem_ct = b64u_decode(envelope.get("kem"))
            if len(kem_ct) != MLKEM_CIPHERTEXT_BYTES:
                raise AirLockDecryptError("malformed ML-KEM ciphertext")
            # An altered ciphertext does not fail here: ML-KEM answers with an
            # unrelated secret, and the GCM tag is what refuses it.
            key = _derive_key(shared, epk_raw, kid, kem_key.decapsulate(kem_ct), kem_ct,
                              _public_bytes(ec_key, kem_key))
        return AESGCM(key).decrypt(iv, ct, aad)
    except AirLockDecryptError:
        raise
    except (InvalidTag, ValueError, TypeError, KeyError, UnicodeError,
            RecursionError) as exc:
        # ValueError covers json.JSONDecodeError, binascii.Error (bad
        # base64) and off-curve points. RecursionError is what json raises
        # for an envelope nested too deep to parse.
        raise AirLockDecryptError(type(exc).__name__) from None


# ---------------------------------------------------------------------------
# test-side mirror of the browser
# ---------------------------------------------------------------------------

def encrypt_for_testing(plaintext: bytes, public_b64u: str, key_id: str,
                        aad: bytes) -> str:
    """What the AirLock page does in the browser, in Python. Tests only."""
    published = b64u_decode(public_b64u)
    recipient = ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(), published[:P256_BYTES])
    ephemeral = ec.generate_private_key(ec.SECP256R1())
    epk_raw = _point(ephemeral.public_key())
    shared = ephemeral.exchange(ec.ECDH(), recipient)
    envelope = {"v": 1, "kid": key_id, "epk": b64u_encode(epk_raw)}
    if len(published) == P256_BYTES:
        key = _derive_key(shared, epk_raw, key_id)
    else:
        ss_pq, kem_ct = mlkem.MLKEM768PublicKey.from_public_bytes(
            published[P256_BYTES:]).encapsulate()
        key = _derive_key(shared, epk_raw, key_id, ss_pq, kem_ct, published)
        envelope.update(v=2, kem=b64u_encode(kem_ct))
    iv = os.urandom(12)
    ct = AESGCM(key).encrypt(iv, plaintext, aad)
    return json.dumps({**envelope, "iv": b64u_encode(iv), "ct": b64u_encode(ct)})
