"""
Page "Agents at work": who did what in this run (demo step 2). Scoring: "Multi-agent design".
Shows the orchestrator's plan step by step, the critic's checks, and the handoff to the drafter.
"""

import streamlit as st

import data
import style

plan = data.plan()
checks = data.critic_checks()
n_specialists = int(plan.agent.str.endswith("_agent").sum())
n_ok = int(checks.ok.sum())

style.header("Agents at work · multi-agent run", "robot", style.VIOLET,
             f"{style.word('Mistral Large 4', style.VIOLET)} called {n_specialists} specialists,",
             f"the critic approved before any drafting {style.pill(f'{n_ok}/{len(checks)} checks', style.GREEN)}",
             f"Total run time {plan.seconds.sum():.0f} s. Each specialist runs SQL on ClickHouse, "
             f"then Timestral, and returns facts to the orchestrator.")

left, right = st.columns([3, 2])
with left, st.container(border=True):
    st.markdown("**Orchestrator plan, in execution order**")
    for r in plan.itertuples():
        color = style.VIOLET if r.engine.startswith("Mistral") else style.BLUE
        st.markdown(f'<div class="step"><div class="what">{style.chip(str(r.step), color, full=True)}'
                    f'{r.agent}<div class="detail">{r.engine} · {r.seconds:.1f} s</div></div>'
                    f'<div class="detail">{r.what}</div></div>', unsafe_allow_html=True)
with right:
    with st.container(border=True):
        st.markdown("**Critic (Mistral Small): checks before drafting**")
        for r in checks.itertuples():
            icon, col = ("check", style.GREEN) if r.ok else ("cross", style.ORANGE)
            st.markdown(f'<div class="rule">{style.ico(icon, col)}{r.check}</div>', unsafe_allow_html=True)
    style.box("Guardrail", "If the critic rejects the analysis twice, the run stops with "
              "<b>needs_human_review</b>: no action is drafted.", color=style.VIOLET, icon="shield")
    style.box("Handoff", "Drafter (Mistral Small) writes the actions; they stay <b>awaiting approval</b> "
              "until a human decides.", color=style.BLUE, icon="arrow")
