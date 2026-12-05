"""
Screen "Aujourd'hui / Today": will I run out of money?
=====================================================
For the owner of an SME, top to bottom:
  1. one big sentence: the risk and its date (or "all good for the next 4 weeks");
  2. what to do to avoid it, with the amounts, and a button to the actions;
  3. a simple chart: past, likely future, a zone "if things go wrong", the red safety line;
  4. the 6 things the agents watch, one line each.
No technical name on this screen. Every number comes from data.py (nothing typed by hand).
"""

import altair as alt
import pandas as pd
import streamlit as st

import data
import style
from labels import alert, day, money, t

cash = data.cash()
fc, hist = cash["forecast"], cash["history"]
level = data.risk_level(cash["days_to_breach"])
color = style.urgency_color(level)
actions = data.pending_actions()
breach = cash["breach_date"]

# ─── 1. The sentence ───────────────────────────────────────────────────────
if breach is not None:
    style.header(t("today_kicker"), "heart", color, t("risk_l1"),
                 f"{t('risk_l2', threshold=money(data.THRESHOLD))} {style.pill(day(breach), color)}", "")
else:
    style.header(t("today_kicker"), "heart", color, t("safe_l1"),
                 f"{t('safe_l2')} {style.pill(t('safe_pill'), style.GREEN)}", "")

# ─── 2. What to do, with the amounts (computed from the drafted actions) ──────
remind = actions[actions.action.str.startswith("Remind")]
block = actions[actions.action.str.startswith("Hold")]
other = actions.drop(remind.index.union(block.index))
parts = []
if len(remind):
    key = "remind_1" if len(remind) == 1 else "remind_n"
    parts.append(t(key, n=len(remind), amount=money(remind.amount_eur.sum())))
if len(block):
    parts.append(t("block_n", amount=money(block.amount_eur.sum())))
if len(other):
    parts.append(t("other_n", n=len(other), amount=money(other.amount_eur.sum())))
if parts:
    todo = ", ".join(parts[:-1]) + (f" {t('and')} " if len(parts) > 1 else "") + parts[-1]
    with st.container(border=True):
        left, right = st.columns([4, 1], vertical_alignment="center")
        left.markdown(f"<div style='font-size:1.1rem'><b>{t('to_avoid')}</b> {todo}.</div>", unsafe_allow_html=True)
        if right.button(t("see_actions"), type="primary", width="stretch"):
            st.switch_page("views/5_actions_traces.py")

# ─── 3. The chart, simplified ──────────────────────────────────────────────
PAST, LIKELY, BAD = t("past"), t("likely"), t("bad")
with st.container(border=True):
    st.markdown(f"**{t('chart_title')}**")
    lines = pd.concat([
        hist[["date", "balance"]].assign(series=PAST),
        fc[["date", "balance_central"]].rename(columns={"balance_central": "balance"}).assign(series=LIKELY),
    ])
    x = alt.X("date:T", title=None, axis=alt.Axis(format="%d/%m"))
    # Zone "if things go wrong": from the likely line down to the difficult scenario
    # The legend comes from the lines (full colours); the zone has a fixed pale orange
    zone = alt.Chart(fc).mark_area(color=style.tint(style.ORANGE, .4)).encode(
        x=x, y=alt.Y("balance_stress:Q", axis=style.y_axis("€")), y2="balance_central:Q",
        tooltip=[alt.Tooltip("date:T", format="%d/%m/%Y"), alt.Tooltip("balance_stress:Q", format=",.0f", title=BAD)])
    line = alt.Chart(lines).mark_line(strokeWidth=2.6).encode(
        x=x, y="balance:Q", color=alt.Color("series:N", title=None, scale=alt.Scale(
            domain=[PAST, LIKELY, BAD], range=[style.INK, style.BLUE, style.tint(style.ORANGE, .4)])),
        tooltip=[alt.Tooltip("date:T", format="%d/%m/%Y"), alt.Tooltip("balance:Q", format=",.0f")])
    safety = alt.Chart(pd.DataFrame({"y": [data.THRESHOLD], "t": [f"{t('safety_line')} {money(data.THRESHOLD)}"]}))
    rule = safety.mark_rule(color=style.RED_TEXT, strokeWidth=2).encode(y="y:Q")
    rule_txt = safety.mark_text(align="left", dx=4, dy=-8, color=style.RED_TEXT, fontWeight=700).encode(
        x=alt.value(0), y="y:Q", text="t:N")
    marks = [zone, rule, rule_txt, line]
    if breach is not None:
        point = fc.loc[fc.date == breach, ["date", "balance_stress"]]
        marks.append(alt.Chart(point).mark_point(color=style.RED_TEXT, size=320, filled=True, stroke="white",
                                                 strokeWidth=2).encode(x="date:T", y="balance_stress:Q"))
        marks.append(alt.Chart(point.assign(t=t("below_note", date=day(breach))))
                     .mark_text(dx=-12, dy=-18, align="right", fontWeight=700, fontSize=13, color=style.RED_TEXT)
                     .encode(x="date:T", y="balance_stress:Q", text="t:N"))
    st.altair_chart(style.chart(alt.layer(*marks), height=330), width="stretch", theme=None)
    style.source(t("chart_note", threshold=money(data.THRESHOLD)))
    with st.expander(t("see_figures")):
        st.dataframe(fc[["date", "balance_stress", "balance_central", "balance_favourable"]]
                     .round({"balance_stress": 0, "balance_central": 0, "balance_favourable": 0})
                     .rename(columns={"balance_stress": t("bad"), "balance_central": t("likely"),
                                      "balance_favourable": t("good")}),
                     hide_index=True, width="stretch")

# ─── 4. The 6 things watched, one line each ────────────────────────────────
with st.container(border=True):
    st.markdown(f"**{t('alerts_title')}**")
    order = {"red": 0, "orange": 1, "yellow": 1, "green": 2}      # the most urgent first
    for r in data.use_cases().sort_values("level", key=lambda s: s.map(order)).itertuples():
        st.markdown(f'<div class="rule">{style.severity_chip(r.level)}{style.category_chip(r.uc)}'
                    f'{alert(r.uc)}</div>', unsafe_allow_html=True)
