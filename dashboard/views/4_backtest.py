"""
Page "Test de précision / Accuracy test" (How it works): how far off was the model on periods
it never saw? Scoring: "Forecast quality".

Method (the agents' rolling backtest, src/evaluation.py): stand at a cut-off date in the past,
forecast the next 28 days without seeing them, compare with what really happened, and do the
same with a simple method (copy of the same weekday last week). N = cut-offs × series tests.
Data: the REAL results in ClickHouse (table backtests, latest result per cut-off and series);
demo values only when ClickHouse is unreachable, and the page says so.
The title, the tiles and the "what works less well" box are all computed: nothing is typed.
"""

import altair as alt
import pandas as pd
import streamlit as st

import data
import style
from labels import num, pct, t

real = data.real_backtests()
bt = real if real is not None else data.backtests()
# Demo rows name the series "Cash-in" / "Cash-out" / "Revenue": same keys as the real table
bt = bt.assign(variable=bt.variable.replace({"Cash-in": "cash_in", "Cash-out": "cash_out", "Revenue": "revenue"}))
bt = bt.assign(series=bt.variable.map(lambda v: t(f"var_{v}")), win=bt.wape_timestral < bt.wape_naive)

n, wins = len(bt), int(bt.win.sum())
n_cut, n_var = bt.cutoff.nunique(), bt.variable.nunique()
summary = bt.groupby(["variable", "series"], sort=False).agg(
    ts=("wape_timestral", "mean"), naive=("wape_naive", "mean"), cov=("coverage_q10_q90", "mean"),
    w=("win", "sum"), k=("win", "size")).reset_index()

style.header(t("acc_kicker"), "target", style.BLUE,
             t("acc_l1", model=style.word("Timestral", style.BLUE)),
             f"{t('acc_l2', wins=wins, n=n)} {style.pill(f'{wins}/{n}', style.BLUE)}",
             t("acc_caption", h=data.HORIZON, n_cut=n_cut, n_var=n_var, n=n, days=n * data.HORIZON))

cols = st.columns(len(summary))
for col, r in zip(cols, summary.itertuples()):
    with col:
        style.tile(r.series, "chart", style.BLUE, num(r.ts),
                   t("acc_tile", ts=num(r.ts), naive=num(r.naive), w=int(r.w), k=int(r.k), cov=pct(r.cov)))

st.write("")
with st.container(border=True):
    st.markdown(f"**{t('acc_chart', model='Timestral')}**")
    naive_name = t("naive")
    long = pd.concat([bt.assign(model="Timestral", wape=bt.wape_timestral),
                      bt.assign(model=naive_name, wape=bt.wape_naive)])
    chart = alt.Chart(long).mark_bar(cornerRadiusEnd=4).encode(
        x=alt.X("cutoff:O", title=None, axis=alt.Axis(labelExpr="timeFormat(datum.value, '%d/%m')")),
        xOffset="model:N", y=alt.Y("wape:Q", title="WAPE"),
        color=alt.Color("model:N", title=None, scale=alt.Scale(domain=["Timestral", naive_name],
                                                               range=[style.BLUE, style.tint(style.ORANGE, .45)])),
        column=alt.Column("series:N", title=None, sort=list(summary.series)),
        tooltip=["series:N", "model:N", alt.Tooltip("cutoff:T", format="%d/%m/%Y"), alt.Tooltip("wape:Q", format=".2f")])
    st.altair_chart(style.chart(chart, height=240), theme=None)
    st.markdown(f"<div style='color:{style.GREY};font-size:.9rem'>{t('naive_explained')}</div>",
                unsafe_allow_html=True)
    style.source(t("acc_source_real") if real is not None else t("acc_source_demo"))
    with st.expander(t("see_data")):
        st.dataframe(bt.drop(columns=["win", "series"]), hide_index=True, width="stretch")

# What works less well, computed: series where the model does not beat the simple method on
# average, and series whose range contains reality clearly less than 80 % of the time
notes = [t("honest_worse", what=r.series, ts=num(r.ts), naive=num(r.naive))
         for r in summary.itertuples() if r.ts >= r.naive]
notes += [t("honest_cov", what=r.series, cov=pct(r.cov)) for r in summary.itertuples() if r.cov < .75]
style.box(t("honest"), "<br>".join(notes) if notes else t("honest_none"), color=style.ORANGE, icon="info")
