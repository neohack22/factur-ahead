"""
Page "Forecasts": the SQL and the Timestral call behind each number (demo step 3).
Scoring: "Using ClickHouse at scale" (SQL does the heavy lifting, forecasts stored).
"""

import altair as alt
import streamlit as st

import data
import style

labels = {k: v[0] for k, v in data.SERIES.items()}
variable = st.selectbox("Series", list(labels), format_func=labels.get, key="series")
label, uc, _, _ = data.SERIES[variable]
df = data.forecast(variable)
fut = df[df.kind == "forecast"]
total_q50, total_q10, total_q90 = fut.q50.sum(), fut.q10.sum(), fut.q90.sum()

style.header(f"Forecasts · {uc}", "chart", style.BLUE,
             f"{style.word(label, style.BLUE)} over the next {data.HORIZON} days:",
             f"{style.eur(total_q50)} at the median {style.pill(f'{style.eur(total_q10)} to {style.eur(total_q90)}', style.BLUE)}",
             "Range q10-q90 from Timestral, zero-shot. Every forecast is stored in the ClickHouse table "
             "forecasts with its run, model size and date.")

with st.container(border=True):
    x = alt.X("date:T", title=None, axis=alt.Axis(format="%d %b"))
    band = alt.Chart(fut).mark_area(color=style.tint(style.BLUE, .2)).encode(x=x, y=alt.Y("q10:Q", title="€ per day"), y2="q90:Q")
    hist = alt.Chart(df[df.kind == "history"]).mark_line(color=style.INK, strokeWidth=1.6).encode(x=x, y="value:Q")
    med = alt.Chart(fut).mark_line(color=style.BLUE, strokeWidth=2.4).encode(
        x=x, y="q50:Q", tooltip=[alt.Tooltip("date:T", format="%d %b"), alt.Tooltip("q10:Q", format=",.0f"),
                                 alt.Tooltip("q50:Q", format=",.0f"), alt.Tooltip("q90:Q", format=",.0f")])
    st.altair_chart(style.chart(alt.layer(band, hist, med), height=300), width="stretch", theme=None)
    style.source("Black: history (SQL on ClickHouse). Blue: Timestral median. Shaded: q10-q90.")

c1, c2 = st.columns(2)
with c1, st.container(border=True):
    st.markdown("**1 · SQL run by the agent on ClickHouse**")
    st.code(data.SQL.get(uc, data.SQL["UC1"]), language="sql")
with c2, st.container(border=True):
    st.markdown("**2 · Timestral call on that history**")
    st.code(data.TIMESTRAL_CALL, language="python")
