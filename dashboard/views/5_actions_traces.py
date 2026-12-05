"""
Screen "À valider / To approve": what should I do?
=================================================
For the owner of an SME: the actions the agents propose, the most urgent first (a suspicious
payment always on top), each with what is proposed, why in one sentence, the amount, the message
to read, and two buttons side by side. Nothing is ever sent: a decision is kept in
st.session_state for the session only (demo). The audit trail (Langfuse) is on "How it works".
"""

import streamlit as st

import data
import style
from labels import action_text, money, t

actions = data.pending_actions()
# Most urgent first: a suspicious payment always on top, then by urgency, then the biggest amount
actions = actions.assign(
    fraud=(actions.use_case == "UC3") | actions.action.str.startswith("Hold") | actions.why.str.contains("IBAN"),
    rank=actions.level.map({"red": 0, "orange": 1, "yellow": 1, "green": 2}))
actions = actions.sort_values(["fraud", "rank", "amount_eur"], ascending=[False, True, False])

st.session_state.setdefault("decisions", {})        # demo: decisions kept for the session only
decisions = st.session_state["decisions"]
pending = actions[~actions.action_id.isin(list(decisions))]


def decide(action_id: str, title: str, status: str):
    """Button callback: record the decision and confirm it with a toast. Nothing is sent.
    A callback runs before the rerun, so the counter and the card update in the same click."""
    decisions[action_id] = status
    st.toast(t(f"toast_{status}", action=title),
             icon=":material/check_circle:" if status == "approved" else ":material/block:")


# ─── Title: how many actions, how much money at stake (computed) ─────────────
if len(pending):
    first = t("approve_1") if len(pending) == 1 else t("approve_l1", n=len(pending))
    style.header(t("approve_kicker"), "user", style.INK,
                 f"{first} {style.pill(t('at_stake', amount=money(pending.amount_eur.sum())), style.INK)}",
                 t("approve_l2"), t("approve_caption"))
else:
    style.header(t("approve_kicker"), "user", style.INK, t("none_left"), t("none_left_l2"), "")

# ─── One card per action, same format everywhere ───────────────────────────────
for r in actions.itertuples():
    title, why, message = action_text(r.action_id, r.amount_eur)
    status = decisions.get(r.action_id)
    faded = "opacity:.45;" if status else ""          # decided card: greyed out
    level = "red" if r.fraud else r.level
    tag = (style.chip(t("fraud_first"), style.RED_TEXT, full=True) if r.fraud else style.severity_chip(level))
    with st.container(border=True):
        left, right = st.columns([5, 2], vertical_alignment="center")
        with left:
            st.markdown(f'<div style="{faded}">{tag}{style.category_chip(r.use_case)}'
                        f'<div style="font-weight:700;font-size:1.1rem;margin-top:6px">{title} · '
                        f'{money(r.amount_eur)}</div>'
                        f'<div style="color:{style.GREY};margin-top:2px">{why}</div></div>',
                        unsafe_allow_html=True)
            with st.expander(t("see_message")):
                st.write(message)
        with right:
            if status:
                st.markdown(style.chip(t(status), style.GREY, full=True), unsafe_allow_html=True)
            else:
                b1, b2 = st.columns(2, gap="small")  # side by side, no empty space between them
                b1.button(t("approve"), key=f"ok-{r.action_id}", type="primary", width="stretch",
                          on_click=decide, args=(r.action_id, title, "approved"))
                b2.button(t("reject"), key=f"no-{r.action_id}", width="stretch",
                          on_click=decide, args=(r.action_id, title, "rejected"))
