"""Authentication, roles and page-level authorisation (multi-firm).

* Passwords: bcrypt (cost 12), 8–64 chars.
* Progressive lock-out: 5 wrong attempts → 15 minute lock.
* ONE generic error for every failure (unknown user, wrong password, locked,
  disabled) and a bcrypt check on every path → no username enumeration.
* Logins are global (usernames are unique across the platform); each firm login
  carries a ``firm_id``.  The super admin has ``firm_id = None``.
* Permissions are enforced on the SERVER for every page render.
* Every user-management call re-checks on the server that the target login
  belongs to the caller's own firm (super admin excepted).
"""
import re
import time
from datetime import datetime, timedelta, timezone

import bcrypt
import streamlit as st
from google.cloud.firestore_v1.base_query import FieldFilter

from . import config, db, session, util

USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,32}$")
MAX_FAILS = 5
LOCK_MINUTES = 15
IDLE_SECONDS = 10 * 3600          # auto-logout after 10 h idle
REVALIDATE_SECONDS = 300          # re-read user, firm and session every 5 min
GENERIC_FAIL = "Invalid username or password (or the account is temporarily locked)."
SUPER = config.SUPER_ADMIN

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
    return db.platform("users")


def get_user(username: str):
    if not USERNAME_RE.fullmatch(username or ""):
        return None
    snap = _users().document(username).get()
    if not snap.exists:
        return None
    d = snap.to_dict() or {}
    d["username"] = snap.id
    return d


def _public(d: dict) -> dict:
    d = dict(d)
    d.pop("password_hash", None)
    return d


def list_users():
    """Super admin: every login. Firm admin: only logins of their own firm."""
    me = current_user()
    if me.get("role") == SUPER:
        snaps = _users().stream()
    elif me.get("role") == "admin":
        snaps = _users().where(filter=FieldFilter("firm_id", "==", db.current_firm_id())).stream()
    else:
        raise PermissionError("Admins only.")
    out = []
    for s in snaps:
        d = s.to_dict() or {}
        d["username"] = s.id
        out.append(_public(d))
    return sorted(out, key=lambda x: (str(x.get("firm_id") or ""), x.get("role", ""), x["username"]))


def needs_setup() -> bool:
    """True until the first super admin exists."""
    q = _users().where(filter=FieldFilter("role", "==", SUPER)).limit(1)
    return not any(True for _ in q.stream())


def _insert_user(username, name, role, password, firm_id, staff_id=None):
    _users().document(username).set({
        "name": (name or username).strip()[:60],
        "role": role,
        "firm_id": firm_id,
        "staff_id": staff_id or None,
        "password_hash": hash_pw(password),
        "active": True,
        "failed_count": 0,
        "locked_until": None,
        "theme": None,
        "created_at": util.now_utc_iso(),
        "created_by": current_user().get("username", "setup"),
    })


def _validate_new(username, password):
    err = check_username_rules(username) or check_password_rules(password)
    if err:
        return err
    if get_user(username):
        return "That username already exists."
    return None


def create_user(username, name, role, password, staff_id=None, firm_id=None):
    """Create a login.
    * firm admin → manager / pump boy / admin of THEIR OWN firm (firm_id argument ignored)
    * super admin → admin of any firm, or another super admin
    """
    username = (username or "").strip().lower()
    me = current_user()
    if me.get("role") == "admin":
        firm_id = db.current_firm_id()
        if role not in config.FIRM_ROLES:
            return "Unknown role."
        if role == "pump_boy":
            if not staff_id:
                return "Link the pump boy login to a staff record."
            if not db.get_doc("staff", staff_id):
                return "That staff record does not exist in your firm."
        else:
            staff_id = None
    elif me.get("role") == SUPER:
        if role == SUPER:
            firm_id = None
        elif role == "admin":
            f = db.get_firm(firm_id, fresh=True)
            if not f:
                return "Choose an existing firm."
        else:
            return "The super admin creates firm admins; firm admins create their own staff logins."
        staff_id = None
    else:
        return "You are not allowed to create logins."
    err = _validate_new(username, password)
    if err:
        return err
    _insert_user(username, name, role, password, firm_id, staff_id)
    _log("user_created", f"{username} ({role}) firm={firm_id}")
    return None


def create_first_super_admin(username, name, password):
    """First-run only (guarded by the setup key and needs_setup())."""
    username = (username or "").strip().lower()
    if not needs_setup():
        return "Setup has already been completed."
    err = _validate_new(username, password)
    if err:
        return err
    _insert_user(username, name, SUPER, password, None)
    db.platform_audit("first_setup", f"super admin '{username}' created", actor=username)
    return None


def _log(action, detail):
    """Firm users → firm audit log; super admin → platform audit."""
    db.audit(action, detail)


def can_manage(target: dict) -> bool:
    """Server-side check that the caller may manage this login."""
    me = current_user()
    if not target or not me:
        return False
    if me.get("role") == SUPER:
        return True
    if me.get("role") == "admin":
        try:
            fid = db.current_firm_id()
        except PermissionError:
            return False
        return target.get("role") != SUPER and target.get("firm_id") == fid
    return False


def _active_admins(firm_id):
    q = _users().where(filter=FieldFilter("firm_id", "==", firm_id))
    return [s.id for s in q.stream()
            if (s.to_dict() or {}).get("role") == "admin" and (s.to_dict() or {}).get("active", True)]


def _active_supers():
    q = _users().where(filter=FieldFilter("role", "==", SUPER))
    return [s.id for s in q.stream() if (s.to_dict() or {}).get("active", True)]


def update_user(username, *, name=None, role=None, staff_id=None, active=None):
    me = current_user()
    target = get_user(username)
    if not can_manage(target):
        db.audit("access_denied", f"update_user {username}")
        return "You cannot manage that login."
    role = role or target.get("role")
    active = target.get("active", True) if active is None else bool(active)
    if target.get("role") == SUPER and role != SUPER:
        return "A super admin cannot be turned into a firm login."
    if target.get("role") != SUPER and role not in config.FIRM_ROLES:
        return "Unknown role."
    if me.get("role") == SUPER and target.get("role") != SUPER and role != target.get("role"):
        return "Firm roles are managed by the firm's own admin."
    if username == me.get("username") and (not active or role != me.get("role")):
        return "You cannot disable or demote your own account."
    if target.get("role") == "admin" and (role != "admin" or not active):
        if _active_admins(target.get("firm_id")) == [username]:
            return "You cannot demote or disable the only active admin of a firm."
    if target.get("role") == SUPER and not active and _active_supers() == [username]:
        return "You cannot disable the only active super admin."
    if role == "pump_boy":
        if not staff_id:
            return "Link a staff record for pump-boy logins."
        if me.get("role") == "admin" and not db.get_doc("staff", staff_id):
            return "That staff record does not exist in your firm."
    patch = {"role": role, "active": active, "updated_at": util.now_utc_iso(),
             "updated_by": me.get("username"),
             "staff_id": staff_id if role == "pump_boy" else None}
    if name is not None:
        patch["name"] = (name or username).strip()[:60]
    _users().document(username).set(patch, merge=True)
    if not active or role != target.get("role"):
        session.revoke_where("username", username)
    _log("user_updated", f"{username} role={role} active={active}")
    return None


def set_password(username: str, password: str):
    target = get_user(username)
    if not can_manage(target):
        db.audit("access_denied", f"set_password {username}")
        return "You cannot manage that login."
    err = check_password_rules(password)
    if err:
        return err
    _users().document(username).set({"password_hash": hash_pw(password), "failed_count": 0,
                                     "locked_until": None, "updated_at": util.now_utc_iso()},
                                    merge=True)
    session.revoke_where("username", username)
    _log("password_reset", username)
    return None


def delete_user(username: str):
    me = current_user()
    target = get_user(username)
    if not can_manage(target):
        db.audit("access_denied", f"delete_user {username}")
        return "You cannot manage that login."
    if username == me.get("username"):
        return "You cannot delete your own login."
    if target.get("role") == "admin" and me.get("role") != SUPER \
            and _active_admins(target.get("firm_id")) == [username]:
        return "You cannot delete the only active admin of the firm."
    if target.get("role") == SUPER and _active_supers() == [username]:
        return "You cannot delete the only active super admin."
    session.revoke_where("username", username)
    _users().document(username).delete()
    _log("user_deleted", f"{username} ({target.get('role')}) firm={target.get('firm_id')}")
    return None


def set_theme(pref: str):
    u = current_user()
    if not u or pref not in ("light", "dark"):
        return
    _users().document(u["username"]).set({"theme": pref}, merge=True)
    st.session_state["user"]["theme"] = pref


# ------------------------------------------------------------------ login
def _firm_ok(rec) -> bool:
    if rec.get("role") == SUPER:
        return True
    f = db.get_firm(rec.get("firm_id"), fresh=True)
    return bool(f and f.get("active", True))


def login(username: str, password: str, remember: bool = False):
    u = (username or "").strip().lower()
    if not USERNAME_RE.fullmatch(u) or not password or len(password) > 64:
        verify_pw("x", _DUMMY_HASH)
        return False, GENERIC_FAIL
    rec = get_user(u)
    if not rec:
        verify_pw(password, _DUMMY_HASH)
        db.platform_audit("login_failed", f"unknown user '{u}'", actor="anonymous")
        return False, GENERIC_FAIL

    locked = rec.get("locked_until")
    if (locked and locked > util.now_utc_iso()) or not rec.get("active", True):
        verify_pw(password, _DUMMY_HASH)
        db.platform_audit("login_blocked", u, actor="anonymous", firm_id=rec.get("firm_id"))
        return False, GENERIC_FAIL

    if verify_pw(password, rec.get("password_hash", _DUMMY_HASH)):
        if not _firm_ok(rec):
            db.platform_audit("login_firm_suspended", u, actor=u, firm_id=rec.get("firm_id"))
            return False, "This firm's account is suspended. Please contact the platform administrator."
        _users().document(u).set({"failed_count": 0, "locked_until": None,
                                  "last_login": util.now_utc_iso()}, merge=True)
        token = session.create(u, rec.get("firm_id"), remember)
        _start_session(rec, token)
        queue_js(session.set_cookie_js(token, remember))
        db.audit("login_ok", u, actor=u)
        return True, ""

    fails = int(rec.get("failed_count", 0)) + 1
    patch = {"failed_count": fails}
    if fails >= MAX_FAILS:
        until = datetime.now(timezone.utc) + timedelta(minutes=LOCK_MINUTES)
        patch = {"failed_count": 0, "locked_until": until.isoformat(timespec="seconds")}
        db.platform_audit("account_locked", u, actor="anonymous", firm_id=rec.get("firm_id"))
    _users().document(u).set(patch, merge=True)
    db.platform_audit("login_failed", u, actor="anonymous", firm_id=rec.get("firm_id"))
    return False, GENERIC_FAIL


def restore_from_cookie() -> bool:
    """Called once per browser connection: resume a session from the afs_sid cookie."""
    token = session.cookie_token()
    if not token:
        return False
    try:
        s = session.lookup(token)
    except Exception:
        return False
    if not s:
        queue_js(session.clear_cookie_js())
        return False
    rec = get_user(s.get("username", ""))
    if (not rec or not rec.get("active", True) or rec.get("firm_id") != s.get("firm_id")
            or not _firm_ok(rec)):
        session.revoke(token)
        queue_js(session.clear_cookie_js())
        return False
    _start_session(rec, token)
    return True


def _start_session(rec: dict, token: str = None):
    st.session_state["user"] = {
        "username": rec["username"],
        "name": rec.get("name", rec["username"]),
        "role": rec.get("role", "pump_boy"),
        "staff_id": rec.get("staff_id"),
        "firm_id": rec.get("firm_id"),
        "theme": rec.get("theme"),
    }
    st.session_state["_sid"] = token
    st.session_state["last_seen"] = time.time()
    st.session_state["last_check"] = time.time()
    st.session_state["_theme_sync"] = True


def logout():
    u = st.session_state.get("user", {}).get("username")
    if u:
        db.audit("logout", u, actor=u)
    session.revoke(st.session_state.get("_sid"))
    for k in list(st.session_state.keys()):
        del st.session_state[k]
    # st.context.cookies keeps the old value for this connection: never restore again here.
    st.session_state["_restore_tried"] = True
    queue_js(session.clear_cookie_js())


def queue_js(js: str):
    st.session_state.setdefault("_js", []).append(js)


def is_logged_in() -> bool:
    return bool(st.session_state.get("user"))


def current_user() -> dict:
    return st.session_state.get("user") or {}


def touch():
    """Call on every run: idle timeout + periodic re-validation of user, firm and session."""
    now = time.time()
    if now - st.session_state.get("last_seen", now) > IDLE_SECONDS:
        logout()
        st.rerun()
    st.session_state["last_seen"] = now
    if now - st.session_state.get("last_check", 0) > REVALIDATE_SECONDS:
        u = st.session_state["user"]
        rec = get_user(u["username"])
        sid = st.session_state.get("_sid")
        if (not rec or not rec.get("active", True) or rec.get("firm_id") != u.get("firm_id")
                or not _firm_ok(rec) or (sid and not session.exists(sid))):
            logout()
            st.rerun()
        u.update({"name": rec.get("name", u["username"]), "role": rec.get("role", "pump_boy"),
                  "staff_id": rec.get("staff_id"), "theme": rec.get("theme")})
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
    if role == SUPER:
        return [p["id"] for p in config.PLATFORM_PAGES]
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
