"""First-run setup: creates the first admin login and loads master data."""
from . import auth, config, db, util
from .seed import SEED


def run_first_setup(station_name, username, name, password):
    err = auth.create_user(username, name, "admin", password)
    if err:
        return err
    ops = []
    for p in SEED["products"]:
        ops.append(("products", p["code"], p))
    for n in SEED["nozzles"]:
        ops.append(("nozzles", None, n))
    for s in SEED["staff"]:
        ops.append(("staff", None, {**s, "joinDate": ""}))
    for c in SEED["customers"]:
        ops.append(("customers", None, c))
    for o in SEED["oils"]:
        ops.append(("oils", None, o))
    for c in SEED["compliance"]:
        ops.append(("compliance", None, c))
    ops.append(("fuel_margins", None, {
        "date": util.today_iso(), "ms": SEED["initialMargin"]["ms"],
        "hsd": SEED["initialMargin"]["hsd"], "note": "Opening margin (initial setup)"}))
    db.add_many(ops)

    station = dict(SEED["station"])
    station["name"] = (station_name or station["name"]).strip()[:80]
    db.set_config("station", station)
    db.set_config("settings", {**SEED["settings"], "payroll": SEED["payroll"]})
    db.set_config("expense_categories", {"items": SEED["expenseCategories"]})
    db.set_config("permissions", {
        r: dict(v) for r, v in config.DEFAULT_PERMISSIONS.items()})
    db.audit("first_setup", f"admin '{username}' created", actor=username)
    return None
