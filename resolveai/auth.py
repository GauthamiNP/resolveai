"""Users, password hashing and role-based permissions for the operator dashboard.

Roles (each includes the ones above it):
  viewer    read cases, metrics and the audit log
  agent     also submit new refund requests
  reviewer  also approve/reject escalated cases, up to REVIEWER_LIMIT
  lead      also approve any amount (policy section 7: team-lead sign-off above $1,000)
  admin     everything, including user management via the CLI
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets

from . import db

ROLES = ["viewer", "agent", "reviewer", "lead", "admin"]
REVIEWER_LIMIT = 1000.00

PERMISSIONS = {
    "view": "viewer",
    "submit": "agent",
    "decide": "reviewer",
    "decide_any_amount": "lead",
    "manage_users": "admin",
}

# Demo accounts created by `python -m resolveai.seed`. Change or remove them before any real use.
DEMO_USERS = [
    ("admin", "admin", "resolveai-admin"),
    ("lead", "lead", "resolveai-lead"),
    ("reviewer", "reviewer", "resolveai-reviewer"),
    ("agent", "agent", "resolveai-agent"),
    ("viewer", "viewer", "resolveai-viewer"),
]

SCHEMA = """CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY, role TEXT NOT NULL, pw_hash TEXT NOT NULL, created_at TEXT)"""


def _ensure_table() -> None:
    with db.tx() as c:
        c.execute(SCHEMA)


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return f"pbkdf2_sha256$200000${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt, digest = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iters))
        return hmac.compare_digest(dk.hex(), digest)
    except ValueError:
        return False


def create_user(username: str, password: str, role: str) -> None:
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    _ensure_table()
    with db.tx() as c:
        c.execute("INSERT OR REPLACE INTO users VALUES (?,?,?,datetime('now'))",
                  (username, role, hash_password(password)))


def authenticate(username: str, password: str) -> dict | None:
    _ensure_table()
    u = db.row("SELECT username, role, pw_hash FROM users WHERE username=?", (username,))
    if u and verify_password(password, u["pw_hash"]):
        return {"username": u["username"], "role": u["role"]}
    # constant-ish time on unknown users
    verify_password(password, hash_password("x"))
    return None


def get_user(username: str) -> dict | None:
    _ensure_table()
    return db.row("SELECT username, role FROM users WHERE username=?", (username,))


def can(user: dict | None, permission: str) -> bool:
    if not user:
        return False
    return ROLES.index(user["role"]) >= ROLES.index(PERMISSIONS[permission])


def can_approve_amount(user: dict | None, amount: float) -> bool:
    if not can(user, "decide"):
        return False
    return amount <= REVIEWER_LIMIT or can(user, "decide_any_amount")


def seed_demo_users() -> None:
    for username, role, pw in DEMO_USERS:
        create_user(username, pw, role)


def session_secret() -> str:
    return os.environ.get("RESOLVEAI_SECRET") or _DEV_SECRET


_DEV_SECRET = secrets.token_hex(32)
