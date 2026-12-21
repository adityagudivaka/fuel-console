"""Settlement bookkeeping — keeps a pump-boy settlement and its linked records consistent.

A settlement (one pump boy, one shift) is stored as:
  * daily_sales  — one line per nozzle, all sharing `settlement_id`.  ONE line, the *carrier*,
                   also holds the settlement-level money: bpe, ppe, ptm, ong, exp, ocr (credit not
                   itemised), cr (= itemised credit + ocr) and oil (value of oils sold).
  * credit       — itemised credit rows (settlement_id) → Customer Credit ledger
  * oil_sales    — engine-oil rows sold during the shift (settlement_id) → Engine Oils stock

Every change made here (or to a linked row from the Credit / Engine Oils pages) recomputes
the carrier's `cr` / `oil` and is written in ONE atomic db.batch, so the cash-to-hand-over
figure never drifts from the ledgers.

The `plan_*` functions are pure (return batch ops) so they are unit-testable.
"""
from . import db
from .util import num, round2

COLLECTIONS = ("bpe", "ppe", "ptm", "ong", "exp")
CARRIER_FIELDS = COLLECTIONS + ("cr", "ocr", "oil")


# ------------------------------------------------------------------- pure
def carrier(lines):
    """The line that holds the settlement-level amounts."""
    if not lines:
        return None
    flagged = [l for l in lines if l.get("carrier")]
    if flagged:
        return flagged[0]
    with_money = [l for l in lines if any(num(l.get(k)) for k in CARRIER_FIELDS)]
    pool = with_money or lines
    return sorted(pool, key=lambda l: (str(l.get("created_at", "")), str(l.get("id", ""))))[0]


def credit_total(credit_rows):
    return round2(sum(num(c.get("given")) for c in credit_rows))


def oil_total(oil_rows, oils=None):
    tot = 0.0
    for o in oil_rows:
        v = num(o.get("value"))
        if v <= 0 and oils is not None:
            p = next((num(x.get("price")) for x in oils if x.get("name") == o.get("name")), 0.0)
            v = num(o.get("qty")) * p
        tot += v
    return round2(tot)


def other_credit(car, credit_rows):
    """Credit that was not itemised. Older records have no `ocr`, so derive it."""
    if car is None:
        return 0.0
    if car.get("ocr") not in (None, ""):
        return round2(num(car.get("ocr")))
    return round2(max(0.0, num(car.get("cr")) - credit_total(credit_rows)))


def _carrier_patch(car, credit_rows, oil_rows, ocr):
    return {"carrier": True, "ocr": round2(ocr), "cr": round2(credit_total(credit_rows) + ocr),
            "oil": oil_total(oil_rows)}


def plan_resync(lines, credit_rows, oil_rows):
    """Ops that rewrite the carrier's cr / oil after linked rows changed."""
    car = carrier(lines)
    if not car:
        return []
    return [("update", "daily_sales", car["id"],
             _carrier_patch(car, credit_rows, oil_rows, other_credit(car, credit_rows)))]


def plan_linked_change(lines, credit_rows, oil_rows, col, rec_id, new_doc=None):
    """A single credit / oil_sales row of a settlement is edited (new_doc) or deleted (None)."""
    rows = credit_rows if col == "credit" else oil_rows
    old_credit = credit_rows
    if new_doc is None:
        rows2 = [r for r in rows if r["id"] != rec_id]
        op = ("delete", col, rec_id)
    else:
        rows2 = [({**r, **new_doc} if r["id"] == rec_id else r) for r in rows]
        op = ("update", col, rec_id, new_doc)
    cr2, oil2 = (rows2, oil_rows) if col == "credit" else (credit_rows, rows2)
    car = carrier(lines)
    if not car:
        return [op]
    ocr = other_credit(car, old_credit)  # keep the un-itemised part unchanged
    return [op, ("update", "daily_sales", car["id"], _carrier_patch(car, cr2, oil2, ocr))]


def plan_delete_line(lines, credit_rows, oil_rows, rec_id):
    """Delete one nozzle line. If it carried the money, move it to a remaining line.
    If it was the last line, the linked credit / oil rows go too."""
    rest = [l for l in lines if l["id"] != rec_id]
    ops = [("delete", "daily_sales", rec_id)]
    if not rest:
        ops += [("delete", "credit", c["id"]) for c in credit_rows]
        ops += [("delete", "oil_sales", o["id"]) for o in oil_rows]
        return ops
    car = carrier(lines)
    if car and car["id"] == rec_id:
        new_car = sorted(rest, key=lambda l: (str(l.get("created_at", "")), str(l.get("id", ""))))[0]
        patch = {k: num(car.get(k)) for k in COLLECTIONS}
        patch.update(_carrier_patch(car, credit_rows, oil_rows, other_credit(car, credit_rows)))
        ops.append(("update", "daily_sales", new_car["id"], patch))
    return ops


def plan_delete_settlement(lines, credit_rows, oil_rows):
    return ([("delete", "daily_sales", l["id"]) for l in lines]
            + [("delete", "credit", c["id"]) for c in credit_rows]
            + [("delete", "oil_sales", o["id"]) for o in oil_rows])


def plan_edit(lines, credit_rows, oil_rows, *, date, boy, staff_id, money, credit_new, oil_new,
              oils, sid):
    """Full settlement edit.

    money: {bpe, ppe, ptm, ong, exp, ocr}
    credit_new: [{"id": existing-or-None, "customer", "given"}]
    oil_new:    [{"id": existing-or-None, "name", "qty"}]
    """
    ops = []
    car = carrier(lines)
    price = {o.get("name"): num(o.get("price")) for o in oils}
    # credit rows
    keep_c = {c["id"]: c for c in credit_rows}
    final_c = []
    for c in credit_new:
        doc = {"date": date, "customer": c["customer"], "given": round2(num(c["given"])),
               "particulars": f"Fuel sale — {boy}"}
        if c.get("id") and c["id"] in keep_c:
            ops.append(("update", "credit", c["id"], doc))
            keep_c.pop(c["id"])
        else:
            ops.append(("add", "credit", {**doc, "paid": 0.0, "mode": "", "settlement_id": sid}))
        final_c.append(doc)
    ops += [("delete", "credit", cid) for cid in keep_c]
    # oil rows
    keep_o = {o["id"]: o for o in oil_rows}
    final_o = []
    for o in oil_new:
        old = keep_o.get(o.get("id")) if o.get("id") else None
        qty = round2(num(o["qty"]))
        # keep the original unit price if the product and qty are unchanged
        if old and old.get("name") == o["name"] and num(old.get("qty")) == qty and num(old.get("value")) > 0:
            value = num(old.get("value"))
        else:
            value = round2(qty * price.get(o["name"], 0.0))
        doc = {"date": date, "name": o["name"], "qty": qty, "value": value, "boy": boy}
        if old:
            ops.append(("update", "oil_sales", o["id"], doc))
            keep_o.pop(o["id"])
        else:
            ops.append(("add", "oil_sales", {**doc, "settlement_id": sid}))
        final_o.append(doc)
    ops += [("delete", "oil_sales", oid) for oid in keep_o]
    # nozzle lines
    ocr = round2(num(money.get("ocr")))
    for l in lines:
        patch = {"date": date, "boy": boy, "staff_id": staff_id, "settlement_id": sid}
        if car and l["id"] == car["id"]:
            patch.update({k: round2(num(money.get(k))) for k in COLLECTIONS})
            patch.update(_carrier_patch(l, final_c, final_o, ocr))
        else:
            patch.update({k: 0.0 for k in CARRIER_FIELDS})
            patch["carrier"] = False
        ops.append(("update", "daily_sales", l["id"], patch))
    return ops


# ----------------------------------------------------------- DB (firm-scoped)
def load(sid):
    """All records of one settlement — always inside the signed-in user's firm."""
    return (db.query_eq("daily_sales", "settlement_id", sid),
            db.query_eq("credit", "settlement_id", sid),
            db.query_eq("oil_sales", "settlement_id", sid))


def commit(ops):
    if ops:
        db.batch(ops)


def update_linked(col, rec, new_doc):
    """Used by the Credit / Engine Oils pages for rows that came from a settlement."""
    sid = rec.get("settlement_id")
    if not sid:
        db.update_doc(col, rec["id"], new_doc)
        return None
    lines, cr, oil = load(sid)
    commit(plan_linked_change(lines, cr, oil, col, rec["id"], new_doc))
    return None


def delete_linked(col, rec):
    sid = rec.get("settlement_id")
    if not sid:
        db.delete_doc(col, rec["id"])
        return None
    lines, cr, oil = load(sid)
    commit(plan_linked_change(lines, cr, oil, col, rec["id"], None))
    return None


def delete_line(rec):
    sid = rec.get("settlement_id")
    if not sid:
        db.delete_doc("daily_sales", rec["id"])
        return None
    lines, cr, oil = load(sid)
    commit(plan_delete_line(lines, cr, oil, rec["id"]))
    return None


def delete_settlement(sid):
    lines, cr, oil = load(sid)
    commit(plan_delete_settlement(lines, cr, oil))
