"""Prices before / after: ENGIE forecast with and without the added fleet (route B); the 2026 back-test."""

from __future__ import annotations

import datetime as dt

import common
import numpy as np
import pandas as pd
import streamlit as st

from pce68 import dashboard as db

cfg = common.config()
scenario = st.session_state["scenario"]
SEASONS = {
    "DJF": "Winter (Dec-Feb)",
    "MAM": "Spring (Mar-May)",
    "JJA": "Summer (Jun-Aug)",
    "SON": "Autumn (Sep-Nov)",
}
MONTHS = {m: dt.date(2000, m, 1).strftime("%B") for m in range(1, 13)}

st.title("Prices before / after")
st.caption(
    "Grey: price without the added fleet. Blue: price with it. Bars: the fleet's net power "
    "(orange = charging, which raises the price; blue = discharging, which lowers it)."
)

tab_avg, tab_day, tab_2026 = st.tabs(
    ["Average day (forecast)", "One day (forecast)", "2026 back-test (real OMIE curves)"]
)


def price_and_power(profile: pd.DataFrame, x: str, x_title: str, x_type: str = "Q", points: bool = True):
    """Two stacked charts on the same x: prices (without / with) and the fleet's net power."""
    long = profile.melt(id_vars=[x], value_vars=["without", "with"], var_name="Series", value_name="price")
    long["Series"] = long["Series"].map({"without": "Without added fleet", "with": "With the fleet"})
    domain = ["Without added fleet", "With the fleet"]
    x_format = "%H:%M" if x_type == "T" else None
    chart = common.lines(
        long,
        x,
        "price",
        "Series",
        x_title=x_title,
        y_title="Price (€/MWh)",
        color_title="",
        colors=[common.WITHOUT, common.WITH],
        domain=domain,
        zero=False,
        height=380,
        x_type=x_type,
        points=points,
        x_format=x_format,
    )
    common.show(chart)
    common.show(
        common.bars(
            profile,
            x,
            "net_mw",
            x_title=x_title,
            y_title="Fleet net power (MW)",
            x_type="O" if x_type == "Q" else x_type,
            x_format=x_format,
        ),
        profile,
    )


def spread_metrics(hourly: pd.DataFrame, price: str) -> None:
    """Mean price and mean daily 2 h spread, without and with the fleet, over the selected days."""
    d = hourly[np.isfinite(hourly[price])]
    by_day = d.groupby("date")
    s0 = by_day["p_engie"].apply(db.daily_spread).mean()
    s1 = by_day[price].apply(db.daily_spread).mean()
    c = st.columns(4)
    c[0].metric("Mean price without (€/MWh)", common.fmt(d["p_engie"].mean(), 1), border=True)
    c[1].metric("Mean price with (€/MWh)", common.fmt(d[price].mean(), 1), border=True)
    c[2].metric(
        "2 h spread without (€/MWh)",
        common.fmt(s0, 1),
        border=True,
        help="Mean of the 2 dearest hours minus mean of the 2 cheapest, averaged over the days.",
    )
    c[3].metric(
        "2 h spread with (€/MWh)",
        common.fmt(s1, 1),
        delta=f"{(s1 / s0 - 1):+.0%}" if s0 else None,
        delta_color="off",
        border=True,
    )


path = db.hourly_path(common.ROOT, cfg, scenario)
hourly = common.hourly(str(path)) if path.exists() else None

with tab_avg:
    if hourly is None:
        st.info(
            f"`{path.relative_to(common.ROOT)}` not found: run this variant of scripts/14_lp_forecast.py."
        )
    else:
        fleets = db.fleets_in(hourly)
        c1, c2, c3 = st.columns(3)
        year = c1.selectbox("Year", sorted(hourly["year"].unique()), key="avg_year")
        period = c2.selectbox(
            "Period",
            ["Whole year", *SEASONS, *MONTHS],
            key="avg_period",
            format_func=lambda p: SEASONS.get(p, MONTHS.get(p, p)),
        )
        gw = c3.select_slider(
            "GW installed",
            fleets,
            value=10.0 if 10.0 in fleets else fleets[-1],
            format_func=lambda g: f"{g:g} GW",
            key="avg_gw",
        )
        sel = hourly[hourly["year"] == year]
        if period in SEASONS:
            sel = sel[sel["season"] == period]
        elif period in MONTHS:
            sel = sel[sel["month"] == period]
        price, _ = db.price_columns(gw)
        if sel[price].notna().sum() == 0:
            st.warning(
                "This fleet is not computed in this scenario that year (not larger than the batteries "
                "assumed already in the forecast)."
            )
        else:
            spread_metrics(sel, price)
            profile = db.mean_profile(sel, gw)
            price_and_power(profile, "hour", "Hour of the day (Madrid time)")
            st.caption(
                f"Mean over {sel['date'].nunique()} days. The fleet charges in the solar trough and "
                "discharges in the evening peak: the trough rises, the peak falls, the spread it lives on "
                "shrinks. Scenario `" + db.scenario_name(scenario) + "`, route B."
            )

with tab_day:
    if hourly is None:
        st.info("No hourly forecast for this scenario.")
    else:
        fleets = db.fleets_in(hourly)
        dates = hourly["date"]
        c1, c2 = st.columns(2)
        first, last = dates.min(), dates.max()
        default = dt.date(first.year + 3, 5, 15) if dt.date(first.year + 3, 5, 15) <= last else first
        day = c1.date_input("Day", value=default, min_value=first, max_value=last, key="day_date")
        gw = c2.select_slider(
            "GW installed",
            fleets,
            value=10.0 if 10.0 in fleets else fleets[-1],
            format_func=lambda g: f"{g:g} GW",
            key="day_gw",
        )
        profile = db.day_profile(hourly, day, gw)
        if profile["with"].isna().all():
            st.warning("This fleet is not computed in this scenario on that day.")
        else:
            c = st.columns(2)
            s0, s1 = db.daily_spread(profile["without"]), db.daily_spread(profile["with"])
            c[0].metric("2 h spread without (€/MWh)", common.fmt(s0, 1), border=True)
            c[1].metric(
                "2 h spread with (€/MWh)",
                common.fmt(s1, 1),
                border=True,
                delta=f"{(s1 / s0 - 1):+.0%}" if s0 else None,
                delta_color="off",
            )
            price_and_power(profile, "local_time", "Madrid time", x_type="T")

with tab_2026:
    st.markdown(
        "The same fleet simulated on the **real OMIE supply and demand curves** of 2026: the reference "
        "the price response was learned from. Public data (no ENGIE forecast)."
    )
    paths = db.panel_paths(common.ROOT)
    if not paths:
        st.info("No grid panel found: run scripts/08_simulate_grid.py.")
    else:
        names = {p.name: p for p in paths}
        c1, c2, c3 = st.columns(3)
        name = c1.selectbox("Simulated period", list(names), key="panel_file")
        panel = common.panel(str(names[name]))
        days = sorted(str(d) for d in panel["day"].unique())
        fleets = sorted(panel["gw"].unique())
        spring = [i for i, d in enumerate(days) if d.endswith("-05-15")]  # a sunny day by default
        day = c2.selectbox("Day", days, index=spring[0] if spring else len(days) // 2, key="panel_day")
        gw = c3.select_slider(
            "GW installed",
            fleets,
            value=10.0 if 10.0 in fleets else fleets[-1],
            format_func=lambda g: f"{g:g} GW",
            key="panel_gw",
        )
        profile = db.panel_day(panel, day, gw)
        price_and_power(profile, "local_time", "Madrid time", x_type="T", points=False)
        summary = sorted((common.ROOT / "reports" / "grid").glob("summary_gw_2*.csv"), reverse=True)
        if summary:
            s = pd.read_csv(summary[0])
            s = s[s["gw"] > 0]
            st.markdown(f"**Revenue per MW against the fleet size on real prices** (`{summary[0].name}`)")
            chart = common.lines(
                s,
                "gw",
                "revenue_keur_mw_year",
                x_title="GW installed in Spain",
                y_title="Revenue per MW (k€/MW/year)",
                height=280,
            )
            common.show(chart, s)
