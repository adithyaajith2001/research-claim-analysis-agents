"""
Server-side accounts for ResearchClaimAI.

Before this, accounts lived only in the browser, and the API accepted any
request. That is fine on a laptop, but once the site is on the internet
anyone could run analyses on the team's Gemini key or read another
account's history by guessing an email. This module fixes both:

- Sign-in goes through Firebase (email/password and Google). The browser
  sends the Firebase ID token and the server verifies it with Google before
  trusting the email, so the server stores no passwords and keeps working
  on hosts whose disk is wiped on restart (Render's free tier).
- Fallback for local use without Firebase email/password: accounts stored on
  the server (data/users.json) with PBKDF2-SHA256 hashes (200,000 rounds).
- Every signed-in request carries a signed token (HMAC-SHA256, 14 days).
- Each account may start RCAI_DAILY_LIMIT new analyses per day (default 20;
  saved reports do not count).

Settings (backend/.env):
    RCAI_AUTH=off           turn all checks off (local evaluation scripts)
    RCAI_AUTH_SECRET=...    token signing key; set it on the server so
                            sign-ins survive a restart. Generated and saved
                            to data/auth_secret.txt if not set.
    RCAI_DAILY_LIMIT=20     new analyses per account per day (0 = no limit)
    FIREBASE_PROJECT_ID=researchclaimai   for Google sign-in
"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
USERS_FILE = DATA_DIR / "users.json"
USAGE_FILE = DATA_DIR / "usage.json"
SECRET_FILE = DATA_DIR / "auth_secret.txt"

TOKEN_DAYS = 14
PBKDF2_ROUNDS = 200_000
MIN_PASSWORD = 8

_LOCK = threading.Lock()
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def auth_enabled() -> bool:
    return os.getenv("RCAI_AUTH", "on").strip().lower() != "off"


def daily_limit() -> int:
    try:
        return max(0, int(os.getenv("RCAI_DAILY_LIMIT", "20")))
    except ValueError:
        return 20


def normalise_email(email) -> str:
    return str(email or "").strip().lower()


# ---------------------------------------------------------------- storage

def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write(path: Path, data) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(path)


def _secret() -> bytes:
    env = os.getenv("RCAI_AUTH_SECRET", "").strip()
    if env:
        return env.encode()
    with _LOCK:
        if SECRET_FILE.exists():
            return SECRET_FILE.read_text().strip().encode()
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        value = secrets.token_urlsafe(48)
        SECRET_FILE.write_text(value)
        return value.encode()


# ---------------------------------------------------------------- passwords

def hash_password(password: str, salt: str = None) -> tuple:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt.encode(), PBKDF2_ROUNDS
    ).hex()
    return salt, digest


def _check_password(password: str, salt: str, expected: str) -> bool:
    _, digest = hash_password(password, salt)
    return hmac.compare_digest(digest, expected)


# ---------------------------------------------------------------- tokens

def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_token(user: dict) -> str:
    payload = {
        "email": user["email"],
        "name": user.get("name") or user["email"],
        "provider": user.get("provider", "password"),
        "exp": int(time.time()) + TOKEN_DAYS * 86400,
    }
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    signature = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{signature}"


def read_token(token: str) -> dict:
    try:
        body, signature = str(token or "").split(".", 1)
        expected = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError("bad signature")
        payload = json.loads(_unb64(body))
    except Exception:
        raise AuthError(401, "Please sign in again.")
    if payload.get("exp", 0) < time.time():
        raise AuthError(401, "Your sign-in has expired. Please sign in again.")
    return payload


def user_from_header(authorization: str) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthError(401, "Please sign in to use ResearchClaimAI.")
    return read_token(authorization.split(" ", 1)[1].strip())


# ---------------------------------------------------------------- accounts

def _public(user: dict, provider: str) -> dict:
    session = {
        "name": user.get("name") or user["email"],
        "email": user["email"],
        "provider": provider,
        "createdAt": user.get("created_at"),
    }
    if user.get("photo_url"):
        session["photoURL"] = user["photo_url"]
    session["token"] = make_token(session)
    return session


def signup(name: str, email: str, password: str) -> dict:
    email = normalise_email(email)
    if not EMAIL_PATTERN.match(email):
        raise AuthError(400, "Please enter a valid email address.")
    if len(password or "") < MIN_PASSWORD:
        raise AuthError(400, f"Use a password of at least {MIN_PASSWORD} characters.")
    with _LOCK:
        users = _read(USERS_FILE, {})
        if email in users and users[email].get("password_hash"):
            raise AuthError(409, "An account with this email already exists. Please log in.")
        salt, digest = hash_password(password)
        user = users.get(email, {})
        user.update({
            "email": email,
            "name": str(name or "").strip() or email,
            "salt": salt,
            "password_hash": digest,
            "created_at": user.get("created_at") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        })
        users[email] = user
        _write(USERS_FILE, users)
    return _public(user, "password")


def login(email: str, password: str) -> dict:
    email = normalise_email(email)
    users = _read(USERS_FILE, {})
    user = users.get(email)
    if not user or not user.get("password_hash"):
        # Same work either way, so response time does not reveal accounts.
        hash_password(password or "", "0" * 32)
        raise AuthError(401, "Invalid email or password. Please try again.")
    if not _check_password(password or "", user["salt"], user["password_hash"]):
        raise AuthError(401, "Invalid email or password. Please try again.")
    return _public(user, "password")


def firebase_login(id_token: str) -> dict:
    """Verify a Firebase ID token with Google, then sign the user in."""
    project = os.getenv("FIREBASE_PROJECT_ID", "researchclaimai")
    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token as google_id_token

        claims = google_id_token.verify_firebase_token(
            id_token, google_requests.Request(), audience=project
        )
    except Exception as error:
        raise AuthError(401, f"Google sign-in could not be verified ({error.__class__.__name__}).")
    if not claims or not claims.get("email"):
        raise AuthError(401, "Sign-in did not return an email address.")

    method = (claims.get("firebase") or {}).get("sign_in_provider", "")
    provider = "google" if method == "google.com" else "password"
    # Google accounts must come with a verified email. Firebase allows one
    # account per email, so an email/password sign-up cannot take over an
    # existing address.
    if provider == "google" and not claims.get("email_verified", False):
        raise AuthError(401, "Google sign-in did not return a verified email.")

    user = {
        "email": normalise_email(claims["email"]),
        "name": claims.get("name") or normalise_email(claims["email"]),
        "photo_url": claims.get("picture"),
        "created_at": None,
    }
    return _public(user, provider)


google_login = firebase_login  # older name


def rename(email: str, name: str, provider: str) -> dict:
    """New display name; issues a fresh token carrying it."""
    name = str(name or "").strip()
    if not name:
        raise AuthError(400, "Name cannot be empty.")
    email = normalise_email(email)
    with _LOCK:
        users = _read(USERS_FILE, {})
        if email in users:  # server-stored account (local fallback)
            users[email]["name"] = name
            _write(USERS_FILE, users)
    return _public({"email": email, "name": name}, provider)


# ---------------------------------------------------------------- daily limit

def use_quota(email: str) -> int:
    """Count one new analysis; raise 429 when the day's limit is reached."""
    limit = daily_limit()
    if limit == 0:
        return -1
    today = time.strftime("%Y-%m-%d", time.gmtime())
    with _LOCK:
        usage = _read(USAGE_FILE, {})
        usage = {key: value for key, value in usage.items() if key.endswith(today)}
        key = f"{normalise_email(email)}|{today}"
        used = usage.get(key, 0)
        if used >= limit:
            raise AuthError(
                429,
                f"You have used today's {limit} analyses. Saved reports still open; "
                "new analyses are available again tomorrow (UTC).",
            )
        usage[key] = used + 1
        _write(USAGE_FILE, usage)
    return limit - used - 1
