"""Convenience loaders for master data (all cached via core.db)."""
from . import config, db


def master() -> dict:
    nozzles = sorted(db.list_docs("nozzles"),
                     key=lambda n: (str(n.get("dispenser", "")), str(n.get("nozzle", ""))))
    staff = sorted(db.list_docs("staff"), key=lambda s: str(s.get("name", "")).lower())
    customers = sorted(db.list_docs("customers"), key=lambda c: str(c.get("name", "")).lower())
    oils = sorted(db.list_docs("oils"), key=lambda o: str(o.get("name", "")).lower())
    settings = db.get_config("settings", {})
    payroll = {"standardDays": 30, "otRate": 50.0, "hoursPerDay": 8}
    payroll.update(settings.get("payroll", {}) or {})
    return dict(
        station=db.get_config("station", {}),
        settings=settings,
        payroll=payroll,
        products=sorted(db.list_docs("products"), key=lambda p: p.get("code", "")),
        nozzles=nozzles, staff=staff, customers=customers, oils=oils,
        compliance=db.list_docs("compliance"),
        categories=expense_categories(db.get_config("expense_categories", {}).get("items", [])),
        price_log=db.list_docs("price_log"),
        margin_log=db.list_docs("fuel_margins"),
    )


def pump_label(n: dict) -> str:
    return f"{n.get('dispenser', '')} {n.get('nozzle', '')}".strip()


def expense_categories(items) -> list:
    """Firm categories + the built-in “Advance salary” and “Others” (always available)."""
    out = [str(i) for i in (items or []) if str(i).strip()]
    for c in (config.ADVANCE_CATEGORY, config.OTHER_CATEGORY):
        if c not in out:
            out.append(c)
    return out
