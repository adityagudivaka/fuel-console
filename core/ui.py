"""Shared UI: theme CSS, KPI cards, headers, generic forms and CRUD tables."""
import datetime as dt

import pandas as pd
import streamlit as st

from . import auth, db, util
from .util import esc, fmt, num

CSS = """
<style>
.block-container{padding-top:1.4rem;padding-bottom:4rem;max-width:1400px}
footer,.stDeployButton{visibility:hidden}
section[data-testid="stSidebar"]{border-right:1px solid rgba(128,128,128,.2)}
/* header */
.afs-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:0 0 .9rem}
.afs-head h1{font-size:1.55rem;margin:0;font-weight:750;letter-spacing:-.2px}
.afs-head .sub{color:rgba(128,128,128,1);font-size:.88rem;margin-top:2px}
.afs-chip{font-size:.72rem;font-weight:700;letter-spacing:.05em;text-transform:uppercase;
  background:linear-gradient(135deg,#3d7dff,#22d3a6);color:#04121f;padding:3px 10px;border-radius:20px}
/* KPI cards */
.afs-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:.3rem 0 1rem}
.afs-kpi{border:1px solid rgba(128,128,128,.25);border-radius:14px;padding:14px 16px;
  background:linear-gradient(160deg,rgba(61,125,255,.07),rgba(34,211,166,.04));position:relative;overflow:hidden}
.afs-kpi .l{font-size:.78rem;color:rgba(128,128,128,1);font-weight:600}
.afs-kpi .v{font-size:1.6rem;font-weight:760;margin-top:5px;letter-spacing:-.4px;line-height:1.15}
.afs-kpi .d{font-size:.74rem;color:rgba(128,128,128,1);margin-top:3px}
.afs-kpi.good .v{color:#13a178}.afs-kpi.bad .v{color:#e0344f}.afs-kpi.warn .v{color:#d98a00}
.afs-kpi.ms{border-left:4px solid #3d7dff}.afs-kpi.hsd{border-left:4px solid #22d3a6}
.afs-kpi.big .v{font-size:2.1rem}
/* step cards */
.afs-step{font-size:.78rem;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:#3d7dff;margin-bottom:.2rem}
.afs-pill{display:inline-block;padding:2px 10px;border-radius:20px;font-size:.72rem;font-weight:700}
.afs-pill.ms{background:rgba(61,125,255,.16);color:#2f6bff}.afs-pill.hsd{background:rgba(34,211,166,.18);color:#0c8f6c}
.afs-calc{border:1px dashed rgba(128,128,128,.4);border-radius:10px;padding:8px 12px;font-size:.88rem}
.afs-calc b{font-variant-numeric:tabular-nums}
.afs-login{max-width:420px;margin:4vh auto 0}
.afs-login .logo{width:54px;height:54px;border-radius:15px;background:linear-gradient(135deg,#3d7dff,#22d3a6);
  display:grid;place-items:center;font-weight:800;color:#04121f;font-size:20px;margin:0 auto 10px}
div[data-testid="stTabs"] button[role="tab"]{font-weight:600}
.stButton>button,.stFormSubmitButton>button{border-radius:10px;font-weight:650}
@media(max-width:700px){.afs-kpi .v{font-size:1.3rem}.block-container{padding-left:.8rem;padding-right:.8rem}}
</style>
"""


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


# --------------------------------------------------------------- display
def header(title: str, sub: str = "", station: str = ""):
    chip = f'<span class="afs-chip">{esc(station)}</span>' if station else ""
    st.markdown(
        f'<div class="afs-head"><div><h1>{esc(title)}</h1>'
        f'<div class="sub">{esc(sub)}</div></div>{chip}</div>', unsafe_allow_html=True)


def kpi_html(label, value, desc="", tone=""):
    return (f'<div class="afs-kpi {esc(tone)}"><div class="l">{esc(label)}</div>'
            f'<div class="v">{esc(value)}</div><div class="d">{esc(desc)}</div></div>')


def kpis(items):
    """items: list of (label, value, desc, tone)."""
    html = "".join(kpi_html(*(list(i) + [""] * (4 - len(i)))) for i in items)
    st.markdown(f'<div class="afs-grid">{html}</div>', unsafe_allow_html=True)


def step(n, title):
    st.markdown(f'<div class="afs-step">Step {n}</div>', unsafe_allow_html=True)
    st.markdown(f"#### {title}")


def empty(msg):
    st.info(msg, icon="ℹ️")


def status_text(s):
    return {"OK": "🟢 OK", "DUE SOON": "🟠 DUE SOON", "EXPIRED": "🔴 EXPIRED"}.get(s, "—")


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
            out[k] = holder.number_input(label, value=float(num(v)), min_value=f.get("min", 0.0),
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


def crud(*, key, label, collection, rows, columns, fields, defaults=None, add=True,
         add_label=None, validate=None, transform=None, can_delete=None,
         empty_msg="No records yet.", height=420):
    """Inline add / edit / delete for a collection — no pop-ups.

    columns: [(header, getter(row), kind)] kind ∈ None|'money'|'d2'|'l1'|'int'
    validate(values, existing_or_None) -> error string or None
    transform(values, existing_or_None) -> dict to store
    """
    role = auth.current_user().get("role", "")
    if can_delete is None:
        can_delete = auth.can_delete(role)
    columns = [(c[0], c[1], c[2] if len(c) > 2 else None) for c in columns]
    ver = st.session_state.setdefault(f"{key}_ver", 0)
    adding = f"{key}_adding"
    defaults = defaults or {}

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
                    st.session_state[f"{key}_ver"] = ver + 1
                    st.toast(f"{label.capitalize()} saved", icon="✅")
                    st.rerun()

    if not rows:
        empty(empty_msg)
        return
    df = pd.DataFrame([{h: g(r) for h, g, _ in columns} for r in rows])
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
    ev = st.dataframe(df, hide_index=True, use_container_width=True, height=min(height, 38 + 35 * len(df)),
                      column_config=cfg, on_select="rerun", selection_mode="single-row",
                      key=f"{key}_tbl_{ver}")
    st.caption("Tap a row to edit or delete it.")
    sel = ev.selection.rows if ev and ev.selection else []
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
            if err:
                st.error(err)
            else:
                db.update_doc(collection, rec["id"], transform(vals, rec) if transform else vals)
                db.audit("update", f"{collection}/{rec['id']}")
                st.session_state[f"{key}_ver"] = ver + 1
                st.toast("Changes saved", icon="✅")
                st.rerun()
        if delete:
            if not confirm:
                st.warning("Tick “Confirm delete” first.")
            else:
                db.delete_doc(collection, rec["id"])
                db.audit("delete", f"{collection}/{rec['id']}")
                st.session_state[f"{key}_ver"] = ver + 1
                st.toast("Deleted", icon="🗑")
                st.rerun()
