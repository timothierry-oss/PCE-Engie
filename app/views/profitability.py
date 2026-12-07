"""Profitability: largest cost 1 MW can bear, your cost against it, build now or wait, average vs marginal."""

from __future__ import annotations

import altair as alt
import common
import numpy as np
import pandas as pd
import streamlit as st

from pce68 import dashboard as db
from pce68.economics import annualised_cost

cfg = common.config()
eco = cfg["economics"]
grid = eco.get("calculation_grid") or {}
df, _ = common.variants()
scenario = st.session_state["scenario"]
rows = db.select(df, scenario)
years = sorted(rows["year"].unique())
gws = sorted(rows["gw"].unique())
duration = db.level_label("duration_h", scenario["duration_h"])

st.title("Profitability")
st.markdown(
    "Without ENGIE's costs the question is turned around: **how much can 1 MW cost and still break "
    "even?** That is the present value of its revenues. Enter your own cost to compare."
)

# ---------------------------------------------------------------- inputs
rates = grid.get("discount_rates") or [0.07]
lives = grid.get("lifetimes_years") or [10]
c1, c2, c3 = st.columns(3)
with c1:
    st.markdown("**Calculation assumptions**")
    install_year = st.selectbox("Commissioning year", years, index=0)
    rate = (
        st.slider(
            "Real discount rate (%/year)",
            0.0,
            15.0,
            float(rates[len(rates) // 2]) * 100,
            0.5,
            help="Default: middle of config economics.calculation_grid, a calculation assumption.",
        )
        / 100
    )
    lifetime = st.slider("Lifetime (years)", 5, 25, int(lives[0]))
    degradation = (
        st.number_input(
            "Revenue lost per year of age (%)",
            0.0,
            10.0,
            float(grid.get("degradation_per_year") or 0.0) * 100,
            0.5,
        )
        / 100
    )
with c2:
    st.markdown(f"**Your cost, {duration} battery (optional)**")
    capex = st.number_input(
        "Capex (€/kW = k€/MW)",
        min_value=0.0,
        value=None,
        step=10.0,
        placeholder="e.g. from the literature review",
    )
    fixed_om = st.number_input(
        "Fixed O&M (€/kW/year)", min_value=0.0, value=None, step=1.0, placeholder="needed with the capex"
    )
    published = [
        p
        for p in eco.get("published_costs") or []
        if float(p.get("duration_h", 0)) == float(scenario["duration_h"])
    ]
    if published:
        st.caption(
            "Published costs (config economics.published_costs): "
            + "; ".join(
                f"{p['source']} {p.get('year', '')}: {p['capex_eur_kw']} €/kW + "
                f"{p['fixed_om_eur_kw_year']} €/kW/yr"
                for p in published
            )
        )
    else:
        st.caption(
            "No published cost in config `economics.published_costs` yet: nothing is filled by default."
        )
with c3:
    st.markdown("**After the forecast**")
    after = st.number_input(
        "Revenue after 2040 (€/MW/day, optional)",
        min_value=0.0,
        value=None,
        step=10.0,
        help="Empty: revenues stop at the end of the forecast and late commissioning years "
        "are undervalued (flagged 'truncated').",
    )
    st.caption(f"Fleet held constant at X GW over the whole life. Scenario `{db.scenario_name(scenario)}`.")

has_cost = capex is not None and fixed_om is not None
cost = db.total_cost(capex, fixed_om, rate, lifetime) if has_cost else None

# ---------------------------------------------------------------- max supportable cost by GW
st.subheader(f"Largest cost 1 MW commissioned in {install_year} can bear")
sup = db.supportable_by_gw(rows, install_year, rate, lifetime, degradation, after)
sb = db.supportable_band(df, scenario["duration_h"], install_year, rate, lifetime, degradation, after)
hl = pd.DataFrame({"value": [cost], "label": ["Your cost (capex + discounted O&M)"]}) if has_cost else None
data = sup.dropna(subset=["max_supportable_cost_keur_mw"])
chart = common.lines(
    data,
    "gw",
    "max_supportable_cost_keur_mw",
    x_title="GW installed in Spain (constant)",
    y_title="Max cost (k€/MW)",
    band_data=sb,
    hlines=hl,
    tooltip_format=",.0f",
)
cols = st.columns(3)
if not data.empty:
    small = data.iloc[0]
    cols[0].metric(
        f"At {small['gw']:g} GW", common.fmt(small["max_supportable_cost_keur_mw"], 0, "k€/MW"), border=True
    )
if has_cost:
    gw_be, status = db.break_even_fleet(sup, cost)
    cols[1].metric(
        "Your total cost",
        common.fmt(cost, 0, "k€/MW"),
        border=True,
        help="Capex + present value of the fixed O&M over the lifetime, at the rate above.",
    )
    text = {
        "crossing": f"{gw_be:.1f} GW",
        "above": f"> {max(gws):g} GW",
        "below": f"< {min(gws):g} GW",
        "not computed": "—",
    }[status]
    cols[2].metric(
        "Break-even fleet size",
        text,
        border=True,
        help="Installed GW beyond which a MW commissioned this year no longer covers your cost "
        "(average revenue: the threshold for a small investor such as ENGIE).",
    )
truncated = data["truncated"].any()
common.show(
    chart,
    sup.merge(
        sb.rename(
            columns={"min": "lowest variant", "max": "highest variant", "variants": "variants computed"}
        ),
        on="gw",
        how="left",
    ),
)
st.caption(
    (
        "Line: this scenario; band: lowest and highest of the variants of this duration that are computed at "
        "that size (count in the table: with B estimated, small fleets are not computed). "
        + ("**Truncated**: part of the life falls after 2040 and counts no revenue. " if truncated else "")
    )
    + "Day-ahead revenue only."
)

# ---------------------------------------------------------------- build now or wait
st.subheader("Build now or wait?")
ref_year = int(eco.get("npv_reference_year") or years[0])
gw_wait = st.select_slider(
    "GW installed (constant)",
    gws,
    value=10.0 if 10.0 in gws else gws[0],
    format_func=lambda g: f"{g:g} GW",
    key="gw_wait",
)
wait = db.build_now_or_wait(
    rows,
    gw_wait,
    years,
    rate,
    lifetime,
    degradation,
    ref_year,
    capex if has_cost else None,
    fixed_om if has_cost else None,
    after,
)
wait["complete life in the forecast"] = np.where(wait["years_covered"] >= lifetime, "yes", "no (truncated)")
value = "npv_ref_keur_mw" if has_cost else "max_supportable_cost_ref_keur_mw"
title = f"NPV, k€/MW in {ref_year}" if has_cost else f"Max cost, k€/MW in {ref_year}"
plot = wait.dropna(subset=[value])
bar = (
    alt.Chart(plot)
    .mark_bar(cornerRadiusEnd=4)
    .encode(
        x=alt.X("install_year:O", title="Commissioning year"),
        y=alt.Y(f"{value}:Q", title=title),
        color=alt.Color(
            "complete life in the forecast:N",
            title="Complete life in the forecast",
            legend=alt.Legend(orient="top"),
            scale=alt.Scale(domain=["yes", "no (truncated)"], range=[common.BLUE, "#b6d5f8"]),
        ),
        tooltip=[
            alt.Tooltip("install_year:O", title="Commissioning year"),
            alt.Tooltip(f"{value}:Q", title=title, format=",.0f"),
            alt.Tooltip("years_covered:Q", title="Years of life with a revenue"),
        ],
    )
    .properties(height=300)
)
common.show(bar, wait)
st.caption(
    "Values of different commissioning years are discounted to the same year so they can be compared. "
    + ("" if has_cost else "Enter a capex and a fixed O&M above to see the NPV instead. ")
    + "Light bars: revenues stop in 2040, so these years are undervalued."
)

# ---------------------------------------------------------------- average vs marginal
st.subheader("Average or marginal revenue?")
year_m = st.select_slider("Year", years, value=2030 if 2030 in years else years[0], key="year_marginal")
curves = db.revenue_curves(rows)
c = curves[curves["year"] == year_m].melt(
    id_vars=["year", "gw"], value_vars=["average", "marginal"], var_name="Revenue", value_name="keur"
)
c["Revenue"] = c["Revenue"].map(
    {"average": "Average: what each MW earns", "marginal": "Marginal: what one more MW adds to the fleet"}
)
lines_h = [{"value": 0.0, "label": "zero"}]
if has_cost:
    lines_h.append(
        {
            "value": annualised_cost(capex, fixed_om, rate, lifetime),
            "label": "Your annualised cost (k€/MW/year)",
        }
    )
domain = sorted(c["Revenue"].unique())
chart = common.lines(
    c,
    "gw",
    "keur",
    "Revenue",
    x_title="GW installed in Spain",
    y_title="k€/MW/year",
    color_title="Revenue",
    colors=[common.BLUE, common.ORANGE],
    domain=domain,
    hlines=pd.DataFrame(lines_h),
    zero=False,
)
common.show(chart, curves[curves["year"] == year_m])
st.caption(
    "An investor owning a small share of the fleet (ENGIE) looks at the **average** revenue. The "
    "**marginal** revenue nets out what a new MW takes from the batteries already there: once negative, "
    "adding batteries lowers what the whole fleet earns."
)
