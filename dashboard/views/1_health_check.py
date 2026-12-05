"""
Page "Health check": will cash fall below the safety threshold, and what do we do?

Demo steps 1 and 4 (question -> decision with its range). Scoring: "Decision and impact".
  - message title: when the stress scenario crosses the threshold, with the date in a pill;
  - four tiles: risk level, breach date, lowest balance, actions waiting for a human;
  - the balance chart: history, then the q10-q90 band of the 3 scenarios and the threshold;
  - the six use cases at a glance, then the decision in one sentence.
Every number is computed from data.py: nothing is typed by hand.
"""

import altair as alt
import pandas as pd
import streamlit as st

import data
import style
from labels import t

run = data.run()
cash = data.cash()
fc, hist = cash["forecast"], cash["history"]
level = data.risk_level(cash["days_to_breach"])
risk = style.RISK[level]
actions = data.pending_actions()

# ─── Message title (computed) ──────────────────────────────────────────────
if cash["breach_date"] is not None:
    line1 = f"Cash falls below the {style.word(style.eur(data.THRESHOLD), style.ORANGE)} threshold"
    line2 = (f"in {cash['days_to_breach']} days in the low case "
             f"{style.pill(cash['breach_date'].strftime('%d %b'), risk['text'])}")
else:
    line1 = f"Cash stays above the {style.word(style.eur(data.THRESHOLD), style.GREEN)} threshold"
    line2 = f"for the next {data.HORIZON} days, even in the low case {style.pill('no breach', style.GREEN)}"
central_min = fc.balance_central.min()
style.header(f"Health check · as of {run['as_of']:%d %b %Y}", "heart", risk["mark"], line1, line2,
             f"Question asked: “{run['question']}”. In the likely case the lowest balance is "
             f"{style.eur(central_min)}: the risk comes from late payments, not from the business.")

# ─── Decision first (P1.2): the CFO reads the risk, the money and the next step in seconds ───
uc1 = actions[actions.use_case == "UC1"]
gap = data.THRESHOLD - fc.balance_stress.min()
if cash["breach_date"] is not None:
    hook = t("hook_breach", threshold=style.eur(data.THRESHOLD), date=f"{cash['breach_date']:%d %b}")
else:
    hook = t("hook_safe", threshold=style.eur(data.THRESHOLD), days=data.HORIZON)
style.box(t("decision_title"),
          f"<b style='font-size:1.05rem'>{hook}.</b><br>"
          f"Remind customers {' and '.join(a.split()[-1] for a in uc1.action)} "
          f"(<b>{style.eur(uc1.amount_eur.sum())}</b> overdue) to cover the low case, "
          f"whose gap below the line peaks at <b>{style.eur(gap)}</b>. "
          f"In the likely case no cash action is needed: cash stays at {style.eur(central_min)} or more. "
          f"Hold the payment to supplier S22 (IBAN change) whatever happens.",
          color=risk["mark"], icon="bulb")
st.page_link("views/5_actions_traces.py", label=t("go_approve", n=len(actions)), icon=":material/approval:")
st.write("")

# ─── Four tiles ────────────────────────────────────────────────────────────
t1, t2, t3, t4 = st.columns(4)
with t1:
    style.tile("Risk level", "warning", risk["mark"], risk["label"], f"ladder: {risk['rule']}")
with t2:
    value = cash["breach_date"].strftime("%d %b") if cash["breach_date"] is not None else "None"
    style.tile("Breach date (low case)", "calendar", risk["mark"], value, t("low_explained"))
with t3:
    style.tile("Lowest balance (low case)", "wallet", style.ORANGE, style.eur(fc.balance_stress.min()),
               f"likely {style.eur(central_min)} · high case {style.eur(fc.balance_favourable.min())}")
with t4:
    style.tile("Actions to approve", "user", style.VIOLET, str(len(actions)),
               "nothing is sent automatically")

st.write("")

# Plain scenario names on the CFO screen (P3.11); technical names stay in the tooltips
LIKELY, LOW = t("likely"), t("low")

# ─── Balance chart: history + 3 scenarios ──────────────────────────────────
with st.container(border=True):
    st.markdown(f"**Cash balance: last 90 days and next {data.HORIZON} days (Timestral: low case, likely, high case)**")
    h = hist[["date", "balance"]].assign(series="History")
    band = fc[["date", "balance_stress", "balance_favourable"]]
    lines = pd.concat([
        h,
        fc[["date", "balance_central"]].rename(columns={"balance_central": "balance"}).assign(series=LIKELY),
        fc[["date", "balance_stress"]].rename(columns={"balance_stress": "balance"}).assign(series=LOW),
    ])
    lines["tech"] = lines.series.map({LIKELY: "q50 of cash-in and cash-out", LOW: "cash-in q10, cash-out q90"}).fillna("actual")
    colors = alt.Scale(domain=["History", LIKELY, LOW],
                       range=[style.INK, style.BLUE, style.ORANGE])
    x = alt.X("date:T", title=None, axis=alt.Axis(format="%d %b"))
    area = alt.Chart(band).mark_area(color=style.tint(style.BLUE, .18)).encode(
        x=x, y=alt.Y("balance_stress:Q", title="€"), y2="balance_favourable:Q")
    line = alt.Chart(lines).mark_line(strokeWidth=2.4).encode(
        x=x, y="balance:Q", color=alt.Color("series:N", scale=colors),
        strokeDash=alt.condition(alt.datum.series == LOW, alt.value([6, 4]), alt.value([1, 0])),
        tooltip=[alt.Tooltip("date:T", format="%d %b %Y"), "series:N", alt.Tooltip("balance:Q", format=",.0f"),
                 alt.Tooltip("tech:N", title="technical")])
    threshold = alt.Chart(pd.DataFrame({"y": [data.THRESHOLD]})).mark_rule(
        color=style.ORANGE_TEXT, strokeWidth=1.5).encode(y="y:Q")
    today = alt.Chart(pd.DataFrame({"x": [run["as_of"]]})).mark_rule(color=style.GHOST, strokeWidth=1.5).encode(x="x:T")
    labels = []
    if cash["breach_date"] is not None:
        point = fc.loc[fc.date == cash["breach_date"], ["date", "balance_stress"]]
        labels.append(alt.Chart(point).mark_point(color=style.ORANGE_TEXT, size=320, filled=True,
                                                  stroke="white", strokeWidth=2)
                      .encode(x="date:T", y="balance_stress:Q"))
        note = f"{cash['breach_date']:%d %b}: below the line, up to {style.eur(gap)} short"
        labels.append(alt.Chart(point.assign(t=note))
                      .mark_text(dx=-12, dy=-18, align="right", fontWeight=700, fontSize=13, color=style.ORANGE_TEXT)
                      .encode(x="date:T", y="balance_stress:Q", text="t:N"))
    st.altair_chart(style.chart(alt.layer(area, threshold, today, line, *labels), height=330),
                    width="stretch", theme=None)
    style.source(f"Shaded band: from the low case to the high case. "
                 f"Orange line: safety threshold {style.eur(data.THRESHOLD)}. Grey line: today.")
    with st.expander("See the data"):
        st.dataframe(fc[["date", "balance_stress", "balance_central", "balance_favourable"]].round({"balance_stress": 0, "balance_central": 0, "balance_favourable": 0}),
                     hide_index=True, width="stretch")

# ─── Six use cases at a glance ─────────────────────────────────────────────
with st.container(border=True):
    st.markdown("**The six specialist agents at a glance**")
    ucs = data.use_cases()
    cols = st.columns(3)
    for i, r in enumerate(ucs.itertuples()):
        with cols[i % 3]:
            # P2.9: severity (coloured) and category (neutral) are two separate badges
            st.markdown(f'<div class="step" style="border-bottom:none;padding:6px 0">'
                        f'<div>{style.severity_chip(r.level)}{style.category_chip(r.uc)}'
                        f'<div style="font-weight:600;margin-top:4px">{r.finding}</div>'
                        f'<div class="detail">{r.detail}</div></div></div>', unsafe_allow_html=True)
