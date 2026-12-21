"""Compliance register — licences and expiry alerts."""
from core import calc, data, db, ui, util


def render():
    m = data.master()
    ui.header("Compliance", "Licences, W&M stamping, expiry alerts", m["station"].get("name", ""))
    rows = calc.compliance_rows(db.list_docs("compliance"), util.today())
    rows = sorted(rows, key=lambda r: r["daysLeft"] if r["daysLeft"] is not None else 10 ** 9)
    bad = sum(1 for r in rows if r["status"] == "EXPIRED")
    soon = sum(1 for r in rows if r["status"] == "DUE SOON")
    ui.kpis([("Expired", str(bad), "", "bad" if bad else ""), ("Due within 30 days", str(soon), "", "warn" if soon else ""),
             ("Items tracked", str(len(rows)), "")])
    ui.crud(
        key="comp", label="licence", add_label="➕ Add licence", collection="compliance", rows=rows,
        fields=[dict(key="item", label="Licence / item", type="text", wide=True),
                dict(key="authority", label="Authority", type="text"), dict(key="number", label="Number", type="text"),
                dict(key="issue", label="Issue date (optional)", type="text", help="YYYY-MM-DD"),
                dict(key="expiry", label="Expiry date", type="text", help="YYYY-MM-DD")],
        validate=lambda v, ex: "Item name is required." if not v["item"].strip() else (
            "Dates must be YYYY-MM-DD." if any(v[k].strip() and not util.parse_date(v[k]) for k in ("issue", "expiry")) else None),
        columns=[("Licence / item", lambda r: r.get("item")), ("Authority", lambda r: r.get("authority")),
                 ("Number", lambda r: r.get("number")), ("Issue", lambda r: r.get("issue") or "—"),
                 ("Expiry", lambda r: r.get("expiry") or "—"),
                 ("Days left", lambda r: r["daysLeft"], "int"), ("Status", lambda r: ui.status_text(r["status"]))])
