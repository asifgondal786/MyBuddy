"""Local password hash. The password never leaves this PC."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from pathlib import Path

from core.config import ROOT

AUTH_PATH = ROOT / "memory" / "auth.json"
_ROUNDS = 200_000


def has_password(path: Path | None = None) -> bool:
    return (path or AUTH_PATH).exists()


def set_password(password: str, path: Path | None = None) -> None:
    if len(password) < 4:
        raise ValueError("Password kam az kam 4 characters ka ho.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ROUNDS)
    target = path or AUTH_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps({"salt": salt.hex(), "hash": digest.hex(), "rounds": _ROUNDS}),
        encoding="utf-8",
    )


def check_password(password: str, path: Path | None = None) -> bool:
    target = path or AUTH_PATH
    if not target.exists():
        return False
    data = json.loads(target.read_text(encoding="utf-8"))
    salt = bytes.fromhex(data["salt"])
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, int(data["rounds"])
    )
    return hmac.compare_digest(digest, bytes.fromhex(data["hash"]))
