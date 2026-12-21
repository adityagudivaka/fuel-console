"""Report export — Excel (openpyxl) and PDF (fpdf2).  Pure functions, no Streamlit."""
import io
import re
from datetime import datetime

import pandas as pd

_SHEET_BAD = re.compile(r"[\[\]:*?/\\]")
_REPL = {"₹": "Rs.", "—": "-", "–": "-", "→": "->", "←": "<-", "…": "...", "“": '"', "”": '"',
         "‘": "'", "’": "'", "•": "-", "×": "x", "≥": ">=", "≤": "<=", "\u00a0": " "}


def _sheet_name(name, used):
    base = _SHEET_BAD.sub(" ", str(name or "Sheet")).strip()[:31] or "Sheet"
    n, i = base, 2
    while n.lower() in used:
        suffix = f" ({i})"
        n = base[:31 - len(suffix)] + suffix
        i += 1
    used.add(n.lower())
    return n


def _safe_cell(v):
    """Neutralise spreadsheet formula injection (=, +, -, @ at the start of text)."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        try:
            float(v)
            return v
        except ValueError:
            return "'" + v
    return v


def to_excel(sheets: dict) -> bytes:
    """sheets: {sheet name: DataFrame}. Returns .xlsx bytes."""
    from openpyxl.utils import get_column_letter
    from openpyxl.styles import Font, PatternFill

    buf = io.BytesIO()
    used = set()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        if not sheets:
            pd.DataFrame({"": ["No data"]}).to_excel(xw, sheet_name="Report", index=False)
        for name, df in sheets.items():
            df = (df if isinstance(df, pd.DataFrame) else pd.DataFrame(df)).copy()
            for c in df.columns:
                if not pd.api.types.is_numeric_dtype(df[c]):
                    df[c] = df[c].map(_safe_cell)
            sn = _sheet_name(name, used)
            df.to_excel(xw, sheet_name=sn, index=False)
            ws = xw.sheets[sn]
            for cell in ws[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="D9480F")
            for i, col in enumerate(df.columns, 1):
                width = max([len(str(col))] + [len(str(v)) for v in df[col].head(300)]) + 2
                ws.column_dimensions[get_column_letter(i)].width = min(max(width, 8), 45)
            ws.freeze_panes = "A2"
    return buf.getvalue()


def latin1(s) -> str:
    """Core PDF fonts are latin-1 only: map common symbols, drop emoji etc."""
    s = "" if s is None else str(s)
    for k, v in _REPL.items():
        s = s.replace(k, v)
    return s.encode("latin-1", "ignore").decode("latin-1").strip()


def _fmt(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    if isinstance(v, float):
        return f"{v:,.2f}"
    if isinstance(v, int) and not isinstance(v, bool):
        return f"{v:,}"
    return latin1(v)


def to_pdf(title: str, subtitle: str = "", sections=None) -> bytes:
    """sections: [(heading, DataFrame)] → landscape A4 PDF bytes."""
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    pdf = FPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.set_title(latin1(title))
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 8, latin1(title), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(90, 100, 120)
    gen = datetime.now().strftime("%d %b %Y %H:%M")
    pdf.cell(0, 5, latin1(f"{subtitle}   |   generated {gen}" if subtitle else f"Generated {gen}"),
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0, 0, 0)
    head = FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=(217, 72, 15))
    for heading, df in sections or []:
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 6, latin1(heading), new_x="LMARGIN", new_y="NEXT")
        df = df if isinstance(df, pd.DataFrame) else pd.DataFrame(df)
        if df.empty:
            pdf.set_font("Helvetica", "I", 9)
            pdf.cell(0, 5, "No data", new_x="LMARGIN", new_y="NEXT")
            continue
        df = df.iloc[:, :14]                       # keep it readable on one page width
        pdf.set_font("Helvetica", "", 7.5 if len(df.columns) > 9 else 8.5)
        with pdf.table(headings_style=head, line_height=4.6, text_align="LEFT",
                       cell_fill_color=(255, 244, 236), cell_fill_mode="ROWS",
                       borders_layout="SINGLE_TOP_LINE") as table:
            r = table.row()
            for c in df.columns:
                r.cell(latin1(c))
            for row in df.itertuples(index=False):
                r = table.row()
                for v in row:
                    r.cell(_fmt(v))
    return bytes(pdf.output())


def safe_filename(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", latin1(s)).strip("_")[:80] or "report"
