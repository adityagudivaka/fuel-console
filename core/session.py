"""Server-side sessions behind a browser cookie, so a refresh does not sign the user out.

* The browser holds only a random 256-bit token in cookie ``afs_sid``.
* Firestore stores ``sessions/{sha256(token)}`` — a leaked database never reveals usable tokens.
* Each session is bound to the user-agent hash, has a hard expiry and is revocable
  (sign-out, password reset, login disabled, firm suspended / deleted).
* Streamlit cannot set HttpOnly cookies, so the cookie is written by a tiny script
  (``SameSite=Strict``, ``Secure`` on HTTPS).  See README → Security notes.
"""
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

import streamlit as st
from google.cloud.firestore_v1.base_query import FieldFilter

from . import db

COOKIE = "afs_sid"
REMEMBER_DAYS = 7          # "Keep me signed in" ticked: survives closing the browser
SHORT_HOURS = 12           # not ticked: survives a refresh, ends when the browser closes


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _ua_hash() -> str:
    try:
        ua = st.context.headers.get("User-Agent", "") or ""
    except Exception:
        ua = ""
    return hashlib.sha256(ua.encode("utf-8")).hexdigest()[:16]


def _now():
    return datetime.now(timezone.utc)


def create(username: str, firm_id, remember: bool) -> str:
    token = secrets.token_urlsafe(32)
    exp = _now() + (timedelta(days=REMEMBER_DAYS) if remember else timedelta(hours=SHORT_HOURS))
    db.platform("sessions").document(_hash(token)).set({
        "username": username, "firm_id": firm_id, "remember": bool(remember),
        "ua": _ua_hash(), "created_at": _now().isoformat(timespec="seconds"),
        "expires_at": exp.isoformat(timespec="seconds"),
    })
    return token


def lookup(token: str):
    """Return the session record for a cookie token, or None if unknown/expired/foreign."""
    if not token or not isinstance(token, str) or len(token) > 100:
        return None
    ref = db.platform("sessions").document(_hash(token))
    snap = ref.get()
    if not snap.exists:
        return None
    rec = snap.to_dict() or {}
    if rec.get("expires_at", "") <= _now().isoformat(timespec="seconds"):
        ref.delete()
        return None
    if rec.get("ua") and rec["ua"] != _ua_hash():
        return None
    return rec


def exists(token: str) -> bool:
    return bool(token) and db.platform("sessions").document(_hash(token)).get().exists


def revoke(token: str):
    if token:
        try:
            db.platform("sessions").document(_hash(token)).delete()
        except Exception:
            pass


def revoke_where(field: str, value):
    """Delete every session of a user (field='username') or of a firm (field='firm_id')."""
    q = db.platform("sessions").where(filter=FieldFilter(field, "==", value))
    for s in q.stream():
        s.reference.delete()


def cookie_token():
    try:
        return st.context.cookies.get(COOKIE)
    except Exception:
        return None


# ------------------------------------------------------------ browser side
def _secure_flag() -> str:
    try:
        url = st.context.url or ""
    except Exception:
        url = ""
    return "; Secure" if url.startswith("https://") else ""


def set_cookie_js(token: str, remember: bool) -> str:
    age = f"; Max-Age={REMEMBER_DAYS * 86400}" if remember else ""
    value = json.dumps(f"{COOKIE}={token}; Path=/; SameSite=Strict{age}{_secure_flag()}")
    return f"document.cookie = {value};"


def clear_cookie_js() -> str:
    value = json.dumps(f"{COOKIE}=; Path=/; Max-Age=0; SameSite=Strict{_secure_flag()}")
    return f"document.cookie = {value};"
