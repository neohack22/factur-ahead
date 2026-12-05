"""
Page "Cash forecast" (For the CFO): what comes in and goes out over the next 28 days, with a range.
Scoring: "Using ClickHouse at scale" (SQL does the heavy lifting, forecasts stored).

CFO wording (P3.11): low case / likely / high case on screen; q10 / q50 / q90 stay in the tooltips
and in the technical detail (SQL and Timestral call, in expanders).
"""

import altair as alt
import pandas as pd
import streamlit as st

import data
import style
from labels import t

# The selector is drawn UNDER the title (P3.13) but the title depends on it: read its value
# from session_state first (Streamlit reruns the page on every click, so it is always current).
CFO_SERIES = ["cash_in", "cash_out", "revenue"]
st.session_state.setdefault("series", CFO_SERIES[0])
variable = st.session_state.get("series") or CFO_SERIES[0]   # None if the user unselects: keep a value
label, uc, _, _ = data.SERIES[variable]
df = data.forecast(variable)
fut = df[df.kind == "forecast"]
total_q50, total_q10, total_q90 = fut.q50.sum(), fut.q10.sum(), fut.q90.sum()

style.header(f"Cash forecast · next {data.HORIZON} days", "chart", style.BLUE,
             f"{style.word(label, style.BLUE)} over the next {data.HORIZON} days:",
             f"{style.eur(total_q50)} likely {style.pill(f'{style.eur(total_q10)} to {style.eur(total_q90)}', style.BLUE)}",
             "From the low case to the high case, forecast by Timestral. Every forecast is stored in "
             "ClickHouse with its run, model and date.")

c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
c1.segmented_control(t("series"), CFO_SERIES, format_func=lambda v: data.SERIES[v][0], key="series")
weekly = c2.toggle(t("weekly"), key="weekly")


def by_week(frame: pd.DataFrame) -> pd.DataFrame:
    """Weekly totals in blocks of 7 days counted from today (history backwards, forecast forwards),
    so every block is a full week: a partial week would look like a fall in activity."""
    days = (frame.date - data.AS_OF).dt.days
    block = (days - 1) // 7 if frame.kind.iloc[0] == "forecast" else -((-days) // 7) - 1
    g = frame.assign(block=block).groupby("block")
    out = g.agg(date=("date", "max"), n=("date", "size"), value=("value", "sum"),
                q10=("q10", "sum"), q50=("q50", "sum"), q90=("q90", "sum")).reset_index()
    return out[out.n == 7].assign(kind=frame.kind.iloc[0])


hist_df, fut_df = df[df.kind == "history"], fut
if weekly:
    hist_df, fut_df = by_week(hist_df), by_week(fut)

with st.container(border=True):
    unit = "€ per week" if weekly else "€ per day"
    x = alt.X("date:T", title=None, axis=alt.Axis(format="%d %b"))
    tips = [alt.Tooltip("date:T", format="%d %b"), alt.Tooltip("q10:Q", format=",.0f", title="low case (q10)"),
            alt.Tooltip("q50:Q", format=",.0f", title="likely (q50)"),
            alt.Tooltip("q90:Q", format=",.0f", title="high case (q90)")]
    band = alt.Chart(fut_df).mark_area(color=style.tint(style.BLUE, .2)).encode(x=x, y=alt.Y("q10:Q", title=unit), y2="q90:Q")
    hist = alt.Chart(hist_df).mark_line(color=style.INK, strokeWidth=1.6).encode(
        x=x, y="value:Q", tooltip=[alt.Tooltip("date:T", format="%d %b"), alt.Tooltip("value:Q", format=",.0f")])
    med = alt.Chart(fut_df).mark_line(color=style.BLUE, strokeWidth=2.4).encode(x=x, y="q50:Q", tooltip=tips)
    st.altair_chart(style.chart(alt.layer(band, hist, med), height=300), width="stretch", theme=None)
    style.source("Black: history (SQL on ClickHouse). Blue: likely. Shaded: low case to high case."
                  + (" Weekly band = sum of the daily ranges, a wide approximation." if weekly else ""))

# P1.3: the SQL and the Timestral call sit in expanders (technical detail on demand), and a
# card is drawn only when its text exists: never an empty box.
sql, call = data.SQL.get(uc, data.SQL.get("UC1", "")), data.TIMESTRAL_CALL
if sql or call:
    with st.container(border=True):
        st.markdown(f"**{t('how_made')}**")
        if sql:
            with st.expander(f"1 · {t('sql_title')}"):
                st.code(sql, language="sql", wrap_lines=True)
        if call:
            with st.expander(f"2 · {t('timestral_title')}"):
                st.code(call, language="python", wrap_lines=True)
