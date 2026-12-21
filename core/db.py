"""Firestore access layer (server-side only, via the Firebase Admin SDK).

* Reads are cached for a short time and the cache is cleared after every write.
* Every write is stamped with created_at/by or updated_at/by.
* Browsers never talk to Firestore directly (see firestore.rules).
"""
import math

import firebase_admin
import streamlit as st
from firebase_admin import credentials, firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from . import util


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
    st.cache_data.clear()


def _actor() -> str:
    u = st.session_state.get("user") or {}
    return u.get("username", "system")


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


# ------------------------------------------------------------------ reads
@st.cache_data(ttl=45, show_spinner=False)
def list_docs(col: str, date_from: str = None, date_to: str = None,
              date_field: str = "date"):
    q = client().collection(col)
    if date_from:
        q = q.where(filter=FieldFilter(date_field, ">=", date_from))
    if date_to:
        q = q.where(filter=FieldFilter(date_field, "<=", date_to))
    out = []
    for snap in q.stream():
        d = snap.to_dict() or {}
        d["id"] = snap.id
        out.append(d)
    return out


@st.cache_data(ttl=45, show_spinner=False)
def get_config(name: str, default=None):
    snap = client().collection("app_config").document(name).get()
    if snap.exists:
        return snap.to_dict() or {}
    return default if default is not None else {}


def get_doc(col: str, doc_id: str):
    snap = client().collection(col).document(doc_id).get()
    if not snap.exists:
        return None
    d = snap.to_dict() or {}
    d["id"] = snap.id
    return d


# ----------------------------------------------------------------- writes
def add_doc(col: str, data: dict) -> str:
    ref = client().collection(col).document()
    ref.set(_stamp(data, new=True))
    clear_cache()
    return ref.id


def set_doc(col: str, doc_id: str, data: dict, merge: bool = True, new: bool = False):
    client().collection(col).document(doc_id).set(_stamp(data, new=new), merge=merge)
    clear_cache()


def update_doc(col: str, doc_id: str, data: dict):
    client().collection(col).document(doc_id).set(_stamp(data, new=False), merge=True)
    clear_cache()


def delete_doc(col: str, doc_id: str):
    client().collection(col).document(doc_id).delete()
    clear_cache()


def set_config(name: str, data: dict, merge: bool = True):
    client().collection("app_config").document(name).set(_stamp(data, new=False), merge=merge)
    clear_cache()


def add_many(ops):
    """Atomic batch.  ops = [(collection, doc_id_or_None, data), ...] (max 450)."""
    db = client()
    batch = db.batch()
    ids = []
    for col, doc_id, data in ops:
        ref = db.collection(col).document(doc_id) if doc_id else db.collection(col).document()
        batch.set(ref, _stamp(data, new=True))
        ids.append(ref.id)
    batch.commit()
    clear_cache()
    return ids


def audit(action: str, detail: str = "", actor: str = None):
    """Append-only security/audit trail. Never pass passwords or secrets in `detail`."""
    try:
        client().collection("audit_log").add({
            "ts": util.now_utc_iso(),
            "actor": actor or _actor(),
            "action": str(action)[:60],
            "detail": str(detail).replace("\n", " ").replace("\r", " ")[:300],
        })
    except Exception:
        pass  # auditing must never break the app
