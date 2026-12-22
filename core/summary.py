"""Daily summary — one firm, one day, as plain text for WhatsApp / e-mail.

The builder is pure: it receives a `reader` that returns the firm's records, so the same code runs
  * in the app   → `session_reader()`  (firm id from the signed-in session, via core.db), and
  * in the cron  → `scripts/daily_summary.py`, a trusted server job that iterates firms explicitly.
"""
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from urllib.parse import quote

from . import calc
from .util import fmt, num, round2, rupee

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")
PHONE_RE = re.compile(r"^\+?[0-9]{10,15}$")


# ----------------------------------------------------------------- readers
class SessionReader:
    """Reads the signed-in user's firm (core.db always applies the session firm id)."""

    def list(self, col, date_from=None, date_to=None):
        from . import db
        return db.list_docs(col, date_from, date_to)

    def config(self, name):
        from . import db
        return db.get_config(name, {})


class FirmReader:
    """Explicit-firm reader for the trusted scheduled job ONLY (never used by the web app)."""

    def __init__(self, fs_client, firm_id):
        self.c, self.fid = fs_client, firm_id

    def _col(self, col):
        return self.c.collection("firms").document(self.fid).collection(col)

    def list(self, col, date_from=None, date_to=None):
        from google.cloud.firestore_v1.base_query import FieldFilter
        q = self._col(col)
        if date_from:
            q = q.where(filter=FieldFilter("date", ">=", date_from))
        if date_to:
            q = q.where(filter=FieldFilter("date", "<=", date_to))
        return [{**(s.to_dict() or {}), "id": s.id} for s in q.stream()]

    def config(self, name):
        snap = self._col("app_config").document(name).get()
        return (snap.to_dict() or {}) if snap.exists else {}


# ------------------------------------------------------------------ build
def collect(reader, day: str) -> dict:
    """All figures for one day (ISO date)."""
    products = reader.list("products")
    pb = calc.PriceBook(reader.list("price_log"), products)
    oils = reader.list("oils")
    sales = reader.list("daily_sales", day, day)
    agg = calc.agg_sales(sales, pb)
    sett = calc.by_settlement(sales, pb)
    oil_sales = reader.list("oil_sales", day, day)
    expenses = reader.list("expenses", day, day)
    credit = reader.list("credit", day, day)
    station = reader.config("station")
    return dict(
        day=day, station=station.get("name", ""), agg=agg,
        rate_ms=pb.rate(day, "MS"), rate_hsd=pb.rate(day, "HSD"),
        settlements=[dict(boy=s["boy"], net=s["net"], cash=s["cash"]) for s in sett],
        oil_value=round2(sum(calc.oil_value(o, oils) for o in oil_sales)),
        oil_qty=round2(sum(num(o.get("qty")) for o in oil_sales)),
        expenses=round2(sum(num(e.get("amount")) for e in expenses)),
        credit_given=round2(sum(num(c.get("given")) for c in credit)),
        credit_paid=round2(sum(num(c.get("paid")) for c in credit)),
    )


def text(firm_name: str, f: dict) -> str:
    a = f["agg"]
    lines = [
        f"*{firm_name}* — Daily summary {f['day']}",
        "",
        f"Petrol (MS): {fmt(a['ms'], 2)} L · {rupee(a['msRs'])}  @ ₹{f['rate_ms']:.2f}",
        f"Diesel (HSD): {fmt(a['hsd'], 2)} L · {rupee(a['hsdRs'])}  @ ₹{f['rate_hsd']:.2f}",
        f"Net fuel sale: {rupee(a['net'])}",
        f"Testing: {rupee(a['testRs'])}",
        f"Engine oils: {fmt(f['oil_qty'])} units · {rupee(f['oil_value'])}",
    ]
    if a.get("t2"):
        lines.append(f"2T oil: {fmt(a['t2'], 2)} L · {rupee(a['t2Rs'])}")
    lines += [        "",
        f"Digital: {rupee(a['digital'])}",
        f"Credit given: {rupee(f['credit_given'])} · received: {rupee(f['credit_paid'])}",
        f"Expenses (settlements): {rupee(a['exp'])} · other: {rupee(f['expenses'])}",
        f"*Cash handed over: {rupee(a['cash'])}*",
    ]
    if f["settlements"]:
        lines += ["", "By pump boy:"]
        lines += [f"• {s['boy']}: sale {rupee(s['net'])}, cash {rupee(s['cash'])}" for s in f["settlements"]]
    else:
        lines += ["", "No sales settlements entered for this day."]
    if f["station"] and f["station"] != firm_name:
        lines.insert(1, f["station"])
    return "\n".join(lines).strip() + "\n"


# --------------------------------------------------------------- delivery
def parse_list(raw: str, kind: str):
    """Split comma / newline separated recipients; returns (valid, invalid)."""
    items = [x.strip() for x in re.split(r"[,\n;]", raw or "") if x.strip()]
    rx = EMAIL_RE if kind == "email" else PHONE_RE
    clean = [re.sub(r"[\s-]", "", x) if kind == "phone" else x for x in items]
    return [x for x in clean if rx.fullmatch(x)], [x for x in clean if not rx.fullmatch(x)]


def wa_link(msg: str, phone: str = "") -> str:
    """Click-to-chat link (opens WhatsApp with the text pre-filled; the user presses Send)."""
    digits = re.sub(r"\D", "", phone or "")
    if digits and len(digits) == 10:
        digits = "91" + digits
    base = f"https://wa.me/{digits}" if digits else "https://wa.me/"
    return f"{base}?text={quote(msg)}"


def send_email(smtp: dict, to: list, subject: str, body: str):
    """smtp: {host, port, username, password, from_email, from_name?, starttls?}. Raises on failure."""
    if not to:
        raise ValueError("No valid recipients.")
    msg = EmailMessage()
    msg["Subject"] = re.sub(r"[\r\n]+", " ", subject)[:200]
    msg["From"] = formataddr((smtp.get("from_name", "Fuel Station Console"), smtp["from_email"]))
    msg["To"] = ", ".join(to)
    msg.set_content(body.replace("*", ""))
    port = int(smtp.get("port", 465))
    ctx = ssl.create_default_context()
    if port == 465 and not smtp.get("starttls"):
        with smtplib.SMTP_SSL(smtp["host"], port, context=ctx, timeout=20) as s:
            s.login(smtp["username"], smtp["password"])
            s.send_message(msg)
    else:
        with smtplib.SMTP(smtp["host"], port, timeout=20) as s:
            s.starttls(context=ctx)
            s.login(smtp["username"], smtp["password"])
            s.send_message(msg)


def send_whatsapp_cloud(wa: dict, to: list, body: str):
    """WhatsApp Business Cloud API (Meta). wa: {token, phone_number_id, template?}.
    Note: business-initiated messages outside a 24 h customer window need an approved template;
    with `template` set, the summary is sent as the template's single body parameter."""
    import json
    import urllib.request
    url = f"https://graph.facebook.com/v20.0/{wa['phone_number_id']}/messages"
    sent = []
    for num_ in to:
        digits = re.sub(r"\D", "", num_)
        if len(digits) == 10:
            digits = "91" + digits
        if wa.get("template"):
            payload = {"messaging_product": "whatsapp", "to": digits, "type": "template",
                       "template": {"name": wa["template"], "language": {"code": wa.get("lang", "en")},
                                    "components": [{"type": "body", "parameters": [
                                        {"type": "text", "text": body.replace("\n", " · ")[:1000]}]}]}}
        else:
            payload = {"messaging_product": "whatsapp", "to": digits, "type": "text",
                       "text": {"body": body[:4000]}}
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                     headers={"Authorization": f"Bearer {wa['token']}",
                                              "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            sent.append((digits, r.status))
    return sent
