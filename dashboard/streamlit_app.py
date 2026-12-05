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

st.set_page_config(page_title="Factur-Ahead", page_icon=":material/receipt_long:", layout="wide")
style.apply_style()

VIEWS = Path(__file__).resolve().parent / "views"  # absolute: Streamlit Cloud runs from the repo root
# (file, menu title, Material icon) in the order of the demo
PAGES = [
    ("1_health_check.py", "Health check", ":material/monitor_heart:"),
    ("2_agents.py", "Agents at work", ":material/smart_toy:"),
    ("3_forecasts.py", "Forecasts", ":material/show_chart:"),
    ("4_backtest.py", "Backtest", ":material/verified:"),
    ("5_actions_traces.py", "Actions & traces", ":material/approval:"),
]
pages = [st.Page(VIEWS / f, title=t, icon=i, default=(k == 0)) for k, (f, t, i) in enumerate(PAGES)]

with st.sidebar:
    style.brand()

navigation = st.navigation(pages)

with st.sidebar:
    # Latest REAL run when ClickHouse answers (same run as pages 2 and 5), demo run otherwise
    real = data.latest_real_run()
    if real:
        style.run_card({**real, "model": "Timestral-5M"}, is_demo=False)
    else:
        style.run_card(data.run(), data.IS_DEMO)

navigation.run()
