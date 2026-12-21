"""Authentication, roles and page-level authorisation.

* Passwords: bcrypt (cost 12), 8–64 chars.
* Progressive lock-out: 5 wrong attempts → 15 minute lock.
* Generic error messages (no user enumeration), constant-ish timing.
* Permissions are enforced on the SERVER for every page render.
"""
import re
import time
from datetime import datetime, timedelta, timezone

import bcrypt
import streamlit as st

from . import config, db, util

USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,32}$")
MAX_FAILS = 5
LOCK_MINUTES = 15
IDLE_SECONDS = 10 * 3600          # auto-logout after 10 h idle
REVALIDATE_SECONDS = 300          # re-read the user record every 5 min
GENERIC_FAIL = "Invalid username or password."

_DUMMY_HASH = bcrypt.hashpw(b"timing-equaliser", bcrypt.gensalt(12)).decode()


# --------------------------------------------------------------- passwords
def hash_pw(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt(12)).decode()


def verify_pw(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def check_password_rules(pw: str):
    if not pw or len(pw) < 8:
        return "Password must be at least 8 characters."
    if len(pw) > 64:
        return "Password must be at most 64 characters."
    if pw.lower() in {"password", "12345678", "123456789", "qwertyuiop", "password1"}:
        return "That password is too common — choose another."
    return None


def check_username_rules(u: str):
    if not USERNAME_RE.fullmatch(u or ""):
        return "Username: 3–32 characters, lowercase letters, digits, dot, dash or underscore."
    return None


# ------------------------------------------------------------------ users
def _users():
    return db.client().collection("users")


def get_user(username: str):
    snap = _users().document(username).get()
    if not snap.exists:
        return None
    d = snap.to_dict() or {}
    d["username"] = snap.id
    return d


def list_users():
    out = []
    for s in _users().stream():
        d = s.to_dict() or {}
        d["username"] = s.id
        d.pop("password_hash", None)
        out.append(d)
    return sorted(out, key=lambda x: (x.get("role", ""), x["username"]))


def needs_setup() -> bool:
    return not any(True for _ in _users().limit(1).stream())


def create_user(username, name, role, password, staff_id=None):
    username = (username or "").strip().lower()
    err = check_username_rules(username) or check_password_rules(password)
    if err:
        return err
    if role not in config.ROLES:
        return "Unknown role."
    if get_user(username):
        return "That username already exists."
    if role == "pump_boy" and not staff_id:
        return "Link the pump boy login to a staff record."
    db.set_doc("users", username, {
        "name": (name or username).strip()[:60],
        "role": role,
        "staff_id": staff_id or None,
        "password_hash": hash_pw(password),
        "active": True,
        "failed_count": 0,
        "locked_until": None,
    }, merge=False, new=True)
    db.audit("user_created", f"{username} ({role})")
    return None


def set_password(username: str, password: str):
    err = check_password_rules(password)
    if err:
        return err
    db.update_doc("users", username, {"password_hash": hash_pw(password),
                                      "failed_count": 0, "locked_until": None})
    db.audit("password_reset", username)
    return None


# ------------------------------------------------------------------ login
def login(username: str, password: str):
    u = (username or "").strip().lower()
    if not USERNAME_RE.fullmatch(u) or not password or len(password) > 64:
        verify_pw("x", _DUMMY_HASH)
        return False, GENERIC_FAIL
    rec = get_user(u)
    if not rec:
        verify_pw(password, _DUMMY_HASH)
        db.audit("login_failed", f"unknown user '{u}'", actor="anonymous")
        return False, GENERIC_FAIL

    locked = rec.get("locked_until")
    if locked and locked > util.now_utc_iso():
        return False, "Too many failed attempts. Please try again in a few minutes."
    if not rec.get("active", True):
        verify_pw(password, _DUMMY_HASH)
        return False, GENERIC_FAIL

    if verify_pw(password, rec.get("password_hash", _DUMMY_HASH)):
        db.client().collection("users").document(u).set(
            {"failed_count": 0, "locked_until": None, "last_login": util.now_utc_iso()},
            merge=True)
        _start_session(rec)
        db.audit("login_ok", u, actor=u)
        return True, ""

    fails = int(rec.get("failed_count", 0)) + 1
    patch = {"failed_count": fails}
    if fails >= MAX_FAILS:
        until = datetime.now(timezone.utc) + timedelta(minutes=LOCK_MINUTES)
        patch = {"failed_count": 0, "locked_until": until.isoformat(timespec="seconds")}
        db.audit("account_locked", u, actor="anonymous")
    db.client().collection("users").document(u).set(patch, merge=True)
    db.audit("login_failed", u, actor="anonymous")
    return False, GENERIC_FAIL


def _start_session(rec: dict):
    st.session_state["user"] = {
        "username": rec["username"],
        "name": rec.get("name", rec["username"]),
        "role": rec.get("role", "pump_boy"),
        "staff_id": rec.get("staff_id"),
    }
    st.session_state["last_seen"] = time.time()
    st.session_state["last_check"] = time.time()


def logout():
    u = st.session_state.get("user", {}).get("username")
    if u:
        db.audit("logout", u, actor=u)
    for k in list(st.session_state.keys()):
        del st.session_state[k]


def is_logged_in() -> bool:
    return bool(st.session_state.get("user"))


def current_user() -> dict:
    return st.session_state.get("user") or {}


def touch():
    """Call on every run: idle timeout + periodic re-validation of the account."""
    now = time.time()
    if now - st.session_state.get("last_seen", now) > IDLE_SECONDS:
        logout()
        st.rerun()
    st.session_state["last_seen"] = now
    if now - st.session_state.get("last_check", 0) > REVALIDATE_SECONDS:
        u = st.session_state["user"]["username"]
        rec = get_user(u)
        if not rec or not rec.get("active", True):
            logout()
            st.rerun()
        st.session_state["user"].update({
            "name": rec.get("name", u), "role": rec.get("role", "pump_boy"),
            "staff_id": rec.get("staff_id")})
        st.session_state["last_check"] = now


# ------------------------------------------------------------ permissions
def permissions() -> dict:
    stored = db.get_config("permissions", {})
    out = {}
    for role, dflt in config.DEFAULT_PERMISSIONS.items():
        r = stored.get(role, {}) or {}
        pages = r.get("pages", dflt["pages"])
        out[role] = {
            "pages": [p for p in pages if p in config.ASSIGNABLE],
            "can_delete": bool(r.get("can_delete", dflt["can_delete"])),
        }
    return out


def allowed_pages(role: str):
    if role == "admin":
        return [p["id"] for p in config.PAGES]
    return permissions().get(role, {"pages": []})["pages"]


def can_delete(role: str) -> bool:
    return role == "admin" or permissions().get(role, {}).get("can_delete", False)


def require_page(page_id: str) -> bool:
    """Server-side gate used by every page. Deny by default."""
    user = current_user()
    if not user or page_id not in allowed_pages(user.get("role", "")):
        st.error("You do not have access to this page.")
        db.audit("access_denied", page_id)
        return False
    return True
