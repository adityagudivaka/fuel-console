"""Pure helpers (no Streamlit imports) — dates, numbers, Indian formatting."""
import html
import math
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def today() -> date:
    return datetime.now(IST).date()


def today_iso() -> str:
    return today().isoformat()


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def num(v, default=0.0) -> float:
    try:
        if v is None or v == "":
            return default
        n = float(v)
        return n if math.isfinite(n) else default
    except (TypeError, ValueError):
        return default


def round2(v) -> float:
    return round(num(v) + 1e-9, 2)


def esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def parse_date(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


# ---- months -----------------------------------------------------------
def month_key(d) -> str:
    return (d or "")[:7]


def month_bounds(mk: str):
    y, m = int(mk[:4]), int(mk[5:7])
    start = date(y, m, 1)
    nxt = date(y + (1 if m == 12 else 0), 1 if m == 12 else m + 1, 1)
    return start.isoformat(), (nxt - timedelta(days=1)).isoformat()


def days_in_month(mk: str) -> int:
    return int(month_bounds(mk)[1][8:10])


def month_label(mk: str) -> str:
    if not mk:
        return ""
    return date(int(mk[:4]), int(mk[5:7]), 1).strftime("%b %y")


def shift_month(mk: str, delta: int) -> str:
    y, m = int(mk[:4]), int(mk[5:7])
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def recent_months(n: int = 12, ref: str = None):
    ref = ref or month_key(today_iso())
    return [shift_month(ref, -i) for i in range(n)]


# ---- Indian number formatting ------------------------------------------
def fmt(n, dec: int = 0) -> str:
    if n is None or n == "":
        return "—"
    try:
        x = float(n)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(x):
        return "—"
    s = f"{abs(x):.{dec}f}"
    ip, _, fp = s.partition(".")
    if len(ip) > 3:
        head, tail = ip[:-3], ip[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        ip = ",".join(parts + [tail])
    out = ip + ("." + fp if dec else "")
    return ("-" if x < 0 and float(s) != 0 else "") + out


def rupee(n, dec: int = 0) -> str:
    out = fmt(n, dec)
    if out == "—":
        return out
    return ("-₹" + out[1:]) if out.startswith("-") else "₹" + out


def kfmt(v: float) -> str:
    v = num(v)
    a = abs(v)
    if a >= 1e7:
        return f"{v / 1e7:.1f}Cr".replace(".0Cr", "Cr")
    if a >= 1e5:
        return f"{v / 1e5:.1f}L".replace(".0L", "L")
    if a >= 1e3:
        return f"{v / 1e3:.1f}k".replace(".0k", "k")
    return fmt(v)
