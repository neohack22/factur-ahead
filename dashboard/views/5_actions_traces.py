"""
Page "Actions & traces": a human approves each action, and the run is traced in Langfuse
(demo step 5). Scoring: "Observability and evaluation" + rule "nothing touches the real world
unsupervised". Langfuse stays the source of truth: this page only links to the exact trace.
"""

import streamlit as st

import data
import style

run = data.latest_real_run() or data.run()   # real run figures (cost, time) when ClickHouse answers
actions = data.pending_actions()
st.session_state.setdefault("decisions", {})        # demo: decisions kept for the session only
decisions = st.session_state["decisions"]
pending = [a for a in actions.action_id if a not in decisions]

style.header("Actions & traces · human in the loop", "user", style.VIOLET,
             f"{style.word(f'{len(pending)} actions', style.VIOLET)} wait for your approval,",
             f"nothing is sent automatically {style.pill(f'${run['cost_usd']:.2f} per run', style.BLUE)}",
             f"Run {run['run_id']}: {run['latency_s']:.0f} s, {run['n_llm_calls']} LLM calls, "
             "every agent traced in Langfuse.")

# Langfuse first (demo step 5): the trace of the latest REAL run, visible without scrolling.
# The link always points to a real run (latest row of agent_runs): a demo trace id would open nothing.
real = data.latest_real_run()
url = data.langfuse_url(real["trace_id"]) if real else None
with st.container(border=True):
    left, right = st.columns([3, 2])
    if url:
        left.markdown(f'**Every agent of this run is traced in Langfuse**<div class="tile-context">Run {real["run_id"]} · '
                      f'{real["created_at"]:%d %b %H:%M} · level {real["risk_level"]} · '
                      f'${real["cost_usd"]:.3f} · {real["latency_s"]:.0f} s · {real["n_llm_calls"]} LLM calls</div>',
                      unsafe_allow_html=True)
        right.link_button("Open the latest real run in Langfuse", url, type="primary", width="stretch")
    else:
        left.markdown("**Langfuse trace**: no real run reachable. Check the ClickHouse and Langfuse settings "
                      "(.env locally, Secrets on Streamlit Cloud).")
st.markdown("**Actions drafted (sample screen)**")

for r in actions.itertuples():
    c = style.RISK[r.level]
    with st.container(border=True):
        left, right = st.columns([5, 2])
        with left:
            st.markdown(f'{style.chip(r.use_case, c["mark"], full=True)}<b>{r.action}</b> · {style.eur(r.amount_eur)}'
                        f'<div class="detail" style="color:{style.GREY};margin-top:4px">{r.why}</div>',
                        unsafe_allow_html=True)
            with st.expander("Draft written by the drafter"):
                st.write(r.draft)
        with right:
            status = decisions.get(r.action_id)
            if status:
                st.markdown(style.chip(status, style.GREEN if status == "approved" else style.ORANGE, full=True),
                            unsafe_allow_html=True)
            else:
                b1, b2 = st.columns(2)
                if b1.button("Approve", key=f"ok-{r.action_id}", type="primary"):
                    decisions[r.action_id] = "approved"
                    st.rerun()
                if b2.button("Reject", key=f"no-{r.action_id}"):
                    decisions[r.action_id] = "rejected"
                    st.rerun()

st.write("")
left, right = st.columns([3, 2])
with left, st.container(border=True):
    st.markdown("**Evaluation scores of this run (sent to Langfuse)**")
    for r in data.scores().itertuples():
        st.markdown(f'<div class="step"><div class="what">{r.score}</div>'
                    f'<div class="detail"><b style="color:{style.INK}">{r.value:g}</b> · {r.meaning}</div></div>',
                    unsafe_allow_html=True)
with right:
    t1, t2 = st.columns(2)
    with t1:
        style.tile("Cost", "coins", style.BLUE, f"${run['cost_usd']:.2f}", "per full run")
    with t2:
        style.tile("Duration", "clock", style.BLUE, f"{run['latency_s']:.0f} s", f"{run['n_llm_calls']} LLM calls")
