"""Staff salary advances — one running ledger per staff member, carried across months.

`advances` rows: {date, staff_id, amount, kind: "advance" | "repayment", mode, note,
                  expense_id?, settlement_id?}   (older rows have no `kind` → advance)

An expense booked under the “Advance salary” category (from the Expenses page or inside a
Daily Sales settlement) is mirrored as an advance with the deterministic id
`adv-{expense_id}`, so editing / deleting the expense keeps the advance in step (one batch).

The monthly deduction from salary and any manual net-payable override live on the month's
attendance doc (`adv_deduct`, `net_override`) — see calc.payroll.
"""
from . import config
from .util import num, round2

KINDS = ["advance", "repayment"]
KIND_LABELS = {"advance": "Advance given", "repayment": "Repaid by staff"}


def kind(a: dict) -> str:
    return "repayment" if a.get("kind") == "repayment" else "advance"


def mirror_id(exp_id: str) -> str:
    return f"adv-{exp_id}"


def is_advance_expense(doc: dict) -> bool:
    return doc.get("category") == config.ADVANCE_CATEGORY and bool(doc.get("staff_id"))


def mirror_doc(exp_id: str, doc: dict) -> dict:
    return {"date": doc.get("date"), "staff_id": doc.get("staff_id"),
            "amount": round2(num(doc.get("amount"))), "kind": "advance", "mode": doc.get("mode", ""),
            "note": doc.get("description") or "Advance salary (from expenses)",
            "expense_id": exp_id, "settlement_id": doc.get("settlement_id")}


def plan_expense(exp_id: str, doc: dict, old: dict = None):
    """Ops to create (old=None) or update an expense and keep its advance mirror in step."""
    ops = [("set", "expenses", exp_id, doc)] if old is None else [("update", "expenses", exp_id, doc)]
    merged = doc if old is None else {**old, **doc}
    if is_advance_expense(merged):
        ops.append(("set", "advances", mirror_id(exp_id), mirror_doc(exp_id, merged)))
    elif old is not None and is_advance_expense(old):
        ops.append(("delete", "advances", mirror_id(exp_id)))
    return ops


def plan_expense_delete(old: dict):
    ops = [("delete", "expenses", old["id"])]
    if is_advance_expense(old):
        ops.append(("delete", "advances", mirror_id(old["id"])))
    return ops


def expense_from_advance(exp: dict, adv_doc: dict) -> dict:
    """An advance that mirrors an expense was edited in the Advances tab → the new expense doc."""
    return {**{k: v for k, v in exp.items() if k not in ("id", "created_at", "updated_at")},
            "date": adv_doc.get("date", exp.get("date")), "staff_id": adv_doc.get("staff_id", exp.get("staff_id")),
            "amount": round2(num(adv_doc.get("amount", exp.get("amount")))),
            "description": adv_doc.get("note") or exp.get("description", "")}
