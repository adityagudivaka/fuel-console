"""Plotly chart builders with the app's colour language."""
import plotly.graph_objects as go

from .util import kfmt

C_MS, C_HSD, C_OIL = "#3d7dff", "#22d3a6", "#f5a524"
PROD_COLOR = {"MS": C_MS, "HSD": C_HSD}
PROD_NAME = {"MS": "Petrol (MS)", "HSD": "Diesel (HSD)"}


def _base(fig, height):
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=24, b=8),
                      legend=dict(orientation="h", y=1.12, x=0),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.2)")
    return fig


def hbar_nozzles(items, value_key, unit, height=None):
    """items: list of dict(pump, prod, litres, amount). One bar per nozzle."""
    fig = go.Figure()
    order = [i["pump"] for i in items]
    for prod in ("MS", "HSD"):
        sub = [i for i in items if i["prod"] == prod]
        if not sub:
            continue
        fig.add_trace(go.Bar(
            y=[i["pump"] for i in sub], x=[i[value_key] for i in sub], orientation="h",
            name=PROD_NAME[prod], marker_color=PROD_COLOR[prod],
            text=[kfmt(i[value_key]) + unit for i in sub], textposition="outside",
            hovertemplate="%{y}<br>%{x:,.0f}" + unit + "<extra></extra>"))
    fig = _base(fig, height or max(280, 34 * len(items) + 70))
    fig.update_yaxes(categoryorder="array", categoryarray=order[::-1], gridcolor="rgba(0,0,0,0)")
    fig.update_xaxes(gridcolor="rgba(128,128,128,0.2)", showgrid=True)
    return fig


def grouped_bars(categories, series, money=True, height=320):
    fig = go.Figure()
    for s in series:
        fig.add_trace(go.Bar(x=categories, y=s["data"], name=s["name"], marker_color=s["color"],
                             text=[kfmt(v) for v in s["data"]], textposition="outside"))
    fig.update_layout(barmode="group", bargap=0.25)
    fig = _base(fig, height)
    fig.update_yaxes(tickprefix="₹" if money else "", tickformat=",.0f")
    return fig


def lines(categories, series, money=True, height=260):
    fig = go.Figure()
    for s in series:
        fig.add_trace(go.Scatter(x=categories, y=s["data"], name=s["name"], mode="lines+markers",
                                 line=dict(color=s["color"], width=3)))
    fig = _base(fig, height)
    fig.update_yaxes(tickprefix="₹" if money else "", tickformat=",.0f")
    return fig


def donut(labels, values, colors, center, height=260):
    fig = go.Figure(go.Pie(labels=labels, values=values, hole=0.66, marker=dict(colors=colors),
                           textinfo="percent", sort=False))
    fig.add_annotation(text=center, x=0.5, y=0.5, showarrow=False, font=dict(size=18))
    return _base(fig, height)
