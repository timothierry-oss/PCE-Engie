"""Start page: the question, the headline figures of the chosen scenario, the conclusions, the data status."""

from __future__ import annotations

import common
import numpy as np
import pandas as pd
import streamlit as st

from pce68 import dashboard as db
from pce68.uncertainty import REVENUE, is_central, window_mean

cfg = common.config()
df, source = common.variants()
scenario = st.session_state["scenario"]
window = [int(y) for y in cfg["uncertainty"]["window"]]
span = f"{window[0]}-{window[1]}"

st.title("Battery cannibalisation in the Spanish day-ahead market")
st.markdown(
    "How much does **one MW of battery** earn from day-ahead arbitrage when **X GW** are installed in Spain, "
    "on ENGIE's 2027-2040 price forecast? Each battery added flattens the price spread it lives on: the more "
    "batteries, the less each one earns. Pick a scenario in the sidebar; every page follows it."
)
common.confidential_banner()

# ---------------------------------------------------------------- headline figures
w = window_mean(df, window)
mine = w[is_central(w, scenario)].set_index("gw")[REVENUE]
same_duration = w[w["duration_h"] == float(scenario["duration_h"])]
spread = same_duration.groupby("gw")[REVENUE].agg(["min", "max"])

st.subheader(
    f"Revenue per MW (k€/MW/year), mean {span} — {db.level_label('duration_h', scenario['duration_h'])} "
    "battery"
)
shown = [g for g in (1.0, 5.0, 10.0, 17.0) if g in mine.index]
cols = st.columns(len(shown) + 1)
for col, gw in zip(cols, shown, strict=False):
    lo, hi = spread.loc[gw, "min"], spread.loc[gw, "max"]
    col.metric(
        f"{gw:g} GW installed",
        common.fmt(mine[gw], 1),
        help=f"Range over the {int(same_duration['name'].nunique())} variants of this duration: "
        f"{common.fmt(lo)} to {common.fmt(hi)} k€/MW/year. '—' = not computed in this scenario "
        "(fleet smaller than the batteries assumed already in the forecast).",
        border=True,
    )
finite = mine.dropna()
if len(finite) >= 2:
    first, last = finite.index.min(), finite.index.max()
    drop = 1 - finite[last] / finite[first]
    cols[-1].metric(
        f"{first:g} → {last:g} GW",
        f"−{drop:.0%}",
        border=True,
        help="Loss of revenue per MW when the fleet grows, in this scenario.",
    )
st.caption(
    f"Revenue per MW **added** to the forecast, at equilibrium (the fleet sees its own effect on the "
    f"price), mean of {span}. Hover a figure for the range over all variants. Scenario "
    f"`{db.scenario_name(scenario)}`."
)

# ---------------------------------------------------------------- what holds everywhere
st.subheader("Conclusions checked in every variant")
claims = common.table(f"{common.output_dir()}/robust_conclusions.csv")
if claims is None:
    st.info("Run `scripts/16_uncertainty.py` to check the candidate conclusions in every variant.")
else:
    for _, c in claims.iterrows():
        robust = str(c["status"]).startswith("robust")
        icon = ":material/check_circle:" if robust else ":material/help:"
        tag = "**Robust**" if robust else db.readable_status(str(c["status"]))
        rng = ""
        if np.isfinite(c.get("value_min", np.nan)):
            rng = f" Range {c['value_min']:.1f} to {c['value_max']:.1f}."
        st.markdown(
            f"{icon} {c['text']}  \n<small>{tag}. True in {int(c['true'])} of {int(c['evaluable'])} "
            f"variants where it can be evaluated ({int(c['variants'])} in all).{rng}</small>",
            unsafe_allow_html=True,
        )
    st.caption(
        "Thresholds such as '50 %' are choices of wording (config uncertainty.claims), not results. "
        "'Robust' = evaluable and true in every variant."
    )

# ---------------------------------------------------------------- how it is computed
st.subheader("How the figures are made")
st.markdown(
    "1. **Learn how the price reacts** to a fleet charging or discharging *d* MW, from OMIE's real "
    "supply and "
    f"demand curves ({cfg['response']['start']} to {cfg['response']['end']}).\n"
    "2. **Plan the fleet** on ENGIE's hourly forecast (linear programme): it charges when prices are low and "
    "discharges when they are high, knowing that it moves them. This is the **reference chain (route B)**.\n"
    "3. **Cross-check** with a statistical emulator that learned the final price change directly "
    "(**route A**). "
    "How far the two agree is shown on the page *Uncertainty & checks*.\n"
    "4. **Profitability**: the present value of a MW's revenues is the largest cost it can bear and "
    "still break "
    "even. ENGIE compares it with its own costs (page *Profitability*)."
)
with st.expander("Limits to keep in mind"):
    st.markdown(
        "- Day-ahead arbitrage only: no balancing (aFRR), no capacity market, no intraday.\n"
        "- Perfect foresight (a ceiling on revenue); no battery degradation unless entered.\n"
        "- Interconnection flows fixed; existing flexibility (pumped hydro, hydro, curtailment) does "
        "not react "
        "unless α < 100 %.\n"
        "- ENGIE's forecast is assumed to hold no batteries (scenario B = none): an open question to ENGIE.\n"
        "- Years where most hours fall outside the conditions seen in training are shaded "
        "*extrapolation* on the "
        "charts (see *Data status* below)."
    )

# ---------------------------------------------------------------- data status
with st.expander("Data status"):
    info = db.run_info(common.ROOT, cfg)
    cov = common.coverage()
    fleets = ", ".join(f"{g:g}" for g in sorted(df["gw"].unique()))
    st.markdown(
        f"- Results read from `{source}`: **{df['name'].nunique()} variants**, years "
        f"{df['year'].min()}-{df['year'].max()}, fleets {fleets} GW."
    )
    if not info.empty:
        st.markdown(
            f"- Runs finished between {info['finished'].min()} and {info['finished'].max()}, code commit(s) "
            f"{', '.join(sorted(info['commit'].dropna().unique()))}."
        )
    extra = common.extrapolation()
    if extra:
        st.markdown(
            f"- Years shaded *extrapolation* (fewer than {cfg['uncertainty']['coverage_threshold_pct']} % "
            f"of the hours inside the training domain): {min(extra)}-{max(extra)}."
        )
    if not cov.empty:
        st.dataframe(
            pd.DataFrame({"year": cov.index, "hours inside the training domain (%)": cov.values}),
            hide_index=True,
        )
