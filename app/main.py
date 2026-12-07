"""Results app of project 68: explore the scenarios, test profitability, see prices before/after, read the
uncertainty. Local only: it reads data/ on this computer (CONFIDENTIAL results, see pce68.dashboard).

    uv sync --all-groups                      # once: installs streamlit (dependency group "app")
    uv run streamlit run app/main.py          # opens http://localhost:8501 in the browser

The pages are in app/views/; the data logic in src/pce68/dashboard.py. Texts in English, like the deliverable.
"""

from __future__ import annotations

import sys
from pathlib import Path

try:
    import pce68  # noqa: F401
except ModuleNotFoundError:  # package not installed in the environment (see CLAUDE.md, known pitfalls)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import common
import streamlit as st

st.set_page_config(
    page_title="PCE 68 · Battery cannibalisation", page_icon=":material/battery_charging_full:", layout="wide"
)

try:
    common.variants()
except FileNotFoundError as error:
    st.title("No results found yet")
    st.error(str(error))
    st.stop()

pages = [
    st.Page("views/overview.py", title="Start here", icon=":material/home:", default=True),
    st.Page("views/scenarios.py", title="Scenarios", icon=":material/tune:"),
    st.Page("views/profitability.py", title="Profitability", icon=":material/euro:"),
    st.Page("views/prices.py", title="Prices before / after", icon=":material/show_chart:"),
    st.Page("views/uncertainty.py", title="Uncertainty & checks", icon=":material/rule:"),
]
page = st.navigation(pages)
st.session_state["scenario"] = common.scenario_picker()
page.run()
