"""
Factur-Ahead dashboard: entry point
===================================
Launch from the dashboard/ folder:   cd dashboard ; streamlit run streamlit_app.py

Audience: the hackathon jury, then a CFO. The app follows the 3-minute demo the organisers
ask for: a question -> the orchestrator's plan -> the SQL and the Timestral call -> the
decision with its range -> the Langfuse trace of that exact run.

Role of this file: it is the SWITCH of the app (st.navigation), not a page.
  - it does once what all pages share: page config, style, sidebar (product, run shown);
  - it declares the pages of views/ with readable menu titles.
No number is computed here: data comes from data.py, the look from style.py.
Nothing here touches the agents' code or configuration (src/, .env at the repo root).
"""

from pathlib import Path

import streamlit as st

import data
import style
from labels import t

st.set_page_config(page_title="Factur-Ahead", page_icon=":material/receipt_long:", layout="wide")
style.apply_style()

VIEWS = Path(__file__).resolve().parent / "views"  # absolute: Streamlit Cloud runs from the repo root
# Two sections (P1.5): what the CFO uses first, then how it works (the jury / engineers view).
# (file, label key in labels.py, Material icon), in the order of the demo
SECTIONS = {
    "nav_cfo": [("1_health_check.py", "page_today", ":material/monitor_heart:"),
                ("3_forecasts.py", "page_forecast", ":material/show_chart:"),
                ("5_actions_traces.py", "page_approve", ":material/approval:")],
    "nav_how": [("2_agents.py", "page_agents", ":material/smart_toy:"),
                ("4_backtest.py", "page_accuracy", ":material/verified:")],
}
pages = {t(sec): [st.Page(VIEWS / f, title=t(k), icon=i, default=(f == "1_health_check.py")) for f, k, i in items]
         for sec, items in SECTIONS.items()}

with st.sidebar:
    style.brand()

navigation = st.navigation(pages)

with st.sidebar:
    # Latest REAL run when ClickHouse answers (same run as pages 2 and 5), demo run otherwise
    real = data.latest_real_run()
    if real:
        style.run_card({**real, "model": "Timestral-5M"}, is_demo=False, demo_screens=data.IS_DEMO)
    else:
        style.run_card(data.run(), data.IS_DEMO)

navigation.run()
