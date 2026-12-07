"""Uncertainty & checks: what moves the result, range over variants, route A vs B, conclusions, back-tests."""

from __future__ import annotations

import altair as alt
import common
import numpy as np
import pandas as pd
import streamlit as st

from pce68 import dashboard as db
from pce68.uncertainty import REVENUE, is_central, tornado, window_mean

cfg = common.config()
u = cfg["uncertainty"]
df, _ = common.variants()
scenario = st.session_state["scenario"]
central = {k: (float(v) if k == "damping" else v) for k, v in u["central"].items()}
factors = {k: [float(x) if k == "damping" else x for x in v] for k, v in u["factors"].items()}
window = [int(y) for y in u["window"]]
shade = common.extrapolation()
out = common.output_dir()

st.title("Uncertainty & checks")

# ---------------------------------------------------------------- tornado
st.subheader("What moves the result most")
gws = sorted(df["gw"].unique())
years = sorted(df["year"].unique())
c1, c2, c3 = st.columns(3)
gw = c1.select_slider(
    "GW installed", gws, value=10.0 if 10.0 in gws else gws[-1], key="t_gw", format_func=lambda g: f"{g:g} GW"
)
year = c2.selectbox("Year", years, index=years.index(2030) if 2030 in years else 0, key="t_year")
duration = c3.radio(
    "Duration",
    sorted(df["duration_h"].unique()),
    horizontal=True,
    key="t_duration",
    index=sorted(df["duration_h"].unique()).index(scenario["duration_h"]),
    format_func=lambda d: f"{d:g} h",
)
try:
    centre, t = tornado(df, central, gw, year, duration, factors)
except ValueError as error:
    st.warning(f"Not computable here: {error}")
else:
    short = {
        "damping": "α  market reaction",
        "embedded_storage": "B  batteries in forecast",
        "horizon": "Foresight",
    }
    t["Factor"] = t["factor"].map(lambda f: short.get(f, db.FACTOR_LABELS[f]))
    flat = t.drop(columns=["levels", "not_computed"])
    bars = (
        alt.Chart(flat)
        .mark_bar(height=22, cornerRadius=4, color=common.BLUE, opacity=0.35)
        .encode(
            y=alt.Y("Factor:N", sort=None, title=None, axis=alt.Axis(labelLimit=220)),
            x=alt.X("low:Q", title="Revenue per MW (k€/MW/year)"),
            x2="high:Q",
            tooltip=[
                "Factor:N",
                alt.Tooltip("low:Q", format=",.1f"),
                alt.Tooltip("high:Q", format=",.1f"),
                alt.Tooltip("width:Q", title="Width", format=",.1f"),
            ],
        )
    )
    pts = pd.DataFrame(
        [
            {
                "Factor": r["Factor"],
                "Level": db.level_label(r["factor"], k),
                "value": v,
                "central": (float(k) if r["factor"] == "damping" else k) == central.get(r["factor"]),
            }
            for _, r in t.iterrows()
            for k, v in r["levels"].items()
            if np.isfinite(v)
        ]
    )
    dots = (
        alt.Chart(pts)
        .mark_point(filled=True, size=90, color=common.BLUE)
        .encode(
            y=alt.Y("Factor:N", sort=None),
            x="value:Q",
            tooltip=["Factor:N", "Level:N", alt.Tooltip("value:Q", format=",.1f")],
        )
    )
    labels = (
        alt.Chart(pts[~pts["central"]])
        .mark_text(dy=-16, fontSize=11)  # central = dashed line
        .encode(y=alt.Y("Factor:N", sort=None), x="value:Q", text="Level:N")
    )
    rule = (
        alt.Chart(pd.DataFrame({"x": [centre]})).mark_rule(color="#dc3c3d", strokeDash=[6, 4]).encode(x="x:Q")
    )
    common.show(
        (bars + dots + labels + rule).properties(height=70 * len(t) + 40), flat.assign(central=centre)
    )
    st.caption(
        f"Each factor moves alone, the others at the central case (dashed line: {centre:.1f} k€/MW/year at "
        f"{gw:g} GW in {year}, {duration:g} h). The longest bar is the biggest unknown. "
        + (
            "Not computed: "
            + ", ".join(
                f"{db.FACTOR_LABELS[r['factor']]} = {', '.join(map(str, r['not_computed']))}"
                for _, r in t.iterrows()
                if r["not_computed"]
            )
            + "."
            if any(len(r) for r in t["not_computed"])
            else ""
        )
    )

# ---------------------------------------------------------------- fan
st.subheader(f"Range over all variants (mean {window[0]}-{window[1]})")
w = window_mean(df, window)
w["Duration"] = w["duration_h"].map(lambda d: f"{d:g} h")
rng = w.groupby(["Duration", "gw"])[REVENUE].agg(["min", "max", "count"]).reset_index()
rng = rng.rename(columns={"count": "variants"})
cen = w[is_central(w, central)]
domain = sorted(w["Duration"].unique())
colors = [common.DURATION_COLORS.get(d, common.BLUE) for d in domain]
scale = alt.Scale(domain=domain, range=colors)
area = (
    alt.Chart(rng)
    .mark_area(opacity=0.15)
    .encode(
        x=alt.X("gw:Q", title="GW installed in Spain"),
        y=alt.Y("min:Q", title="Revenue per MW (k€/MW/year)"),
        y2="max:Q",
        color=alt.Color("Duration:N", scale=scale),
        tooltip=[
            "Duration:N",
            alt.Tooltip("gw:Q", title="GW"),
            alt.Tooltip("min:Q", format=",.1f"),
            alt.Tooltip("max:Q", format=",.1f"),
        ],
    )
)
line = (
    alt.Chart(cen)
    .mark_line(strokeWidth=2)
    .encode(x="gw:Q", y=f"{REVENUE}:Q", color=alt.Color("Duration:N", scale=scale, title="Duration"))
)
pts = (
    alt.Chart(cen)
    .mark_point(filled=True, size=40)
    .encode(
        x="gw:Q",
        y=f"{REVENUE}:Q",
        color=alt.Color("Duration:N", scale=scale),
        tooltip=[
            "Duration:N",
            alt.Tooltip("gw:Q", title="GW"),
            alt.Tooltip(f"{REVENUE}:Q", title="Central", format=",.1f"),
        ],
    )
)
common.show(
    (area + line + pts).properties(height=340),
    rng.merge(
        cen[["Duration", "gw", REVENUE]].rename(columns={REVENUE: "central"}),
        on=["Duration", "gw"],
        how="left",
    ),
)
st.caption(
    "Line: central case; band: lowest and highest of the variants (B, α, foresight) computed at that "
    "size. The band can jump where more variants become computable: with B estimated, small fleets are not "
    "computed (count in the table)."
)

# ---------------------------------------------------------------- route A vs route B
st.subheader("Two methods, one answer?")
model = common.table(f"{out}/model_uncertainty.csv")
if model is None:
    st.info("Run scripts/12_adjust_forecast.py then scripts/16_uncertainty.py for the route A comparison.")
else:
    st.markdown(
        "**Route B** (reference) re-plans the fleet on the forecast with the price response. **Route A** "
        "applies the emulator's price change learned on 2026. When they part, the model is outside "
        "what it has seen: read the figures as orders of magnitude."
    )
    mg = sorted(model["gw"].unique())
    gw_m = st.select_slider(
        "GW installed", mg, value=mg[len(mg) // 2], format_func=lambda g: f"{g:g} GW", key="ab_gw"
    )
    m = model[model["gw"] == gw_m]
    long = m.melt(
        id_vars=["year"],
        value_vars=["spread_E", "spread_route_b", "spread_route_a"],
        var_name="Series",
        value_name="spread",
    )
    names = {
        "spread_E": "Forecast, no added fleet",
        "spread_route_b": "Route B (reference)",
        "spread_route_a": "Route A (emulator)",
    }
    long["Series"] = long["Series"].map(names)
    dom = list(names.values())
    chart = common.lines(
        long,
        "year",
        "spread",
        "Series",
        x_title="Year",
        y_title="Daily 2 h spread (€/MWh)",
        color_title="",
        colors=[common.WITHOUT, common.BLUE, common.ORANGE],
        domain=dom,
        shade=shade,
        x_format="d",
        height=300,
    )
    common.show(chart, m)
    gap = (m["spread_route_a"] / m["spread_route_b"] - 1) * 100
    st.caption(
        f"At {gw_m:g} GW the spread of route A is {gap.min():+.0f} % to {gap.max():+.0f} % of route B's over "
        "the years. Route A revenue (table) is that of 1 MW taking the emulator's price as given: an "
        "assumption of scripts/16_uncertainty.py."
    )

# ---------------------------------------------------------------- conclusions in each variant
st.subheader("Each conclusion in each variant")
claims = common.table(f"{out}/robust_conclusions.csv")
by_variant = common.table(f"{out}/claims_by_variant.csv")
if claims is None or by_variant is None:
    st.info("Run scripts/16_uncertainty.py.")
else:
    pick = st.selectbox(
        "Conclusion",
        claims["claim"].astype(str),
        format_func=lambda k: f"{k}. " + claims.set_index(claims["claim"].astype(str)).loc[k, "text"],
    )
    v = by_variant[by_variant["claim"].astype(str) == pick].drop(columns=["claim"])
    st.dataframe(
        v,
        hide_index=True,
        width="stretch",
        column_config={
            "holds": st.column_config.CheckboxColumn("holds"),
            "evaluable": st.column_config.CheckboxColumn("evaluable"),
        },
    )

# ---------------------------------------------------------------- checks
st.subheader("Checks")
c1, c2 = st.columns(2)
with c1:
    st.markdown("**Numerical precision** (LP tranches twice finer)")
    precision = common.table(f"{out}/precision.csv")
    if precision is None:
        st.caption("No precision run found.")
    else:
        p = precision[
            [
                "year",
                "gw",
                "revenue_equilibrium_keur_mw_year_ref",
                "revenue_equilibrium_keur_mw_year_fine",
                "revenue_change_pct",
            ]
        ].rename(
            columns={
                "revenue_equilibrium_keur_mw_year_ref": "revenue, grid step",
                "gw": "GW",
                "revenue_equilibrium_keur_mw_year_fine": "revenue, finer step",
                "revenue_change_pct": "change (%)",
            }
        )
        st.dataframe(p, hide_index=True, width="stretch")
        st.caption("Revenue per MW in k€/MW/year.")
with c2:
    st.markdown(
        "**Back-test on 2026 test months** (public data): each method against the simulator on the curves"
    )
    val = common.table("reports/response/validation_end_to_end.csv")
    if val is None:
        st.caption("Run scripts/13_price_response.py.")
    else:
        sources = list(dict.fromkeys(val["source"]))
        palette = [common.WITHOUT, common.ORANGE, common.BLUE, common.AQUA]
        chart = common.lines(
            val,
            "gw",
            "revenue_keur_mw_year",
            "source",
            x_title="GW",
            y_title="k€/MW/year",
            color_title="Method",
            colors=palette[: len(sources)],
            domain=sources,
            height=260,
        )
        common.show(chart, val)
        st.caption(
            "simulator = the fleet on the real curves (truth of the model); price_taker = ignoring its own "
            "effect; lp_response = route B; emulator_gbm_delta = route A."
        )
