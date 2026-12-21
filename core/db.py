"""Firestore access layer (server-side only, via the Firebase Admin SDK).

Data layout
-----------
* ``firms/{firm_id}``                         – firm record (name, short, omc, active…)
* ``firms/{firm_id}/<collection>/{doc}``       – ALL business data of that firm,
  including ``app_config`` and ``audit_log``
* ``users/{username}``                         – logins (``firm_id`` field; None for super admin)
* ``sessions/{sha256(token)}``                 – "stay signed in" sessions
* ``platform_audit``                           – auth / platform events

Firm isolation
--------------
Every firm-scoped function below takes the firm id from the signed-in user's
server-side session (``st.session_state["user"]["firm_id"]``) — never from a
parameter, a URL or the browser.  The firm id is also an explicit argument of
every cached reader, so it is part of every cache key and one firm can never be
served another firm's cached data.  The super admin has no firm id, so every
firm-scoped call made by the super admin raises ``PermissionError``.
"""
import math
import re

import firebase_admin
import streamlit as st
from firebase_admin import credentials, firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from . import util

PLATFORM_COLS = {"firms", "users", "sessions", "platform_audit"}
FIRM_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,28}[a-z0-9]$")
_COL_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
SUPER_ADMIN = "super_admin"


@st.cache_resource(show_spinner=False)
def client():
    cfg = dict(st.secrets["firebase"])
    cfg["private_key"] = str(cfg.get("private_key", "")).replace("\\n", "\n")
    try:
        app = firebase_admin.get_app()
    except ValueError:
        app = firebase_admin.initialize_app(credentials.Certificate(cfg))
    return firestore.client(app)


def clear_cache():
    _list.clear()
    _cfg.clear()
    _firm_doc.clear()
    _firms.clear()


# --------------------------------------------------------------- identity
def _user() -> dict:
    return st.session_state.get("user") or {}


def _actor() -> str:
    return _user().get("username", "system")


def current_firm_id() -> str:
    """The signed-in user's firm id. Raises if there is none (e.g. super admin, signed out)."""
    u = _user()
    fid = u.get("firm_id")
    if not fid or u.get("role") == SUPER_ADMIN or not FIRM_ID_RE.fullmatch(str(fid)):
        raise PermissionError("No firm in the current session.")
    return fid


_firm = current_firm_id


def _require_super():
    if _user().get("role") != SUPER_ADMIN:
        raise PermissionError("Super admin only.")


def _check_col(col: str):
    if not _COL_RE.fullmatch(col or "") or col in PLATFORM_COLS:
        raise ValueError(f"Invalid firm collection name: {col!r}")


def _fcol(fid: str, col: str):
    _check_col(col)
    return client().collection("firms").document(fid).collection(col)


# ----------------------------------------------------------------- values
def _clean(v):
    """Make a value Firestore-safe (numpy → python, NaN → None)."""
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items() if k != "id"}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            v = v.item()
        except Exception:
            pass
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return v


def _stamp(data: dict, new: bool) -> dict:
    out = _clean(data)
    if new:
        out["created_at"] = util.now_utc_iso()
        out["created_by"] = _actor()
    else:
        out["updated_at"] = util.now_utc_iso()
        out["updated_by"] = _actor()
    return out


def _snap_dict(snap) -> dict:
    d = snap.to_dict() or {}
    d["id"] = snap.id
    return d


# ------------------------------------------------------ firm-scoped reads
@st.cache_data(ttl=45, show_spinner=False)
def _list(fid: str, col: str, date_from, date_to, date_field):
    q = _fcol(fid, col)
    if date_from:
        q = q.where(filter=FieldFilter(date_field, ">=", date_from))
    if date_to:
        q = q.where(filter=FieldFilter(date_field, "<=", date_to))
    return [_snap_dict(s) for s in q.stream()]


@st.cache_data(ttl=45, show_spinner=False)
def _cfg(fid: str, name: str):
    snap = _fcol(fid, "app_config").document(name).get()
    return (snap.to_dict() or {}) if snap.exists else None


def list_docs(col: str, date_from: str = None, date_to: str = None, date_field: str = "date"):
    return [dict(r) for r in _list(_firm(), col, date_from, date_to, date_field)]


def get_config(name: str, default=None):
    d = _cfg(_firm(), name)
    if d is None:
        return default if default is not None else {}
    return dict(d)


def get_doc(col: str, doc_id: str):
    if not doc_id:
        return None
    snap = _fcol(_firm(), col).document(str(doc_id)).get()
    return _snap_dict(snap) if snap.exists else None


def query_eq(col: str, field: str, value):
    """Uncached equality query inside the current firm (used for linked records)."""
    q = _fcol(_firm(), col).where(filter=FieldFilter(field, "==", value))
    return [_snap_dict(s) for s in q.stream()]


def recent(col: str, order_field: str = "ts", limit: int = 25):
    q = _fcol(_firm(), col).order_by(order_field, direction="DESCENDING").limit(limit)
    return [_snap_dict(s) for s in q.stream()]


# ----------------------------------------------------- firm-scoped writes
def add_doc(col: str, data: dict) -> str:
    ref = _fcol(_firm(), col).document()
    ref.set(_stamp(data, new=True))
    clear_cache()
    return ref.id


def set_doc(col: str, doc_id: str, data: dict, merge: bool = True, new: bool = False):
    _fcol(_firm(), col).document(str(doc_id)).set(_stamp(data, new=new), merge=merge)
    clear_cache()


def update_doc(col: str, doc_id: str, data: dict):
    _fcol(_firm(), col).document(str(doc_id)).set(_stamp(data, new=False), merge=True)
    clear_cache()


def delete_doc(col: str, doc_id: str):
    _fcol(_firm(), col).document(str(doc_id)).delete()
    clear_cache()


def set_config(name: str, data: dict, merge: bool = True):
    _fcol(_firm(), "app_config").document(name).set(_stamp(data, new=False), merge=merge)
    clear_cache()


def batch(ops):
    """Atomic batch inside the current firm.

    ops: ("add", col, data) | ("set", col, doc_id, data) | ("update", col, doc_id, data)
         | ("delete", col, doc_id)
    Returns the ids of added docs, in order.
    """
    if len(ops) > 450:
        raise ValueError("Too many operations in one batch (max 450).")
    fid = _firm()
    b = client().batch()
    ids = []
    for op in ops:
        kind, col = op[0], op[1]
        c = _fcol(fid, col)
        if kind == "add":
            ref = c.document()
            b.set(ref, _stamp(op[2], new=True))
            ids.append(ref.id)
        elif kind == "set":
            b.set(c.document(str(op[2])), _stamp(op[3], new=True))
        elif kind == "update":
            b.set(c.document(str(op[2])), _stamp(op[3], new=False), merge=True)
        elif kind == "delete":
            b.delete(c.document(str(op[2])))
        else:
            raise ValueError(f"unknown batch op {kind}")
    b.commit()
    clear_cache()
    return ids


def add_many(ops):
    """Atomic batch of inserts.  ops = [(collection, doc_id_or_None, data), ...] (max 450)."""
    return batch([("add", c, d) if not i else ("set", c, i, d) for c, i, d in ops])


def audit(action: str, detail: str = "", actor: str = None):
    """Append-only audit trail. Never pass passwords or secrets in `detail`.
    Goes to the firm's own audit_log when a firm user is signed in, else to platform_audit."""
    rec = {
        "ts": util.now_utc_iso(),
        "actor": actor or _actor(),
        "action": str(action)[:60],
        "detail": str(detail).replace("\n", " ").replace("\r", " ")[:300],
    }
    try:
        try:
            _fcol(_firm(), "audit_log").add(rec)
        except PermissionError:
            platform_audit(action, detail, actor)
    except Exception:
        pass  # auditing must never break the app


# --------------------------------------------------------------- platform
def platform(col: str):
    """Top-level platform collections only (users, sessions, firms, platform_audit)."""
    if col not in PLATFORM_COLS:
        raise ValueError(f"{col!r} is not a platform collection")
    return client().collection(col)


def platform_audit(action: str, detail: str = "", actor: str = None, firm_id: str = None):
    try:
        platform("platform_audit").add({
            "ts": util.now_utc_iso(), "actor": actor or _actor(), "firm_id": firm_id,
            "action": str(action)[:60],
            "detail": str(detail).replace("\n", " ").replace("\r", " ")[:300]})
    except Exception:
        pass


def recent_platform_audit(limit: int = 40):
    _require_super()
    q = platform("platform_audit").order_by("ts", direction="DESCENDING").limit(limit)
    return [_snap_dict(s) for s in q.stream()]


@st.cache_data(ttl=30, show_spinner=False)
def _firm_doc(fid: str):
    snap = platform("firms").document(fid).get()
    return _snap_dict(snap) if snap.exists else None


@st.cache_data(ttl=30, show_spinner=False)
def _firms():
    return [_snap_dict(s) for s in platform("firms").stream()]


def get_firm(fid: str, fresh: bool = False):
    if not fid or not FIRM_ID_RE.fullmatch(str(fid)):
        return None
    if fresh:
        snap = platform("firms").document(fid).get()
        return _snap_dict(snap) if snap.exists else None
    d = _firm_doc(fid)
    return dict(d) if d else None


def current_firm() -> dict:
    return get_firm(_firm()) or {}


def list_firms():
    _require_super()
    return sorted((dict(f) for f in _firms()), key=lambda f: f.get("name", "").lower())


def create_firm_doc(fid: str, data: dict):
    _require_super()
    if not FIRM_ID_RE.fullmatch(fid or ""):
        raise ValueError("bad firm id")
    platform("firms").document(fid).set(_stamp(data, new=True))
    clear_cache()


def update_firm_doc(fid: str, data: dict):
    _require_super()
    platform("firms").document(fid).set(_stamp(data, new=False), merge=True)
    clear_cache()


def seed_firm(fid: str, ops, configs: dict):
    """Super admin only: load master data into a NEW firm (which has no session of its own yet)."""
    _require_super()
    if not get_firm(fid, fresh=True):
        raise ValueError("firm does not exist")
    db = client()
    for i in range(0, len(ops), 400):
        b = db.batch()
        for col, doc_id, data in ops[i:i + 400]:
            c = _fcol(fid, col)
            b.set(c.document(doc_id) if doc_id else c.document(), _stamp(data, new=True))
        b.commit()
    for name, data in configs.items():
        _fcol(fid, "app_config").document(name).set(_stamp(data, new=False))
    clear_cache()


def delete_firm_data(fid: str):
    """Super admin only: permanently delete a SUSPENDED firm and all its sub-collections."""
    _require_super()
    f = get_firm(fid, fresh=True)
    if not f:
        return
    if f.get("active", True):
        raise PermissionError("Suspend the firm before deleting it.")
    client().recursive_delete(platform("firms").document(fid))
    clear_cache()
