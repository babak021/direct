#!/usr/bin/env python3
"""Backup encryption: X25519 + HKDF-SHA256 + AES-256-GCM, streamed in 1 MiB chunks.

The server keeps ONLY the public key (BACKUP_PUBKEY in .env), so a stolen server or backup file cannot be decrypted;
the private key stays with the owner, off the VPS. Runs inside the web image (it has `cryptography`).
  bkcrypt.py keygen             -> prints "PRIVATE PUBLIC"
  bkcrypt.py enc PUBLIC         stdin -> stdout
  bkcrypt.py dec                stdin -> stdout, private key read from env DIRECT_BACKUP_KEY (never argv)
File: MAGIC | eph_pub(32) | prefix(7) | chunks of [flag(1) | len(4) | ciphertext]; nonce = prefix | counter(4) | flag,
flag 1 marks the last chunk, so truncation, reordering and tampering all fail authentication.
"""
import base64
import os
import struct
import sys

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAGIC, CHUNK, RAW = b"DPBK1\n", 1 << 20, serialization.Encoding.Raw


def b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def unb64(s, tag):
    s = (s or "").strip()
    if not s.startswith(tag):
        raise SystemExit(f"key must start with {tag}")
    b = base64.urlsafe_b64decode(s[len(tag):] + "=" * (-len(s[len(tag):]) % 4))
    if len(b) != 32:
        raise SystemExit("bad key length")
    return b


def pub_raw(k):
    return k.public_key().public_bytes(RAW, serialization.PublicFormat.Raw)


def _key(shared, eph, rcp):
    return HKDF(hashes.SHA256(), 32, salt=eph + rcp, info=b"direct-panel backup v1").derive(shared)


def keygen():
    k = X25519PrivateKey.generate()
    return "DPK1-" + b64(k.private_bytes(RAW, serialization.PrivateFormat.Raw, serialization.NoEncryption())), "DPP1-" + b64(pub_raw(k))


def _read(f, n):
    b = f.read(n)
    while len(b) < n:
        more = f.read(n - len(b))
        if not more:
            break
        b += more
    return b


def enc(pub, src, dst):
    rcp = unb64(pub, "DPP1-")
    e = X25519PrivateKey.generate()
    eph, prefix = pub_raw(e), os.urandom(7)
    gcm = AESGCM(_key(e.exchange(X25519PublicKey.from_public_bytes(rcp)), eph, rcp))
    dst.write(MAGIC + eph + prefix)
    cur, i = _read(src, CHUNK), 0
    while True:
        nxt = _read(src, CHUNK) if len(cur) == CHUNK else b""
        last = 0 if nxt else 1
        ct = gcm.encrypt(prefix + struct.pack(">IB", i, last), cur, MAGIC)
        dst.write(struct.pack(">BI", last, len(ct)) + ct)
        if last:
            return
        cur, i = nxt, i + 1


def dec(priv, src, dst):
    k = X25519PrivateKey.from_private_bytes(unb64(priv, "DPK1-"))
    if _read(src, len(MAGIC)) != MAGIC:
        raise SystemExit("not an encrypted Direct Panel backup")
    eph, prefix = _read(src, 32), _read(src, 7)
    gcm = AESGCM(_key(k.exchange(X25519PublicKey.from_public_bytes(eph)), eph, pub_raw(k)))
    i = 0
    while True:
        head = _read(src, 5)
        if len(head) != 5:
            raise SystemExit("backup file is truncated")
        last, n = struct.unpack(">BI", head)
        if last not in (0, 1) or n > CHUNK + 16:
            raise SystemExit("backup file is damaged")
        try:
            dst.write(gcm.decrypt(prefix + struct.pack(">IB", i, last), _read(src, n), MAGIC))
        except Exception:
            raise SystemExit("wrong key, or the backup file was changed") from None
        if last:
            if src.read(1):
                raise SystemExit("backup file has extra data")
            return
        i += 1


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["keygen"]:
        print(*keygen())
    elif len(a) == 2 and a[0] == "enc":
        enc(a[1], sys.stdin.buffer, sys.stdout.buffer)
    elif a == ["dec"]:
        dec(os.environ.get("DIRECT_BACKUP_KEY", ""), sys.stdin.buffer, sys.stdout.buffer)
    else:
        raise SystemExit(__doc__)
