"""Platform bootstrap: first super admin + creating new firms (super admin only)."""
import re

from . import auth, config, db, session, util
from .seed import SEED

SHORT_RE = re.compile(r"^[A-Za-z0-9 .&-]{1,12}$")


def setup_super_admin(username, name, password):
    return auth.create_first_super_admin(username, name, password)


def _master_ops(include_sample: bool):
    ops = [("products", p["code"], p) for p in SEED["products"]]
    ops += [("nozzles", None, n) for n in SEED["nozzles"]]
    ops += [("compliance", None, c) for c in SEED["compliance"]]
    ops.append(("fuel_margins", None, {
        "date": util.today_iso(), "ms": SEED["initialMargin"]["ms"],
        "hsd": SEED["initialMargin"]["hsd"], "note": "Opening margin (initial setup)"}))
    if include_sample:
        ops += [("staff", None, {**s, "joinDate": ""}) for s in SEED["staff"]]
        ops += [("customers", None, c) for c in SEED["customers"]]
        ops += [("oils", None, o) for o in SEED["oils"]]
    return ops


def create_firm(fid, name, short, omc, admin_username, admin_name, admin_pw, include_sample=False):
    """Create firms/{fid}, load its master data and its first admin login.
    Returns an error string, or None on success."""
    if auth.current_user().get("role") != config.SUPER_ADMIN:
        return "Super admin only."
    fid = (fid or "").strip().lower()
    name = (name or "").strip()[:80]
    short = (short or "").strip()[:12]
    admin_username = (admin_username or "").strip().lower()
    if not db.FIRM_ID_RE.fullmatch(fid):
        return "Firm id: 3–30 characters, lowercase letters, digits and dashes (e.g. 'aditya-fs')."
    if not name:
        return "Enter the firm name."
    if short and not SHORT_RE.fullmatch(short):
        return "Short name: up to 12 letters/digits."
    if db.get_firm(fid, fresh=True):
        return "A firm with that id already exists."
    err = auth.check_username_rules(admin_username) or auth.check_password_rules(admin_pw)
    if err:
        return err
    if auth.get_user(admin_username):
        return "That admin username already exists."

    db.create_firm_doc(fid, {"name": name, "short": short or name[:12], "omc": (omc or "IOCL")[:20],
                             "active": True})
    station = dict(SEED["station"])
    station.update({"name": name, "omc": (omc or station.get("omc", "IOCL"))})
    configs = {
        "station": station,
        "settings": {**SEED["settings"], "payroll": SEED["payroll"]},
        "expense_categories": {"items": SEED["expenseCategories"]},
        "permissions": {r: dict(v) for r, v in config.DEFAULT_PERMISSIONS.items()},
    }
    db.seed_firm(fid, _master_ops(include_sample), configs)
    err = auth.create_user(admin_username, admin_name, "admin", admin_pw, firm_id=fid)
    if err:  # should not happen (validated above) — leave the firm suspended for review
        db.update_firm_doc(fid, {"active": False})
        return f"Firm created but the admin login failed: {err}"
    db.platform_audit("firm_created", f"{fid} '{name}' admin={admin_username}", firm_id=fid)
    return None


def set_firm_active(fid, active: bool):
    if auth.current_user().get("role") != config.SUPER_ADMIN:
        return "Super admin only."
    if not db.get_firm(fid, fresh=True):
        return "Unknown firm."
    db.update_firm_doc(fid, {"active": bool(active)})
    if not active:
        session.revoke_where("firm_id", fid)
    db.platform_audit("firm_activated" if active else "firm_suspended", fid, firm_id=fid)
    return None


def delete_firm(fid, confirm_text):
    """Irreversible: deletes all firm data, its logins and sessions. Firm must be suspended."""
    if auth.current_user().get("role") != config.SUPER_ADMIN:
        return "Super admin only."
    f = db.get_firm(fid, fresh=True)
    if not f:
        return "Unknown firm."
    if f.get("active", True):
        return "Suspend the firm first."
    if (confirm_text or "").strip() != fid:
        return "Type the firm id exactly to confirm."
    session.revoke_where("firm_id", fid)
    from google.cloud.firestore_v1.base_query import FieldFilter
    for s in db.platform("users").where(filter=FieldFilter("firm_id", "==", fid)).stream():
        s.reference.delete()
    db.delete_firm_data(fid)
    db.platform_audit("firm_deleted", f"{fid} '{f.get('name', '')}'", firm_id=fid)
    return None
