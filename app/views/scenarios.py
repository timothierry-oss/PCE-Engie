"""Scenarios: any metric of the annual summaries against the fleet size or the year; two scenarios."""

from __future__ import annotations

import common
import pandas as pd
import streamlit as st

from pce68 import dashboard as db
from pce68.uncertainty import FACTORS

cfg = common.config()
df, _ = common.variants()
scenario = st.session_state["scenario"]
rows = db.select(df, scenario)
years = sorted(rows["year"].unique())
gws = sorted(rows["gw"].unique())
shade = common.extrapolation()

st.title("Scenarios")
st.caption(
    f"Scenario `{db.scenario_name(scenario)}` (sidebar). Grey band on a chart = the same quantity in the "
    "lowest and highest of the variants of this duration. Grey shading over years = extrapolation."
)

metric = st.selectbox(
    "Quantity", list(db.METRICS), format_func=lambda c: f"{db.METRICS[c][0]} ({db.METRICS[c][1]})"
)
label, unit = db.METRICS[metric]
y_title = unit  # the quantity is named in the selector above
rng = db.band(df, metric, scenario["duration_h"])

tab_gw, tab_year, tab_compare, tab_table = st.tabs(
    ["By fleet size", "Over time", "Compare two scenarios", "Table"]
)

with tab_gw:
    default = [y for y in (2027, 2030, 2035, 2040) if y in years]
    chosen = st.multiselect("Years", years, default=default, key="years_gw")
    data = rows[rows["year"].isin(chosen)][["year", "gw", metric]].dropna()
    data["Year"] = data["year"].astype(str)
    band_data = None
    if len(chosen) == 1:
        band_data = rng[rng["year"] == chosen[0]].rename(columns={"gw": "gw"})
    domain = [str(y) for y in sorted(chosen)]
    chart = common.lines(
        data,
        "gw",
        metric,
        "Year",
        x_title="GW installed in Spain",
        y_title=y_title,
        color_title="Year",
        colors=common.ramp(len(domain)),
        domain=domain,
        band_data=band_data,
        zero=metric not in ("price_lp",),
    )
    common.show(chart, data.drop(columns="Year"))
    st.caption("Pick a single year to see the band over the variants.")

with tab_year:
    default = [g for g in (1.0, 5.0, 10.0, 17.0) if g in gws]
    chosen = st.multiselect(
        "GW installed", gws, default=default, key="gw_year", format_func=lambda g: f"{g:g} GW"
    )
    data = rows[rows["gw"].isin(chosen)][["year", "gw", metric]].dropna()
    data["Fleet"] = data["gw"].map(lambda g: f"{g:g} GW")
    domain = [f"{g:g} GW" for g in sorted(chosen)]
    band_data = rng[rng["gw"] == chosen[0]] if len(chosen) == 1 else None
    chart = common.lines(
        data,
        "year",
        metric,
        "Fleet",
        x_title="Year",
        y_title=y_title,
        color_title="Fleet",
        colors=common.ramp(len(domain)),
        domain=domain,
        band_data=band_data,
        shade=shade,
        x_format="d",
        zero=metric not in ("price_lp",),
    )
    common.show(chart, data.drop(columns="Fleet"))
    st.caption("Pick a single fleet size to see the band over the variants.")

with tab_compare:
    st.markdown("Second scenario (the first is the sidebar's):")
    lv = db.levels(df)
    cols = st.columns(len(FACTORS))
    other = {}
    for col, f in zip(cols, FACTORS, strict=True):
        options = lv[f]
        index = options.index(scenario[f]) if scenario[f] in options else 0
        if f == "damping" and len(options) > 1:  # by default, change the factor that matters most
            index = len(options) - 1
        other[f] = col.selectbox(
            db.FACTOR_LABELS[f],
            options,
            index=index,
            key=f"cmp_{f}",
            format_func=lambda v, f=f: db.level_label(f, v),
        )
    gw = st.select_slider(
        "GW installed",
        gws,
        value=10.0 if 10.0 in gws else gws[-1],
        key="cmp_gw",
        format_func=lambda g: f"{g:g} GW",
    )
    names = {"A": db.scenario_label(scenario), "B": db.scenario_label(other)}
    both = pd.concat(
        [
            db.select(df, scenario).assign(Scenario=f"1 · {names['A']}"),
            db.select(df, other).assign(Scenario=f"2 · {names['B']}"),
        ]
    )
    data = both[both["gw"] == gw][["Scenario", "year", metric]].dropna()
    domain = sorted(data["Scenario"].unique())
    chart = common.lines(
        data,
        "year",
        metric,
        "Scenario",
        x_title="Year",
        y_title=y_title,
        color_title="Scenario",
        colors=[common.BLUE, common.ORANGE][: len(domain)],
        domain=domain,
        shade=shade,
        x_format="d",
        zero=metric not in ("price_lp",),
    )
    wide = data.pivot(index="year", columns="Scenario", values=metric).reset_index()
    if len(domain) == 2:
        wide["difference (2 − 1)"] = wide[domain[1]] - wide[domain[0]]
    common.show(chart, wide)
    if names["A"] == names["B"]:
        st.info("Both scenarios are the same: change a factor above.")

with tab_table:
    pivot = rows.pivot_table(index="year", columns="gw", values=metric)
    pivot.columns = [f"{g:g} GW" for g in pivot.columns]
    st.dataframe(pivot.round(2), width="stretch")
    st.caption(
        f"{label} ({unit}). Empty cell = not computed (fleet not larger than the batteries assumed "
        "already in "
        "the forecast). Download with the icon at the top right of the table."
    )
