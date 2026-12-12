"""Secrets at rest (Zernio key, bot tokens, webhook secrets). FERNET_KEY lives only in .env (root, 600).
Rotation: put a new key FIRST, keep the old one after a comma (FERNET_KEY=new,old), restart, run
`manage.py rotate_keys`, then drop the old key. New values are always written with the first key."""
import os
from cryptography.fernet import Fernet, MultiFernet

_f = MultiFernet([Fernet(k.strip()) for k in os.environ["FERNET_KEY"].split(",") if k.strip()])


def enc(s: str) -> str:
    return _f.encrypt(s.encode()).decode()


def dec(s: str) -> str:
    return _f.decrypt(s.encode()).decode()


def rotate(s: str) -> str:
    return _f.rotate(s.encode()).decode()
