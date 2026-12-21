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
    "light": dict(primary="#D9480F", accent="#1E3A8A", text="#0B1F3A", muted="#5B6B85",
                  card="#FFFFFF", card2="#FFF4EC", border="#EBCDB8",
                  good="#0F7B4F", bad="#C81E3A", warn="#A15C00",
                  ms="#1E3A8A", hsd="#0F7B4F", on_primary="#FFFFFF",
                  glow="rgba(217,72,15,.10)"),
    "dark": dict(primary="#FF7A2F", accent="#8DB8FF", text="#E8EEF8", muted="#9FB0CC",
                 card="#13203A", card2="#0F1B33", border="#2A3D62",
                 good="#34D399", bad="#FF6B81", warn="#FBBF24",
                 ms="#8DB8FF", hsd="#34D399", on_primary="#0B1426",
                 glow="rgba(255,122,47,.16)"),
}

_CSS = """
:root{--afs-p:%(primary)s;--afs-a:%(accent)s;--afs-t:%(text)s;--afs-m:%(muted)s;--afs-card:%(card)s;
--afs-card2:%(card2)s;--afs-b:%(border)s;--afs-good:%(good)s;--afs-bad:%(bad)s;--afs-warn:%(warn)s;
--afs-ms:%(ms)s;--afs-hsd:%(hsd)s;--afs-onp:%(on_primary)s;--afs-glow:%(glow)s}
.block-container{padding-top:1.2rem;padding-bottom:4rem;max-width:1400px}
footer{visibility:hidden}
/* primary buttons: neon orange on navy needs DARK text for contrast (white is only 2.6:1) */
button[kind="primary"],button[kind="primaryFormSubmit"],
[data-testid="stBaseButton-primary"],[data-testid="stBaseButton-primaryFormSubmit"]{color:var(--afs-onp)!important;font-weight:700}
button[kind="primary"] p,[data-testid="stBaseButton-primary"] p,
[data-testid="stBaseButton-primaryFormSubmit"] p{color:var(--afs-onp)!important}
.stButton>button,.stFormSubmitButton>button,.stDownloadButton>button{border-radius:10px;font-weight:650}
/* brand bar */
.afs-brand{display:flex;align-items:center;gap:14px;padding:10px 16px;margin:-.2rem 0 1rem;border-radius:14px;
  border:1px solid var(--afs-b);background:linear-gradient(120deg,var(--afs-glow),transparent 70%%)}
.afs-brand img{height:46px;width:46px;object-fit:contain;border-radius:10px;background:#fff;padding:3px}
.afs-brand .mark{height:46px;width:46px;border-radius:12px;display:grid;place-items:center;font-weight:800;
  background:var(--afs-p);color:var(--afs-onp);font-size:17px;letter-spacing:.5px}
.afs-brand .firm{font-size:1.25rem;font-weight:780;color:var(--afs-t);line-height:1.2}
.afs-brand .meta{font-size:.82rem;color:var(--afs-m)}
.afs-brand .who{margin-left:auto;text-align:right;font-size:.82rem;color:var(--afs-m)}
.afs-brand .who b{color:var(--afs-t)}
.afs-role{display:inline-block;margin-top:2px;font-size:.7rem;font-weight:750;letter-spacing:.05em;text-transform:uppercase;
  padding:2px 9px;border-radius:20px;background:var(--afs-p);color:var(--afs-onp)}
/* page header */
.afs-head{margin:0 0 .8rem}
.afs-head h1{font-size:1.5rem;margin:0;padding:0;font-weight:760;letter-spacing:-.2px;color:var(--afs-t)}
.afs-head .sub,.afs-muted{color:var(--afs-m);font-size:.9rem}
/* KPI cards */
.afs-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:.3rem 0 1rem}
.afs-kpi{border:1px solid var(--afs-b);border-radius:14px;padding:14px 16px;background:var(--afs-card);
  box-shadow:inset 0 3px 0 var(--afs-glow)}
.afs-kpi .l{font-size:.8rem;color:var(--afs-m);font-weight:650}
.afs-kpi .v{font-size:1.6rem;font-weight:780;margin-top:5px;letter-spacing:-.4px;line-height:1.15;color:var(--afs-t);
  font-variant-numeric:tabular-nums}
.afs-kpi .d{font-size:.76rem;color:var(--afs-m);margin-top:3px}
.afs-kpi.good .v{color:var(--afs-good)}.afs-kpi.bad .v{color:var(--afs-bad)}.afs-kpi.warn .v{color:var(--afs-warn)}
.afs-kpi.ms{border-left:4px solid var(--afs-ms)}.afs-kpi.hsd{border-left:4px solid var(--afs-hsd)}
.afs-kpi.big .v{font-size:2.1rem}.afs-kpi.big{border-left:4px solid var(--afs-p)}
/* settlement steps */
.afs-step{font-size:.78rem;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:var(--afs-p);margin-bottom:.2rem}
.afs-pill{display:inline-block;padding:2px 10px;border-radius:20px;font-size:.74rem;font-weight:700;border:1px solid}
.afs-pill.ms{color:var(--afs-ms);border-color:var(--afs-ms)}.afs-pill.hsd{color:var(--afs-hsd);border-color:var(--afs-hsd)}
.afs-calc{border:1px dashed var(--afs-b);border-radius:10px;padding:8px 12px;font-size:.9rem;color:var(--afs-t)}
.afs-calc b{font-variant-numeric:tabular-nums}
/* login */
.afs-login{max-width:420px;margin:4vh auto 0}
.afs-login .logo{width:58px;height:58px;border-radius:16px;background:var(--afs-p);display:grid;place-items:center;
  font-size:28px;margin:0 auto 10px}
div[data-testid="stTabs"] button[role="tab"] p{font-weight:650}
/* tables: tabular figures for money columns */
[data-testid="stDataFrame"],[data-testid="stTable"]{font-variant-numeric:tabular-nums}
@media(max-width:700px){.afs-kpi .v{font-size:1.3rem}.block-container{padding-left:.7rem;padding-right:.7rem}
  .afs-brand .who{display:none}.afs-brand .firm{font-size:1.05rem}}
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
    css = _CSS % PALETTE.get(theme, PALETTE["light"])
    st.html(f"<style>{css}</style>")


def run_js(snippets):
    """Execute queued JS (cookie writes, theme switch) once, in the main document."""
    if snippets:
        st.html("<script>(function(){" + "\n".join(snippets) + "})();</script>",
                unsafe_allow_javascript=True, width="content")


def theme_js(pref: str, url_paths) -> str:
    """Make Streamlit's own theme selector follow the user's saved preference.

    Streamlit keeps the chosen theme in localStorage under a per-path key, so we write it for the
    app root and every page path, then reload once if the current path disagrees.
    A sessionStorage counter prevents any reload loop."""
    want = json.dumps("Dark" if pref == "dark" else "Light")
    return """
var want=%s, pages=%s, p=window.location.pathname, base=p;
for (var i=0;i<pages.length;i++){var u='/'+pages[i];
  if (p.endsWith(u)||p.endsWith(u+'/')){base=p.slice(0,p.lastIndexOf(u));break;}}
base=base.replace(/\\/+$/,'');
var keys=[base+'/', base||'/'];
for (var j=0;j<pages.length;j++){keys.push(base+'/'+pages[j]);keys.push(base+'/'+pages[j]+'/');}
var cur=localStorage.getItem('stActiveTheme-'+p+'-v2');
keys.forEach(function(k){localStorage.setItem('stActiveTheme-'+k+'-v2', want);});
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
            f'<div class="who"><b>{esc(user_name)}</b><br><span class="afs-role">{esc(role_label)}</span></div></div>')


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


def step(n, title):
    st.html(f'<div class="afs-step">Step {esc(n)}</div>')
    st.markdown(f"#### {title}")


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
         update_fn=None, delete_fn=None, export_title=None,
         empty_msg="No records yet.", height=420):
    """Inline add / edit / delete for a collection — no pop-ups.

    columns: [(header, getter(row), kind)] kind ∈ None|'money'|'d2'|'l1'|'int'
    validate(values, existing_or_None) -> error string or None
    transform(values, existing_or_None) -> dict to store
    update_fn(rec, doc) / delete_fn(rec) -> error string or None  (replace the default single-doc write,
        e.g. to keep linked records in sync atomically)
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
                if err:
                    st.error(err)
                else:
                    doc = transform(vals, None) if transform else vals
                    db.add_doc(collection, doc)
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
