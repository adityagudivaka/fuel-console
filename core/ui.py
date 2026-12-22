"""Shared UI: theme CSS, brand bar, KPI cards, generic forms, CRUD tables and exports."""
import base64
import json

import pandas as pd
import streamlit as st

from . import auth, db, export, util
from .util import esc, num

# ------------------------------------------------------------------ theme
# Colours are WCAG-AA checked against the page background of each theme
# (body text ≥ 7:1, muted text and status colours ≥ 4.5:1).
PALETTE = {
    "light": dict(primary="#D9480F", accent="#1E3A8A", text="#0F1B2D", muted="#556377",
                  card="#FFFFFF", card2="#F6F8FB", border="#D5DCE5",
                  good="#0F7B4F", bad="#C81E3A", warn="#A15C00",
                  ms="#1E3A8A", hsd="#0F7B4F", on_primary="#FFFFFF",
                  glow="rgba(217,72,15,.07)", head="#0F1B2D"),
    "dark": dict(primary="#FF7A2F", accent="#8DB8FF", text="#E8EEF8", muted="#9FB0CC",
                 card="#13203A", card2="#0F1B33", border="#2A3D62",
                 good="#34D399", bad="#FF6B81", warn="#FBBF24",
                 ms="#8DB8FF", hsd="#34D399", on_primary="#0B1426",
                 glow="rgba(255,122,47,.12)", head="#FFFFFF"),
}


def _vars(p: dict) -> str:
    return ";".join(f"--afs-{k.replace('_', '-')}:{v}" for k, v in p.items())


# Every custom element is coloured from --afs-* variables. The variables follow the theme the
# browser is ACTUALLY showing: a tiny script (THEME_PROBE_JS) reads the app background and sets
# <html data-afs-theme="light|dark">, so text can never end up light-on-light or dark-on-dark.
_CSS = """
:root{%(default)s}
:root[data-afs-theme=light]{%(light)s}
:root[data-afs-theme=dark]{%(dark)s}
/* ---- density: a compact, full-width console layout ---- */
.block-container{padding:3.2rem 1.5rem 2.5rem!important;max-width:100%%!important}
[data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"]{gap:.6rem}
[data-testid="stHorizontalBlock"]{gap:.75rem}
[data-testid="stSidebarUserContent"]{padding-top:.4rem;padding-bottom:1rem}
[data-testid="stSidebarNav"] a{padding-top:.18rem;padding-bottom:.18rem;min-height:1.9rem}
[data-testid="stSidebarNav"] a span{font-size:.88rem}
[data-testid="stSidebarNavSeparator"]{margin:.3rem 0}
[data-testid="stWidgetLabel"] p{font-size:.8rem;font-weight:600}
[data-testid="stExpander"] summary{padding:.45rem .75rem}
[data-testid="stTabs"] [role="tablist"]{gap:.25rem}
[data-testid="stTabs"] button[role="tab"]{padding:.35rem .7rem}
[data-testid="stTabs"] button[role="tab"] p{font-weight:600;font-size:.88rem}
[data-testid="stAlert"]>div{padding:.55rem .8rem}
[data-testid="stCaptionContainer"]{color:var(--afs-muted)!important}
hr{margin:.6rem 0!important}
footer{visibility:hidden}
/* primary buttons: neon orange on navy needs DARK text for contrast (white is only 2.6:1) */
button[kind="primary"],button[kind="primaryFormSubmit"],
[data-testid="stBaseButton-primary"],[data-testid="stBaseButton-primaryFormSubmit"]{color:var(--afs-on-primary)!important;font-weight:650}
button[kind="primary"] p,[data-testid="stBaseButton-primary"] p,
[data-testid="stBaseButton-primaryFormSubmit"] p{color:var(--afs-on-primary)!important}
button[kind^="primary"]:disabled,button[kind^="primary"]:disabled p{color:var(--afs-muted)!important;opacity:.85}
.stButton>button,.stFormSubmitButton>button,.stDownloadButton>button{font-weight:600;min-height:2.2rem;padding:.25rem .8rem}
/* brand bar */
.afs-brand{display:flex;align-items:center;gap:12px;padding:8px 14px;margin:0 0 .4rem;border-radius:8px;
  border:1px solid var(--afs-border);background:linear-gradient(100deg,var(--afs-glow),var(--afs-card) 60%%)}
.afs-brand img{height:36px;width:36px;object-fit:contain;border-radius:6px;background:#fff;padding:2px}
.afs-brand .mark{height:36px;width:36px;border-radius:7px;display:grid;place-items:center;font-weight:800;
  background:var(--afs-primary);color:var(--afs-on-primary);font-size:14px;letter-spacing:.5px}
.afs-brand .firm{font-size:1.02rem;font-weight:700;color:var(--afs-head);line-height:1.2}
.afs-brand .meta{font-size:.76rem;color:var(--afs-muted)}
.afs-brand .who{margin-left:auto;text-align:right;font-size:.78rem;color:var(--afs-muted);line-height:1.35}
.afs-brand .who b{color:var(--afs-text)}
.afs-role{display:inline-block;margin-left:6px;font-size:.64rem;font-weight:700;letter-spacing:.06em;text-transform:uppercase;
  padding:1px 7px;border-radius:4px;background:var(--afs-primary);color:var(--afs-on-primary)}
/* page header */
.afs-head{display:flex;align-items:baseline;gap:.8rem;flex-wrap:wrap;margin:.2rem 0 .3rem;padding-bottom:.35rem;
  border-bottom:1px solid var(--afs-border)}
.afs-head h1{font-size:1.2rem!important;margin:0!important;padding:0!important;font-weight:700;color:var(--afs-head)}
.afs-head .sub,.afs-muted{color:var(--afs-muted);font-size:.82rem}
/* KPI tiles */
.afs-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;margin:.1rem 0 .4rem}
.afs-kpi{border:1px solid var(--afs-border);border-radius:8px;padding:9px 12px;background:var(--afs-card);
  border-top:3px solid var(--afs-border)}
.afs-kpi .l{font-size:.68rem;color:var(--afs-muted);font-weight:700;text-transform:uppercase;letter-spacing:.05em}
.afs-kpi .v{font-size:1.25rem;font-weight:700;margin-top:3px;letter-spacing:-.3px;line-height:1.2;color:var(--afs-text);
  font-variant-numeric:tabular-nums}
.afs-kpi .d{font-size:.72rem;color:var(--afs-muted);margin-top:1px}
.afs-kpi.good .v{color:var(--afs-good)}.afs-kpi.bad .v{color:var(--afs-bad)}.afs-kpi.warn .v{color:var(--afs-warn)}
.afs-kpi.good{border-top-color:var(--afs-good)}.afs-kpi.bad{border-top-color:var(--afs-bad)}
.afs-kpi.warn{border-top-color:var(--afs-warn)}
.afs-kpi.ms{border-top-color:var(--afs-ms)}.afs-kpi.hsd{border-top-color:var(--afs-hsd)}
.afs-kpi.big{border-top-color:var(--afs-primary)}.afs-kpi.big .v{font-size:1.5rem}
/* section headers (settlement steps etc.) */
.afs-sec{display:flex;align-items:center;gap:8px;margin:.1rem 0 .15rem;font-size:.9rem;font-weight:700;color:var(--afs-head)}
.afs-sec .n{display:inline-grid;place-items:center;min-width:20px;height:20px;padding:0 5px;border-radius:4px;
  background:var(--afs-primary);color:var(--afs-on-primary);font-size:.72rem;font-weight:800}
.afs-sec .h{color:var(--afs-muted);font-weight:500;font-size:.78rem;margin-left:4px}
.afs-pill{display:inline-block;padding:1px 8px;border-radius:4px;font-size:.7rem;font-weight:700;border:1px solid}
.afs-pill.ms{color:var(--afs-ms);border-color:var(--afs-ms)}.afs-pill.hsd{color:var(--afs-hsd);border-color:var(--afs-hsd)}
.afs-calc{border:1px dashed var(--afs-border);border-radius:6px;padding:6px 10px;font-size:.84rem;color:var(--afs-text);
  background:var(--afs-card2)}
.afs-calc b{font-variant-numeric:tabular-nums}
/* summary strip */
.afs-sum{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));border:1px solid var(--afs-border);
  border-radius:8px;overflow:hidden;background:var(--afs-card)}
.afs-sum>div{padding:7px 11px;border-right:1px solid var(--afs-border)}
.afs-sum>div:last-child{border-right:none}
.afs-sum .l{font-size:.66rem;color:var(--afs-muted);font-weight:700;text-transform:uppercase;letter-spacing:.05em}
.afs-sum .v{font-size:1.02rem;font-weight:700;color:var(--afs-text);font-variant-numeric:tabular-nums}
.afs-sum .total{background:var(--afs-glow)}
.afs-sum .total .v{color:var(--afs-primary);font-size:1.2rem}
/* login */
.afs-login{max-width:400px;margin:4vh auto 0}
.afs-login .logo{width:52px;height:52px;border-radius:10px;background:var(--afs-primary);display:grid;place-items:center;
  font-size:26px;margin:0 auto 10px}
[data-testid="stDataFrame"],[data-testid="stTable"]{font-variant-numeric:tabular-nums}
@media(max-width:700px){.afs-kpi .v{font-size:1.1rem}.block-container{padding-left:.6rem!important;padding-right:.6rem!important}
  .afs-brand .who{display:none}.afs-brand .firm{font-size:.95rem}}
"""

# Sets <html data-afs-theme> from the real app background (installed once per browser tab).
THEME_PROBE_JS = """
if(!window.__afsThemeProbe){window.__afsThemeProbe=1;
 var probe=function(){var a=document.querySelector('.stApp');if(!a)return;
  var m=(getComputedStyle(a).backgroundColor||'').match(/[\\d.]+/g);if(!m||m.length<3)return;
  var t=(0.299*m[0]+0.587*m[1]+0.114*m[2])/255<0.5?'dark':'light';
  if(document.documentElement.getAttribute('data-afs-theme')!==t)document.documentElement.setAttribute('data-afs-theme',t);};
 probe();setInterval(probe,400);}
"""


def active_theme(pref=None) -> str:
    """The theme the browser is actually showing (falls back to the user's preference, then light)."""
    try:
        t = st.context.theme.type
    except Exception:
        t = None
    if t in ("light", "dark"):
        return t
    return pref if pref in ("light", "dark") else "light"


def inject_css(theme="light"):
    css = _CSS % {"default": _vars(PALETTE.get(theme, PALETTE["light"])),
                  "light": _vars(PALETTE["light"]), "dark": _vars(PALETTE["dark"])}
    st.html(f"<style>{css}</style>")
    st.html(_script(THEME_PROBE_JS), unsafe_allow_javascript=True, width="content")


def _script(js: str) -> str:
    """Wrap JS so Streamlit's sanitizer keeps it.

    DOMPurify (SAFE_FOR_XML) silently drops any <script> whose text contains "<" followed by a
    letter/digit (e.g. ``i<n``), so the code is shipped base64-encoded and run via Function()."""
    b64 = base64.b64encode(js.encode("utf-8")).decode("ascii")
    return ("<script>(new Function(decodeURIComponent(Array.prototype.map.call(atob('%s'),"
            "function(c){return '%%'+('00'+c.charCodeAt(0).toString(16)).slice(-2)}).join(''))))();"
            "</script>" % b64)


def run_js(snippets):
    """Execute queued JS (cookie writes, theme switch) once, in the main document."""
    if snippets:
        st.html(_script("(function(){" + "\n".join(snippets) + "})();"),
                unsafe_allow_javascript=True, width="content")


def theme_js(pref: str, url_paths) -> str:
    """Make Streamlit's own theme selector follow the user's saved preference.

    Streamlit keeps the chosen theme in localStorage under a per-path key whose value is a
    JSON string ("Light"/"Dark"). We write it for the app root, every page path and any key
    Streamlit already created, then reload once if the current path disagrees.
    A sessionStorage counter prevents any reload loop."""
    want = json.dumps(json.dumps("Dark" if pref == "dark" else "Light"))
    return """
var want=%s, pages=%s, p=window.location.pathname, base=p;
for (var i=0;i<pages.length;i++){var u='/'+pages[i];
  if (p.endsWith(u)||p.endsWith(u+'/')){base=p.slice(0,p.lastIndexOf(u));break;}}
base=base.replace(/\\/+$/,'');
var keys=[base+'/', base||'/', p];
for (var j=0;j<pages.length;j++){keys.push(base+'/'+pages[j]);keys.push(base+'/'+pages[j]+'/');}
var cur=localStorage.getItem('stActiveTheme-'+p+'-v2');
keys.forEach(function(k){localStorage.setItem('stActiveTheme-'+k+'-v2', want);});
for (var x=0;x<localStorage.length;x++){var key=localStorage.key(x);
  if (key && key.indexOf('stActiveTheme-')===0 && /-v2$/.test(key)) localStorage.setItem(key, want);}
var n=+(sessionStorage.getItem('afsThemeReload')||0);
if (cur!==want && n<2){sessionStorage.setItem('afsThemeReload', n+1); window.location.reload();}
else {sessionStorage.removeItem('afsThemeReload');}
""" % (want, json.dumps(list(url_paths)))


_MIMES = {"image/png", "image/jpeg", "image/webp"}


def logo_bytes(branding: dict):
    try:
        if branding and branding.get("mime") in _MIMES and branding.get("b64"):
            return base64.b64decode(branding["b64"])
    except Exception:
        pass
    return None


def brand_bar(firm_name: str, meta: str, user_name: str, role_label: str, branding=None):
    initials = "".join(w[0] for w in (firm_name or "F S").split()[:2]).upper() or "FS"
    if branding and branding.get("mime") in _MIMES and branding.get("b64"):
        mark = f'<img alt="logo" src="data:{branding["mime"]};base64,{esc(branding["b64"])}"/>'
    else:
        mark = f'<div class="mark">{esc(initials)}</div>'
    st.html(f'<div class="afs-brand">{mark}<div><div class="firm">{esc(firm_name)}</div>'
            f'<div class="meta">{esc(meta)}</div></div>'
            f'<div class="who"><b>{esc(user_name)}</b><span class="afs-role">{esc(role_label)}</span>'
            f'<br>{esc(util.today().strftime("%a, %d %b %Y"))}</div></div>')


# --------------------------------------------------------------- display
def header(title: str, sub: str = "", station: str = ""):
    """Page title. (The firm name is shown once, in the brand bar, so `station` is ignored.)"""
    st.html(f'<div class="afs-head"><h1>{esc(title)}</h1><div class="sub">{esc(sub)}</div></div>')


def kpi_html(label, value, desc="", tone=""):
    return (f'<div class="afs-kpi {esc(tone)}"><div class="l">{esc(label)}</div>'
            f'<div class="v">{esc(value)}</div><div class="d">{esc(desc)}</div></div>')


def kpis(items):
    """items: list of (label, value, desc, tone)."""
    html = "".join(kpi_html(*(list(i) + [""] * (4 - len(i)))) for i in items)
    st.html(f'<div class="afs-grid">{html}</div>')


def step(n, title, hint=""):
    h = f'<span class="h">{esc(hint)}</span>' if hint else ""
    st.html(f'<div class="afs-sec"><span class="n">{esc(n)}</span>{esc(title)}{h}</div>')


def section(title, hint=""):
    h = f'<span class="h">{esc(hint)}</span>' if hint else ""
    st.html(f'<div class="afs-sec">{esc(title)}{h}</div>')


def summary_strip(items):
    """Compact horizontal figures. items: [(label, value, is_total)]."""
    cells = "".join(f'<div class="{"total" if (len(i) > 2 and i[2]) else ""}"><div class="l">{esc(i[0])}</div>'
                    f'<div class="v">{esc(i[1])}</div></div>' for i in items)
    st.html(f'<div class="afs-sum">{cells}</div>')


def empty(msg):
    st.info(msg, icon="ℹ️")


def status_text(s):
    return {"OK": "🟢 OK", "DUE SOON": "🟠 DUE SOON", "EXPIRED": "🔴 EXPIRED"}.get(s, "—")


# ---------------------------------------------------------------- export
def export_buttons(key: str, title: str, data, subtitle: str = ""):
    """Excel + PDF download buttons. `data` is a DataFrame or {sheet/section name: DataFrame}.
    Files are generated lazily, only when a button is clicked."""
    sheets = data if isinstance(data, dict) else {title: data}
    sheets = {k: v for k, v in sheets.items() if v is not None}
    if not sheets or all(getattr(v, "empty", True) for v in sheets.values()):
        return
    firm = ""
    try:
        firm = db.current_firm().get("name", "")
    except PermissionError:
        pass
    fname = export.safe_filename(f"{firm}_{title}_{util.today_iso()}")
    sub = " | ".join(x for x in (firm, subtitle) if x)
    c1, c2, _ = st.columns([1, 1, 4])
    c1.download_button("⬇ Excel", data=lambda: export.to_excel(sheets), file_name=f"{fname}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       key=f"{key}_xlsx", on_click="ignore", width="stretch")
    c2.download_button("⬇ PDF", data=lambda: export.to_pdf(title, sub, list(sheets.items())),
                       file_name=f"{fname}.pdf", mime="application/pdf", key=f"{key}_pdf",
                       on_click="ignore", width="stretch")


# ------------------------------------------------------------ form fields
def _as_date(v, default=None):
    d = util.parse_date(v)
    return d or default or util.today()


def build_fields(fields, values, kp):
    """Render widgets for a field spec and return {key: value}. Call inside st.form.
    Fields flow two-per-row; `wide` fields (and textareas) take a full row."""
    out = {}
    cols = None
    i = 0
    for f in fields:
        k, t, label = f["key"], f.get("type", "text"), f["label"]
        v = values.get(k, f.get("default"))
        wk = f"{kp}_{k}"
        if f.get("wide") or t == "textarea":
            holder, i = st, 0
        else:
            if i % 2 == 0:
                cols = st.columns(2)
            holder = cols[i % 2]
            i += 1
        if t == "text":
            out[k] = holder.text_input(label, value="" if v is None else str(v), key=wk,
                                       max_chars=f.get("max", 200), help=f.get("help"))
        elif t == "textarea":
            out[k] = holder.text_area(label, value="" if v is None else str(v), key=wk,
                                      max_chars=f.get("max", 500), help=f.get("help"))
        elif t == "number":
            lo = f.get("min", 0.0)
            val = float(num(v))
            if lo is not None:
                lo = float(lo)
                val = max(val, lo)  # Streamlit raises if value < min_value (e.g. old negative data)
            out[k] = holder.number_input(label, value=val, min_value=lo,
                                         step=float(f.get("step", 1.0)),
                                         format=f.get("format", "%.2f"), key=wk, help=f.get("help"))
        elif t == "num_opt":
            raw = holder.text_input(label, value="" if v in (None, "") else str(v), key=wk,
                                    help=f.get("help") or "Leave blank if not applicable")
            out[k] = None if raw.strip() == "" else num(raw, default=None)
        elif t == "date":
            out[k] = holder.date_input(label, value=_as_date(v), key=wk,
                                       max_value=f.get("max_date")).isoformat()
        elif t == "select":
            opts = list(f.get("options", []))
            labels = f.get("labels") or {}
            if v not in (None, "") and v not in opts:
                opts.append(v)
            if not opts:
                holder.warning(f"No options available for “{label}”.")
                out[k] = None
            else:
                idx = opts.index(v) if v in opts else 0
                out[k] = holder.selectbox(label, opts, index=idx, key=wk, help=f.get("help"),
                                          format_func=lambda x, _l=labels: _l.get(x, x))
        else:
            raise ValueError(f"unknown field type {t}")
    return out


def _flag(key, val):
    st.session_state[key] = val


def _bump(key):
    st.session_state[f"{key}_ver"] = st.session_state.get(f"{key}_ver", 0) + 1


def table_df(rows, columns):
    columns = [(c[0], c[1], c[2] if len(c) > 2 else None) for c in columns]
    return pd.DataFrame([{h: g(r) for h, g, _ in columns} for r in rows], columns=[c[0] for c in columns])


def crud(*, key, label, collection, rows, columns, fields, defaults=None, add=True,
         add_label=None, validate=None, transform=None, can_delete=None, readonly=False,
         update_fn=None, delete_fn=None, add_fn=None, export_title=None,
         empty_msg="No records yet.", height=420):
    """Inline add / edit / delete for a collection — no pop-ups.

    columns: [(header, getter(row), kind)] kind ∈ None|'money'|'d2'|'l1'|'int'
    validate(values, existing_or_None) -> error string or None
    transform(values, existing_or_None) -> dict to store
    add_fn(doc) / update_fn(rec, doc) / delete_fn(rec) -> error string or None  (replace the default
        single-doc write, e.g. to keep linked records in sync atomically)
    readonly: list only (no add / edit / delete).
    """
    role = auth.current_user().get("role", "")
    if can_delete is None:
        can_delete = auth.can_delete(role)
    columns = [(c[0], c[1], c[2] if len(c) > 2 else None) for c in columns]
    ver = st.session_state.setdefault(f"{key}_ver", 0)
    adding = f"{key}_adding"
    defaults = defaults or {}
    add = add and not readonly

    if add:
        st.button(add_label or f"➕ Add {label}", key=f"{key}_addbtn", type="primary",
                  on_click=_flag, args=(adding, not st.session_state.get(adding, False)))

    if add and st.session_state.get(adding):
        with st.container(border=True):
            st.markdown(f"**New {label}**")
            with st.form(f"{key}_addform_{ver}"):
                vals = build_fields(fields, defaults, f"{key}_a{ver}")
                c1, c2, _ = st.columns([1, 1, 3])
                save = c1.form_submit_button("💾 Save", type="primary")
                cancel = c2.form_submit_button("Cancel")
            if cancel:
                st.session_state[adding] = False
                st.rerun()
            if save:
                err = validate(vals, None) if validate else None
                if not err:
                    doc = transform(vals, None) if transform else vals
                    if add_fn:
                        err = add_fn(doc)
                    else:
                        db.add_doc(collection, doc)
                if err:
                    st.error(err)
                else:
                    db.audit("create", f"{collection}")
                    st.session_state[adding] = False
                    _bump(key)
                    st.toast(f"{label.capitalize()} saved", icon="✅")
                    st.rerun()

    if not rows:
        empty(empty_msg)
        return
    df = table_df(rows, columns)
    cfg = {}
    for h, _, kind in columns:
        if kind == "money":
            cfg[h] = st.column_config.NumberColumn(h, format="%.0f")
        elif kind == "d2":
            cfg[h] = st.column_config.NumberColumn(h, format="%.2f")
        elif kind == "l1":
            cfg[h] = st.column_config.NumberColumn(h, format="%.1f")
        elif kind == "int":
            cfg[h] = st.column_config.NumberColumn(h, format="%d")
    ev = st.dataframe(df, hide_index=True, width="stretch", height=min(height, 38 + 35 * len(df)),
                      column_config=cfg, on_select="ignore" if readonly else "rerun",
                      selection_mode="single-row", key=f"{key}_tbl_{ver}")
    export_buttons(f"{key}_exp", export_title or label.capitalize(), df)
    if readonly:
        return
    st.caption("Tap a row to edit or delete it.")
    sel = ev.selection.rows if ev and getattr(ev, "selection", None) else []
    if not sel or sel[0] >= len(rows):
        return
    rec = rows[sel[0]]
    with st.container(border=True):
        st.markdown(f"**Edit {label}**")
        with st.form(f"{key}_edit_{rec['id']}_{ver}"):
            vals = build_fields(fields, rec, f"{key}_e{rec['id']}_{ver}")
            confirm = st.checkbox("Confirm delete", key=f"{key}_cf_{rec['id']}_{ver}") if can_delete else False
            c1, c2, _ = st.columns([1, 1, 3])
            save = c1.form_submit_button("💾 Save changes", type="primary")
            delete = c2.form_submit_button("🗑 Delete", disabled=not can_delete)
        if not can_delete:
            st.caption("Your role cannot delete records.")
        if save:
            err = validate(vals, rec) if validate else None
            if not err:
                doc = transform(vals, rec) if transform else vals
                if update_fn:
                    err = update_fn(rec, doc)
                else:
                    db.update_doc(collection, rec["id"], doc)
            if err:
                st.error(err)
            else:
                db.audit("update", f"{collection}/{rec['id']}")
                _bump(key)
                st.toast("Changes saved", icon="✅")
                st.rerun()
        if delete and can_delete:
            if not confirm:
                st.warning("Tick “Confirm delete” first.")
            else:
                err = delete_fn(rec) if delete_fn else db.delete_doc(collection, rec["id"])
                if err:
                    st.error(err)
                else:
                    db.audit("delete", f"{collection}/{rec['id']}")
                    _bump(key)
                    st.toast("Deleted", icon="🗑")
                    st.rerun()
