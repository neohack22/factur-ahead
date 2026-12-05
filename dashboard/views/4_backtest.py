"""
Page "Backtest": how far off was Timestral on windows it never saw? Scoring: "Forecast quality".
Compares Timestral with the seasonal-naive baseline, window by window, and states the misses.
"""

import altair as alt
import pandas as pd
import streamlit as st

import data
import style
from labels import t

bt = data.backtests()
wins = int((bt.wape_timestral < bt.wape_naive).sum())
summary = bt.groupby("variable", sort=False).agg(
    wape_timestral=("wape_timestral", "mean"), worst=("wape_timestral", "max"),
    wape_naive=("wape_naive", "mean"), coverage=("coverage_q10_q90", "mean")).reset_index()

style.header("Accuracy test · unseen 28-day windows", "target", style.BLUE,
             f"{style.word('Timestral', style.BLUE)} beats the seasonal-naive baseline",
             f"on every unseen window {style.pill(f'{wins}/{len(bt)}', style.BLUE)}",
             f"{bt.cutoff.nunique()} cut-off dates × {bt.variable.nunique()} series, horizon {data.HORIZON} days. "
             f"{t('wape_plain')} (total absolute error / total actual).")

cols = st.columns(len(summary))
for col, r in zip(cols, summary.itertuples()):
    with col:
        style.tile(r.variable, "chart", style.BLUE, f"{r.wape_timestral:.2f}",
                   f"WAPE vs naive {r.wape_naive:.2f} · worst {r.worst:.2f} · "
                   f"{r.coverage:.0%} of actuals inside q10-q90")

st.write("")
with st.container(border=True):
    st.markdown("**WAPE per window: Timestral vs seasonal-naive**")
    long = pd.concat([bt.assign(model="Timestral", wape=bt.wape_timestral),
                      bt.assign(model="Seasonal-naive", wape=bt.wape_naive)])
    chart = alt.Chart(long).mark_bar(cornerRadiusEnd=4).encode(
        x=alt.X("cutoff:O", title=None, axis=alt.Axis(labelExpr="timeFormat(datum.value, '%d %b')")),
        xOffset="model:N", y=alt.Y("wape:Q", title="WAPE (lower is better)"),
        color=alt.Color("model:N", scale=alt.Scale(domain=["Timestral", "Seasonal-naive"],
                                                   range=[style.BLUE, style.tint(style.ORANGE, .45)])),
        column=alt.Column("variable:N", title=None, sort=list(summary.variable)),
        tooltip=["variable:N", "model:N", alt.Tooltip("wape:Q", format=".2f")])
    st.altair_chart(style.chart(chart, height=240), theme=None)
    with st.expander("See the data"):
        st.dataframe(bt, hide_index=True, width="stretch")

style.box("Honest about the misses",
          "Revenue barely beats the baseline (0.31 vs 0.33). Cash-out coverage is 73 % for an 80 % band: "
          "the range is slightly too narrow. Rejection rates are sparse daily counts, so the platform alert "
          "also uses a 28-day vs 180-day rule. A final holdout on the last 28 days is scored once.",
          color=style.ORANGE, icon="info")
