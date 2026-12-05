"""
Screen "Mon argent à venir / My money to come": how much comes in and goes out?
==============================================================================
For the owner of an SME: the likely amount over the next 4 weeks, with the range from
"if things go wrong" to "if things go well", and a chart (past in black, likely in blue).
No technical name here: how the forecast is made (SQL, model call) is on "How it works".
"""

import altair as alt
import pandas as pd
import streamlit as st

import data
import style
from labels import money, t

# The selector is drawn UNDER the title but the title depends on it: read its value from
# session_state first (Streamlit reruns the page on every click, so it is always current).
SERIES = {"cash_in": "var_cash_in", "cash_out": "var_cash_out", "revenue": "var_revenue"}
st.session_state.setdefault("series", "cash_in")
variable = st.session_state.get("series") or "cash_in"   # None if the user unselects: keep a value
df = data.forecast(variable)
fut = df[df.kind == "forecast"]
likely, low, high = fut.q50.sum(), fut.q10.sum(), fut.q90.sum()

style.header(t("money_kicker"), "chart", style.BLUE,
             t("money_l1", what=style.word(t(SERIES[variable]), style.BLUE)),
             f"{t('money_l2', amount=money(likely))} {style.pill(t('range_pill', low=money(low), high=money(high)), style.BLUE)}",
             t("money_caption", low=money(low), high=money(high)))

c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
c1.segmented_control(" ", list(SERIES), format_func=lambda v: t(SERIES[v]), key="series",
                     label_visibility="collapsed")
weekly = c2.toggle(t("weekly"), key="weekly")


def by_week(frame: pd.DataFrame) -> pd.DataFrame:
    """Weekly totals in blocks of 7 days counted from today (past backwards, future forwards),
    so every block is a full week: a partial week would look like a fall in activity."""
    days = (frame.date - data.AS_OF).dt.days
    block = (days - 1) // 7 if frame.kind.iloc[0] == "forecast" else -((-days) // 7) - 1
    g = frame.assign(block=block).groupby("block")
    out = g.agg(date=("date", "max"), n=("date", "size"), value=("value", "sum"),
                q10=("q10", "sum"), q50=("q50", "sum"), q90=("q90", "sum")).reset_index()
    return out[out.n == 7].assign(kind=frame.kind.iloc[0])


past, future = df[df.kind == "history"], fut
if weekly:
    past, future = by_week(past), by_week(fut)

with st.container(border=True):
    x = alt.X("date:T", title=None, axis=alt.Axis(format="%d/%m"))
    tips = [alt.Tooltip("date:T", format="%d/%m"), alt.Tooltip("q10:Q", format=",.0f", title=t("bad")),
            alt.Tooltip("q50:Q", format=",.0f", title=t("likely")),
            alt.Tooltip("q90:Q", format=",.0f", title=t("good"))]
    band = alt.Chart(future).mark_area(color=style.tint(style.BLUE, .2)).encode(
        x=x, y=alt.Y("q10:Q", axis=style.y_axis(t("per_week") if weekly else t("per_day"))), y2="q90:Q")
    line_past = alt.Chart(past).mark_line(color=style.INK, strokeWidth=1.6).encode(
        x=x, y="value:Q", tooltip=[alt.Tooltip("date:T", format="%d/%m"), alt.Tooltip("value:Q", format=",.0f")])
    line_likely = alt.Chart(future).mark_line(color=style.BLUE, strokeWidth=2.4).encode(x=x, y="q50:Q", tooltip=tips)
    st.altair_chart(style.chart(alt.layer(band, line_past, line_likely), height=300), width="stretch", theme=None)
    style.source(t("money_note") + (t("weekly_note") if weekly else ""))
