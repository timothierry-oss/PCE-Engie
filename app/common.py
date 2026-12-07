"""Shared pieces of the results app: cached loaders, the scenario picker of the sidebar, chart helpers.

The data logic lives in pce68.dashboard (tested without Streamlit); this module only caches it and draws.
Colours: the categorical order and the blue sequential ramp of the reference palette of the dataviz guide
(validated for colour-vision deficiencies); one y-axis per chart, a table under every chart.
"""

from __future__ import annotations

from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from pce68 import dashboard as db

ROOT = Path(__file__).resolve().parents[1]

# Reference palette (dataviz guide): categorical slots in fixed order, and a blue ramp for magnitudes
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
DURATION_COLORS = {"2 h": BLUE, "4 h": ORANGE}
WITHOUT, WITH = "#8c8c8c", BLUE  # forecast without the added fleet (neutral grey) / with it
RAMP = [
    "#84b9f3",
    "#6aabf1",
    "#519ced",
    "#338ced",
    "#257de0",
    "#2370cd",
    "#1b64be",
    "#1757ac",
    "#0f4a96",
    "#0e3d7e",
]
GREY_BAND = "#9c9c9c"


def ramp(n: int) -> list[str]:
    """n colours of the blue ramp, light to dark (ordered magnitudes: GW, years)."""
    if n <= 1:
        return [RAMP[4]]
    idx = [round(i * (len(RAMP) - 1) / (n - 1)) for i in range(n)]
    return [RAMP[i] for i in idx]


# ---------------------------------------------------------------- cached loaders


@st.cache_data(show_spinner=False)
def config() -> dict:
    return db.load_config(ROOT)


@st.cache_data(show_spinner="Reading the 24 variants…")
def variants() -> tuple[pd.DataFrame, str]:
    return db.load_variants(ROOT, config())


@st.cache_data(show_spinner=False)
def coverage() -> pd.Series:
    return db.coverage(ROOT, config(), variants()[0])


@st.cache_data(show_spinner="Reading the hourly prices…")
def hourly(path: str) -> pd.DataFrame:
    return db.load_hourly(Path(path))


@st.cache_data(show_spinner="Reading the 2026 back-test…")
def panel(path: str) -> pd.DataFrame:
    return db.load_panel(Path(path))


@st.cache_data(show_spinner=False)
def table(relative: str) -> pd.DataFrame | None:
    """A CSV of the project (path relative to the root), or None if it does not exist yet."""
    path = ROOT / relative
    return pd.read_csv(path) if path.exists() else None


def output_dir() -> str:
    """Folder of the outputs of scripts/16_uncertainty.py, relative to the root."""
    return config()["uncertainty"]["output"]


def extrapolation() -> list[int]:
    return db.extrapolation_years(coverage(), float(config()["uncertainty"]["coverage_threshold_pct"]))


# ---------------------------------------------------------------- scenario picker (sidebar, shared by pages)


def scenario_picker() -> dict:
    """Radio buttons for the four factors in the sidebar; returns the chosen scenario {factor: level}."""
    df, _ = variants()
    lv = db.levels(df)
    central = config()["uncertainty"]["central"]
    st.sidebar.header("Scenario")
    scenario = {}
    for f in db.FACTORS:
        options = lv[f]
        default = central.get(f, options[0] if f != "duration_h" else 2.0)
        if f == "damping":
            default = float(default)
        index = options.index(default) if default in options else 0
        scenario[f] = st.sidebar.radio(
            db.FACTOR_LABELS[f],
            options,
            index=index,
            key=f"scenario_{f}",
            format_func=lambda v, f=f: db.level_label(f, v),
        )
    is_central = all(
        (float(scenario[f]) == float(v)) if f == "damping" else scenario[f] == v for f, v in central.items()
    )
    st.sidebar.caption(
        ("**Central case** for this duration." if is_central else "Sensitivity case.")
        + f"  \nVariant `{db.scenario_name(scenario)}`"
    )
    with st.sidebar.expander("What do these mean?"):
        st.markdown(
            "- **B**: batteries the ENGIE forecast may already contain. *None* is the working assumption; "
            "*estimated* is an upper bound from the forecast's evening deficit (an assumption).\n"
            "- **α**: share of the price effect computed on the OMIE curves that is kept. Below 100 %, "
            "existing flexibility (pumped hydro, hydro, curtailment) absorbs part of it. A sensitivity, "
            "not an estimate.\n"
            "- **Foresight**: the fleet plans with perfect knowledge of the month's prices, or day by day."
        )
    return scenario


def confidential_banner() -> None:
    st.caption(
        ":lock: Read from `data/` on this computer. Results derived from the ENGIE forecast are "
        "**confidential**: do not deploy this app online or share screenshots outside the team and ENGIE."
    )


# ---------------------------------------------------------------- charts


def shading(years: list[int], x_field: str = "year") -> alt.Chart | None:
    """Grey band over the years outside the training domain (coverage below the threshold)."""
    if not years:
        return None
    spans = pd.DataFrame(
        {
            "start": [min(years) - 0.5],
            "end": [max(years) + 0.5],
            "label": ["extrapolation (outside the training domain)"],
        }
    )
    return (
        alt.Chart(spans)
        .mark_rect(color=GREY_BAND, opacity=0.12)
        .encode(x=alt.X("start:Q"), x2="end:Q", tooltip=[alt.Tooltip("label:N", title="Shaded")])
    )


def lines(
    data: pd.DataFrame,
    x: str,
    y: str,
    color: str | None = None,
    *,
    x_title: str,
    y_title: str,
    color_title: str | None = None,
    colors: list[str] | None = None,
    domain: list | None = None,
    band_data: pd.DataFrame | None = None,
    band_color: str | None = None,
    shade: list[int] | None = None,
    x_format: str | None = None,
    zero: bool = True,
    height: int = 380,
    hlines: pd.DataFrame | None = None,
    tooltip_format: str = ",.1f",
    x_type: str = "Q",
    points: bool = True,
) -> alt.Chart:
    """Line chart with points, an optional min-max band (columns x, min, max), shaded years and horizontal
    reference lines (columns value, label). `x_type` "T" for timestamps. Hovering a point shows its values."""
    axis = alt.Axis(format=x_format, grid=False) if x_format else alt.Axis(grid=False)
    x_enc = alt.X(
        f"{x}:{x_type}",
        title=x_title,
        axis=axis,
        scale=alt.Scale(zero=False, nice=False) if x_type == "Q" else alt.Scale(),
    )
    x_tip = alt.Tooltip(
        f"{x}:{x_type}", title=x_title, format=("%a %d %b %Y %H:%M" if x_type == "T" else (x_format or ",g"))
    )
    y_enc = alt.Y(f"{y}:Q", title=y_title, scale=alt.Scale(zero=zero))
    layers = []
    if shade:
        s = shading(shade)
        if s is not None:
            layers.append(s)
    if band_data is not None and not band_data.empty:
        layers.append(
            alt.Chart(band_data)
            .mark_area(opacity=0.18, color=band_color or GREY_BAND)
            .encode(
                x=alt.X(f"{x}:{x_type}"),
                y=alt.Y("min:Q"),
                y2="max:Q",
                tooltip=[
                    x_tip,
                    alt.Tooltip("min:Q", title="Lowest variant", format=tooltip_format),
                    alt.Tooltip("max:Q", title="Highest variant", format=tooltip_format),
                ],
            )
        )
    base = alt.Chart(data)
    enc = {"x": x_enc, "y": y_enc}
    tips = [x_tip, alt.Tooltip(f"{y}:Q", title=y_title, format=tooltip_format)]
    if color:
        scale = alt.Scale(domain=domain, range=colors) if colors else alt.Scale()
        enc["color"] = alt.Color(
            f"{color}:N",
            title=(color_title or None) if color_title is not None else color,
            scale=scale,
            sort=domain,
            legend=alt.Legend(orient="top", labelLimit=400),
        )
        tips.insert(0, alt.Tooltip(f"{color}:N", title=color_title or color))
    else:
        enc["color"] = alt.value(BLUE)
    layers.append(base.mark_line(strokeWidth=2).encode(**enc))
    if points:
        layers.append(base.mark_point(filled=True, size=40).encode(**enc, tooltip=tips))
    else:  # many points (a day of quarter-hours): invisible but hoverable markers
        layers.append(base.mark_point(filled=True, size=60, opacity=0).encode(**enc, tooltip=tips))
    if hlines is not None and not hlines.empty:
        layers.append(
            alt.Chart(hlines)
            .mark_rule(strokeDash=[6, 4], strokeWidth=1.5, color="#dc3c3d")
            .encode(
                y="value:Q",
                tooltip=[alt.Tooltip("label:N", title=""), alt.Tooltip("value:Q", format=tooltip_format)],
            )
        )
    return alt.layer(*layers).properties(height=height)


def bars(
    data: pd.DataFrame,
    x: str,
    y: str,
    *,
    x_title: str,
    y_title: str,
    height: int = 260,
    x_type: str = "O",
    x_format: str | None = None,
) -> alt.Chart:
    """Bars of the fleet's net power: positive = charging (orange), negative = discharging (blue)."""
    d = data.assign(direction=["charging" if v > 0 else "discharging" for v in data[y]])
    return (
        alt.Chart(d)
        .mark_bar(cornerRadiusEnd=2)
        .encode(
            x=alt.X(
                f"{x}:{x_type}",
                title=x_title,
                axis=alt.Axis(labelAngle=0, **({"format": x_format} if x_format else {})),
            ),
            y=alt.Y(f"{y}:Q", title=y_title),
            color=alt.Color(
                "direction:N",
                title="Fleet",
                legend=alt.Legend(orient="top"),
                scale=alt.Scale(domain=["charging", "discharging"], range=[ORANGE, BLUE]),
            ),
            tooltip=[
                alt.Tooltip(f"{x}:{x_type}", title=x_title),
                alt.Tooltip(f"{y}:Q", title=y_title, format=",.0f"),
                alt.Tooltip("direction:N", title="Fleet"),
            ],
        )
        .properties(height=height)
    )


def show(chart: alt.Chart, data: pd.DataFrame | None = None, label: str = "Data") -> None:
    """Draw a chart full width, with its data in an expander (sortable, downloadable as CSV).

    Heights given to the charts include their legend and axes (Streamlit fits the whole chart to them)."""
    st.altair_chart(chart, width="stretch")
    if data is not None:
        with st.expander(label):
            st.dataframe(data, width="stretch", hide_index=True)


def fmt(x: float, digits: int = 1, unit: str = "") -> str:
    """Number for a metric: '12.3 k€/MW/year', or '—' when not computed."""
    if x is None or pd.isna(x):
        return "—"
    return f"{x:,.{digits}f}" + (f" {unit}" if unit else "")
