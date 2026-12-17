"""SQLite-backed authentication with PBKDF2 password hashing and expiring sessions."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, Field

from .db import now, transaction

SESSION_HOURS = 24


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=160)
    name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=6, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=160)
    password: str = Field(min_length=1, max_length=128)


def hash_password(password: str, *, salt_hex: str | None = None) -> str:
    salt = salt_hex or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt, expected = stored_hash.split("$", 1)
    actual = hash_password(password, salt_hex=salt).split("$", 1)[1]
    return hmac.compare_digest(actual, expected)


def ensure_default_admin(db_path: str) -> None:
    """Seed one default SQLite reviewer account only when the users table is empty."""
    with transaction(db_path) as con:
        count = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if count == 0:
            con.execute(
                "INSERT INTO users(email,name,role,password_hash,created_at) VALUES(?,?,?,?,?)",
                (
                    "admin@technova.local",
                    "TechNova Reviewer",
                    "admin",
                    hash_password("LeadPilot@2026"),
                    now(),
                ),
            )


def _create_session(con, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    created = datetime.now(timezone.utc)
    expires = created + timedelta(hours=SESSION_HOURS)
    con.execute(
        "INSERT INTO sessions(token,user_id,created_at,expires_at) VALUES(?,?,?,?)",
        (token, user_id, created.isoformat(), expires.isoformat()),
    )
    return token


def register_user(req: RegisterRequest, db_path: str) -> dict:
    norm_email = req.email.strip().lower()
    with transaction(db_path) as con:
        existing = con.execute("SELECT id FROM users WHERE email=?", (norm_email,)).fetchone()
        if existing:
            raise ValueError("Email already registered")
        cur = con.execute(
            "INSERT INTO users(email,name,role,password_hash,created_at) VALUES(?,?,?,?,?)",
            (norm_email, req.name.strip(), "reviewer", hash_password(req.password), now()),
        )
        user_id = cur.lastrowid
        token = _create_session(con, user_id)
    return {
        "token": token,
        "user": {"id": user_id, "email": norm_email, "name": req.name.strip(), "role": "reviewer"},
    }


def login_user(req: LoginRequest, db_path: str) -> dict:
    ensure_default_admin(db_path)
    norm_email = req.email.strip().lower()
    with transaction(db_path) as con:
        user = con.execute("SELECT * FROM users WHERE email=?", (norm_email,)).fetchone()
        if user is None or not verify_password(req.password, user["password_hash"]):
            raise PermissionError("Invalid email or password")
        token = _create_session(con, user["id"])
        return {
            "token": token,
            "user": {
                "id": user["id"],
                "email": user["email"],
                "name": user["name"],
                "role": user["role"],
            },
        }


def get_session_user(token: str, db_path: str) -> dict | None:
    if not token:
        return None
    with transaction(db_path) as con:
        row = con.execute(
            "SELECT s.expires_at, u.id, u.email, u.name, u.role "
            "FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token=?",
            (token,),
        ).fetchone()
        if row is None:
            return None
        if row["expires_at"] <= now():
            con.execute("DELETE FROM sessions WHERE token=?", (token,))
            return None
        return {"id": row["id"], "email": row["email"], "name": row["name"], "role": row["role"]}


def logout_user(token: str, db_path: str) -> None:
    if not token:
        return
    with transaction(db_path) as con:
        con.execute("DELETE FROM sessions WHERE token=?", (token,))
