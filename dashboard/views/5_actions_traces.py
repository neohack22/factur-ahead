"""
Page "To approve" (For the CFO): a human approves each action; the run stays auditable in Langfuse.
Scoring: rule "nothing touches the real world unsupervised" + "Observability" (audit trail link).

What the CFO must get in seconds: how much money the pending actions protect, which one is urgent
(a suspected fraud always comes first), and one click to decide. Nothing is ever sent: a decision
is kept in st.session_state for the session only (demo).
Run cost, duration and evaluation scores live on "Agents at work" (How it works), not here.
"""

import streamlit as st

import data
import style
from labels import plain, t

actions = data.pending_actions()
# Urgency order (P1.4): a suspected fraud always comes first, then the most severe, then the biggest
actions = actions.assign(
    fraud=(actions.use_case == "UC3") | actions.action.str.startswith("Hold") | actions.why.str.contains("IBAN"),
    rank=actions.level.map({"red": 0, "orange": 1, "yellow": 2, "green": 3}))
actions = actions.sort_values(["fraud", "rank", "amount_eur"], ascending=[False, True, False])
DEBUG = str(data.setting("DEBUG", "")).lower() in ("1", "true", "yes")  # P1.1: settings help only in debug

st.session_state.setdefault("decisions", {})        # demo: decisions kept for the session only
decisions = st.session_state["decisions"]
pending = actions[~actions.action_id.isin(list(decisions))]


def decide(action_id: str, action: str, status: str):
    """Button callback (P2.7): record the decision, then confirm it with a toast. Nothing is sent.
    A callback runs before the rerun, so the title counter and the card update in the same click."""
    decisions[action_id] = status
    st.toast(t(f"toast_{status}", action=action), icon=":material/check_circle:" if status == "approved"
             else ":material/block:")


def preview_label(action: str) -> str:
    """Name of the draft by what it is (P2.8), instead of the internal "drafter" word."""
    a = action.lower()
    key = ("preview_remind" if "remind" in a else "preview_hold" if "hold" in a
           else "preview_reissue" if "re-issue" in a or "rejected" in a
           else "preview_deposit" if "deposit" in a else "preview_default")
    return t(key)


# ─── Title: money protected by the actions still waiting (computed) ────────────
if len(pending):
    line1 = (f"{style.word(t('actions_protect', n=len(pending), amount=''), style.VIOLET)}"
             f"{style.pill(style.eur(pending.amount_eur.sum()), style.VIOLET)}")
else:
    line1 = style.word(t("all_decided"), style.GREEN)
style.header("To approve · human in the loop", "user", style.VIOLET, line1, t("nothing_sent"),
             "Each action was drafted by the agents and checked by the critic. You decide, the app sends nothing.")

# ─── Audit trail: Langfuse link of the latest REAL run (a demo trace id would open nothing) ──
real = data.latest_real_run()
url = data.langfuse_url(real["trace_id"]) if real else None
if url:
    with st.container(border=True):
        left, right = st.columns([3, 2], vertical_alignment="center")
        left.markdown(f'**{t("audit_trail")}**<div class="tile-context">Run {real["run_id"]} · '
                      f'{real["created_at"]:%d %b %H:%M}</div>', unsafe_allow_html=True)
        right.link_button(t("open_langfuse"), url, type="primary", width="stretch")
elif DEBUG:  # settings help is for the team, never shown to the CFO or the jury
    st.info(t("langfuse_missing"))

st.markdown("**Actions drafted (sample screen)**")

# ─── One card per action, same format everywhere (P2.6) ────────────────────────
for r in actions.itertuples():
    status = decisions.get(r.action_id)
    faded = "opacity:.45;" if status else ""          # decided card: greyed out (P2.7)
    tags = (style.chip(t("fraud_first"), "#a32020", full=True) if r.fraud else style.severity_chip(r.level))
    with st.container(border=True):
        left, right = st.columns([5, 2], vertical_alignment="center")
        with left:
            st.markdown(f'<div style="{faded}">{tags}{style.category_chip(r.use_case)}'
                        f'<div style="font-weight:700;font-size:1.05rem;margin-top:6px">{r.action} · '
                        f'{style.eur(r.amount_eur)}</div>'
                        f'<div style="color:{style.GREY};margin-top:2px">{plain(r.why)}</div></div>',
                        unsafe_allow_html=True)
            with st.expander(preview_label(r.action)):
                st.write(r.draft)
        with right:
            if status:
                st.markdown(style.chip(t(status), style.GREEN if status == "approved" else style.GREY, full=True),
                            unsafe_allow_html=True)
            else:
                b1, b2 = st.columns(2, gap="small")  # side by side, no empty space between them
                b1.button(t("approve"), key=f"ok-{r.action_id}", type="primary", width="stretch",
                          on_click=decide, args=(r.action_id, r.action, "approved"))
                b2.button(t("reject"), key=f"no-{r.action_id}", width="stretch",
                          on_click=decide, args=(r.action_id, r.action, "rejected"))
