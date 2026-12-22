"""Settlement bookkeeping — keeps a pump-boy settlement and its linked records consistent.

A settlement (one pump boy, one shift) is stored as:
  * daily_sales  — one line per nozzle, all sharing `settlement_id`.  ONE line, the *carrier*,
                   also holds the settlement-level money:
                     bpe, ppe, ptm, ong   digital collections (entered)
                     ocr                  credit not itemised;   cr  = Σ credit given + ocr
                     oexp                 expenses not itemised; exp = Σ expense rows + oexp
                     oil                  value of engine oils sold
                     rcv                  customer repayments received in CASH
  * credit       — itemised credit given AND customer repayments (kind="repayment", paid, mode)
                   (settlement_id) → Customer Credit ledger
  * oil_sales    — engine-oil rows sold during the shift (settlement_id) → Engine Oils stock
  * expenses     — itemised expenses paid from the shift cash (mode "Pump cash", settlement_id)
                   → Expenses page.  “Advance salary” rows are mirrored into `advances`.

Every change made here (or to a linked row from the Credit / Engine Oils / Expenses pages)
recomputes the carrier and is written in ONE atomic db.batch, so the cash-to-hand-over figure
never drifts from the ledgers.

The `plan_*` functions are pure (take a bundle, return batch ops) so they are unit-testable.
A bundle is {"lines": [...], "credit": [...], "oil": [...], "exp": [...]}.
"""
import uuid

from . import advances, config, db
from .util import num, round2

COLLECTIONS = ("bpe", "ppe", "ptm", "ong")
CARRIER_FIELDS = COLLECTIONS + ("cr", "ocr", "oil", "exp", "oexp", "rcv")
LINKED = {"credit": "credit", "oil_sales": "oil", "expenses": "exp"}


def bundle(lines=(), credit=(), oil=(), exp=()):
    return {"lines": list(lines), "credit": list(credit), "oil": list(oil), "exp": list(exp)}


def new_id() -> str:
    return uuid.uuid4().hex


def is_repayment(c: dict) -> bool:
    return c.get("kind") == "repayment"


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


def repay_cash(credit_rows):
    """Repayments the pump boy collected in cash (adds to cash to hand over)."""
    return round2(sum(num(c.get("paid")) for c in credit_rows if c.get("mode") == "Cash"))


def exp_total(exp_rows):
    return round2(sum(num(e.get("amount")) for e in exp_rows))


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


def other_exp(car, exp_rows):
    """Expenses that were not itemised (older settlements had a single figure)."""
    if car is None:
        return 0.0
    if car.get("oexp") not in (None, ""):
        return round2(num(car.get("oexp")))
    return round2(max(0.0, num(car.get("exp")) - exp_total(exp_rows)))


def _carrier_patch(credit_rows, oil_rows, exp_rows, ocr, oexp):
    return {"carrier": True, "ocr": round2(ocr), "cr": round2(credit_total(credit_rows) + ocr),
            "oil": oil_total(oil_rows), "oexp": round2(oexp), "exp": round2(exp_total(exp_rows) + oexp),
            "rcv": repay_cash(credit_rows)}


def plan_resync(b):
    """Ops that rewrite the carrier after linked rows changed."""
    car = carrier(b["lines"])
    if not car:
        return []
    return [("update", "daily_sales", car["id"],
             _carrier_patch(b["credit"], b["oil"], b["exp"],
                            other_credit(car, b["credit"]), other_exp(car, b["exp"])))]


def plan_linked_change(b, col, rec_id, new_doc=None):
    """A single credit / oil_sales / expenses row of a settlement is edited (new_doc) or deleted (None)."""
    key = LINKED[col]
    rows = b[key]
    old = next((r for r in rows if r["id"] == rec_id), None)
    if new_doc is None:
        rows2 = [r for r in rows if r["id"] != rec_id]
        if col == "expenses" and old is not None:
            ops = advances.plan_expense_delete(old)
        else:
            ops = [("delete", col, rec_id)]
    else:
        rows2 = [({**r, **new_doc} if r["id"] == rec_id else r) for r in rows]
        if col == "expenses" and old is not None:
            ops = advances.plan_expense(rec_id, new_doc, old=old)
        else:
            ops = [("update", col, rec_id, new_doc)]
    car = carrier(b["lines"])
    if not car:
        return ops
    # keep the un-itemised parts unchanged
    ocr, oexp = other_credit(car, b["credit"]), other_exp(car, b["exp"])
    nb = {**b, key: rows2}
    return ops + [("update", "daily_sales", car["id"],
                   _carrier_patch(nb["credit"], nb["oil"], nb["exp"], ocr, oexp))]


def _linked_deletes(b):
    ops = [("delete", "credit", c["id"]) for c in b["credit"]]
    ops += [("delete", "oil_sales", o["id"]) for o in b["oil"]]
    for e in b["exp"]:
        ops += advances.plan_expense_delete(e)
    return ops


def plan_delete_line(b, rec_id):
    """Delete one nozzle line. If it carried the money, move it to a remaining line.
    If it was the last line, the linked credit / oil / expense rows go too."""
    lines = b["lines"]
    rest = [l for l in lines if l["id"] != rec_id]
    ops = [("delete", "daily_sales", rec_id)]
    if not rest:
        return ops + _linked_deletes(b)
    car = carrier(lines)
    if car and car["id"] == rec_id:
        new_car = sorted(rest, key=lambda l: (str(l.get("created_at", "")), str(l.get("id", ""))))[0]
        patch = {k: num(car.get(k)) for k in COLLECTIONS}
        patch.update(_carrier_patch(b["credit"], b["oil"], b["exp"],
                                    other_credit(car, b["credit"]), other_exp(car, b["exp"])))
        ops.append(("update", "daily_sales", new_car["id"], patch))
    return ops


def plan_delete_settlement(b):
    return [("delete", "daily_sales", l["id"]) for l in b["lines"]] + _linked_deletes(b)


def expense_doc(e, *, date, boy, sid):
    cat = e.get("category") or config.OTHER_CATEGORY
    doc = {"date": date, "category": cat, "description": str(e.get("description") or "").strip(),
           "amount": round2(num(e.get("amount"))), "mode": config.PUMP_CASH,
           "paidTo": e.get("paidTo") or "", "settlement_id": sid, "boy": boy,
           "staff_id": e.get("staff_id") if cat == config.ADVANCE_CATEGORY else None}
    return doc


def repayment_doc(r, *, date, boy, sid):
    return {"date": date, "customer": r["customer"], "given": 0.0, "paid": round2(num(r["paid"])),
            "mode": r.get("mode") or "Cash", "kind": "repayment", "particulars": f"Repayment — {boy}",
            "settlement_id": sid}


def plan_new_rows(*, date, boy, sid, credit_new=(), repay_new=(), exp_new=()):
    """Ops + docs for a brand-new settlement's credit, repayment and expense rows."""
    ops, credit_docs, exp_docs = [], [], []
    for c in credit_new:
        doc = {"date": date, "customer": c["customer"], "particulars": f"Fuel sale — {boy}",
               "given": round2(num(c["given"])), "paid": 0.0, "mode": "", "settlement_id": sid}
        ops.append(("add", "credit", doc)); credit_docs.append(doc)
    for r in repay_new:
        doc = repayment_doc(r, date=date, boy=boy, sid=sid)
        ops.append(("add", "credit", doc)); credit_docs.append(doc)
    for e in exp_new:
        doc = expense_doc(e, date=date, boy=boy, sid=sid)
        ops += advances.plan_expense(new_id(), doc); exp_docs.append(doc)
    return ops, credit_docs, exp_docs


def plan_edit(b, *, date, boy, staff_id, money, credit_new, oil_new, oils, sid,
              exp_new=None, repay_new=None):
    """Full settlement edit.

    money:     {bpe, ppe, ptm, ong, ocr, oexp}
    credit_new: [{"id": existing-or-None, "customer", "given"}]
    repay_new:  [{"id": existing-or-None, "customer", "paid", "mode"}]   (None → unchanged)
    oil_new:    [{"id": existing-or-None, "name", "qty"}]
    exp_new:    [{"id": existing-or-None, "category", "description", "amount", "staff_id"}] (None → unchanged)
    """
    lines = b["lines"]
    ops = []
    car = carrier(lines)
    price = {o.get("name"): num(o.get("price")) for o in oils}
    given_rows = [c for c in b["credit"] if not is_repayment(c)]
    repay_rows = [c for c in b["credit"] if is_repayment(c)]
    # credit given
    keep_c = {c["id"]: c for c in given_rows}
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
    # repayments
    if repay_new is None:
        final_c += [{**r, "date": date} for r in repay_rows]
        ops += [("update", "credit", r["id"], {"date": date}) for r in repay_rows]
    else:
        keep_r = {r["id"]: r for r in repay_rows}
        for r in repay_new:
            doc = repayment_doc(r, date=date, boy=boy, sid=sid)
            if r.get("id") and r["id"] in keep_r:
                ops.append(("update", "credit", r["id"], doc))
                keep_r.pop(r["id"])
            else:
                ops.append(("add", "credit", doc))
            final_c.append(doc)
        ops += [("delete", "credit", rid) for rid in keep_r]
    # oil rows
    keep_o = {o["id"]: o for o in b["oil"]}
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
    # expenses (+ advance mirrors)
    keep_e = {e["id"]: e for e in b["exp"]}
    final_e = []
    if exp_new is None:
        for e in b["exp"]:
            ops += advances.plan_expense(e["id"], {"date": date, "boy": boy}, old=e)
            final_e.append(e)
        keep_e = {}
    else:
        for e in exp_new:
            doc = expense_doc(e, date=date, boy=boy, sid=sid)
            old = keep_e.pop(e["id"], None) if e.get("id") else None
            ops += advances.plan_expense(e["id"] if old else new_id(), doc, old=old)
            final_e.append(doc)
    for e in keep_e.values():
        ops += advances.plan_expense_delete(e)
    # nozzle lines
    ocr = round2(num(money.get("ocr")))
    oexp = round2(num(money.get("oexp")))
    for l in lines:
        patch = {"date": date, "boy": boy, "staff_id": staff_id, "settlement_id": sid}
        if car and l["id"] == car["id"]:
            patch.update({k: round2(num(money.get(k))) for k in COLLECTIONS})
            patch.update(_carrier_patch(final_c, final_o, final_e, ocr, oexp))
        else:
            patch.update({k: 0.0 for k in CARRIER_FIELDS})
            patch["carrier"] = False
        ops.append(("update", "daily_sales", l["id"], patch))
    return ops


# ------------------------------------------------------------ attendance
def attendance_doc_id(mk: str, staff_id: str) -> str:
    return f"{mk}_{staff_id}"


def plan_mark_present(att_doc, *, date, staff_id):
    """Mark the pump boy present on the settlement day — never overrides an existing H / L / P."""
    if not staff_id or not date:
        return []
    mk, day = date[:7], str(int(date[8:10]))
    marks = dict((att_doc or {}).get("marks") or {})
    if marks.get(day):
        return []
    marks[day] = "P"
    doc = {"month": mk, "staff_id": staff_id, "marks": marks}
    if att_doc is None:
        doc.update({"ot": 0.0, "recovery": 0.0})
    return [("update", "attendance", attendance_doc_id(mk, staff_id), doc)]


# ----------------------------------------------------------- DB (firm-scoped)
def load(sid):
    """All records of one settlement — always inside the signed-in user's firm."""
    return bundle(db.query_eq("daily_sales", "settlement_id", sid),
                  db.query_eq("credit", "settlement_id", sid),
                  db.query_eq("oil_sales", "settlement_id", sid),
                  db.query_eq("expenses", "settlement_id", sid))


def commit(ops):
    if ops:
        db.batch(ops)


def mark_present_ops(date, staff_id):
    if not staff_id or not date:
        return []
    return plan_mark_present(db.get_doc("attendance", attendance_doc_id(date[:7], staff_id)),
                             date=date, staff_id=staff_id)


def update_linked(col, rec, new_doc):
    """Used by the Credit / Engine Oils / Expenses pages for rows that came from a settlement."""
    sid = rec.get("settlement_id")
    if not sid:
        if col == "expenses":
            commit(advances.plan_expense(rec["id"], new_doc, old=rec))
        else:
            db.update_doc(col, rec["id"], new_doc)
        return None
    commit(plan_linked_change(load(sid), col, rec["id"], new_doc))
    return None


def delete_linked(col, rec):
    sid = rec.get("settlement_id")
    if not sid:
        if col == "expenses":
            commit(advances.plan_expense_delete(rec))
        else:
            db.delete_doc(col, rec["id"])
        return None
    commit(plan_linked_change(load(sid), col, rec["id"], None))
    return None


def delete_line(rec):
    sid = rec.get("settlement_id")
    if not sid:
        db.delete_doc("daily_sales", rec["id"])
        return None
    commit(plan_delete_line(load(sid), rec["id"]))
    return None


def delete_settlement(sid):
    commit(plan_delete_settlement(load(sid)))
