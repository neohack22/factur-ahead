"""
Page "Agents at work": watch the agents work, live, then read who did what (demo step 2).
Scoring: "Multi-agent design" (clear roles, handoffs, a critic that can stop the run).

  - "Run the agents now": launches the agents' own workflow (run_workflow.py, unchanged) in a
    separate process and shows each agent the moment it writes its output to ClickHouse
    (table agent_outputs), plus the live log. Only where Timestral is installed (local PC):
    on Streamlit Cloud the page says so instead of failing.
  - "Latest real run": the outputs of the last run, in execution order, with the critic's
    real verdict and concerns.
Nothing about the agents is re-implemented here: the app only launches and reads.
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

import streamlit as st

import data
import style
from labels import t

REPO = Path(__file__).resolve().parents[2]          # factur-ahead/ (where run_workflow.py lives)
CAN_RUN = (REPO / "run_workflow.py").exists() and importlib.util.find_spec("timestral") is not None
# Readable role of each agent, in the order of the workflow
ROLES = {"orchestrator": ("Mistral Large 4", "plans, combines facts, sets the risk level"),
         "cash_agent": ("SQL + Timestral", "UC1 cash-in / cash-out 28 days, 3 scenarios"),
         "rejection_agent": ("SQL + Timestral", "UC2 rejection rate per platform"),
         "fraud_agent": ("SQL + Timestral", "UC3 supplier spend vs q99, IBAN changes"),
         "vat_agent": ("SQL + Timestral", "UC4 VAT collected / deductible"),
         "sig_agent": ("SQL + Timestral", "UC5 revenue, margin, EBITDA"),
         "deposit_agent": ("SQL + Timestral", "UC6 deposits and cash without invoice"),
         "critic_agent": ("Mistral Small", "checks the analysis, can block"),
         "drafter_agent": ("Mistral Small", "drafts actions, left awaiting approval")}


def agent_line(agent: str, when, content: str) -> str:
    """One HTML line per agent output: role chip, engine, time, start of what it returned."""
    engine, role = ROLES.get(agent, ("", ""))
    color = style.VIOLET if engine.startswith("Mistral") else style.BLUE
    preview = (content or "").replace("<", "&lt;")[:160]
    return (f'<div class="step"><div class="what">{style.chip(agent, color, full=True)}'
            f'<div class="detail">{engine} · {when:%H:%M:%S}</div></div>'
            f'<div class="detail"><b style="color:{style.INK}">{role}</b><br>{preview}…</div></div>')


style.header("Agents at work · live multi-agent run", "robot", style.VIOLET,
             f"{style.word('Mistral Large 4', style.VIOLET)} delegates to 6 specialists,",
             f"a critic checks before anything is drafted {style.pill('human approves', style.GREEN)}",
             "Each specialist runs SQL on ClickHouse, then Timestral, and returns facts to the orchestrator.")

# P3.15: the whole pipeline in one line, before the detail
_flow = [("Orchestrator", style.VIOLET), ("6 specialists", style.BLUE), ("critic", style.VIOLET),
         ("drafter", style.VIOLET), ("you", style.GREEN)]
st.markdown(" <b style='color:#9A9591'>→</b> ".join(style.chip(w, c, full=True) for w, c in _flow),
            unsafe_allow_html=True)
st.write("")

# ─── Live run ──────────────────────────────────────────────────────────────
with st.container(border=True):
    st.markdown("**Run the agents now**")
    if not CAN_RUN:
        st.info("Live runs need Timestral, installed on the team's PC only. This deployed app shows the "
                "latest run stored in ClickHouse below.")
    else:
        c1, c2, c3 = st.columns([1, 3, 1])
        as_of = c1.date_input("Analysis date", date(2026, 10, 16), key="as_of")
        question = c2.text_input("Question to the orchestrator", key="question",
                                 value="Full health check: cash, rejections, fraud, VAT, margin, deposits")
        go = c3.button("Run the agents", type="primary", width="stretch")
        if go:
            since = data.server_now()
            log_path = Path(tempfile.gettempdir()) / "factur_ahead_live_run.log"
            env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
            # --no-approve: approval happens in this app (page Actions & traces), not in a terminal
            with open(log_path, "w", encoding="utf-8") as log:
                proc = subprocess.Popen([sys.executable, "run_workflow.py", "--as-of", str(as_of),
                                         "--question", question, "--no-approve"],
                                        cwd=REPO, stdout=log, stderr=subprocess.STDOUT, env=env)
            t0 = time.time()
            with st.status("Agents working…", expanded=True) as status:
                feed, log_box = st.empty(), st.empty()
                while True:
                    done = proc.poll() is not None
                    outs = data.outputs_since(since) if since is not None else None
                    if outs is not None and len(outs):
                        feed.markdown("".join(agent_line(r.agent, r.created_at, r.content)
                                              for r in outs.itertuples()), unsafe_allow_html=True)
                    log_box.code(log_path.read_text(encoding="utf-8", errors="replace")[-2500:] or "starting…")
                    status.update(label=f"Agents working… {time.time() - t0:.0f} s · "
                                        f"{0 if outs is None else len(outs)} agent outputs")
                    if done:
                        break
                    time.sleep(2)
                ok = proc.returncode == 0
                status.update(label=f"Run {'finished' if ok else 'failed'} in {time.time() - t0:.0f} s",
                              state="complete" if ok else "error")
            data.latest_real_run.clear()      # show the new run everywhere without waiting for the cache

# ─── Latest real run, step by step ─────────────────────────────────────────
real = data.latest_real_run()
outs = data.ch_query(f"SELECT created_at, agent, content FROM agent_outputs WHERE run_id = '{real['run_id']}' "
                     "ORDER BY created_at") if real else None

left, right = st.columns([3, 2])
with left, st.container(border=True):
    if outs is not None and len(outs):
        st.markdown(f"**Latest real run {real['run_id']} · as of {real['as_of']:%d %b %Y} · "
                    f"{real['latency_s']:.0f} s · ${real['cost_usd']:.3f}**")
        st.markdown("".join(agent_line(r.agent, r.created_at, r.content) for r in outs.itertuples()),
                    unsafe_allow_html=True)
    else:  # ClickHouse unreachable: the demo plan, clearly labelled
        st.markdown("**Orchestrator plan (demo data)**")
        for r in data.plan().itertuples():
            st.markdown(f'<div class="step"><div class="what">{style.chip(str(r.step), style.VIOLET, full=True)}'
                        f'{r.agent}</div><div class="detail">{r.what}</div></div>', unsafe_allow_html=True)
with right:
    critic = outs[outs.agent == "critic_agent"] if outs is not None and len(outs) else None
    with st.container(border=True):
        st.markdown("**Critic (Mistral Small): verdict before drafting**")
        if critic is not None and len(critic):
            try:
                verdict = json.loads(critic.content.iloc[-1])
            except ValueError:
                verdict = {}
            ok = verdict.get("ok")
            st.markdown(style.chip("APPROVED" if ok else "BLOCKED", style.GREEN if ok else style.ORANGE, full=True),
                        unsafe_allow_html=True)
            for c in verdict.get("concerns", [])[:5]:
                st.markdown(f'<div class="rule">{style.ico("warning", style.ORANGE)}{c}</div>', unsafe_allow_html=True)
        else:
            for r in data.critic_checks().itertuples():
                st.markdown(f'<div class="rule">{style.ico("check", style.GREEN)}{r.check}</div>',
                            unsafe_allow_html=True)
    style.box("Guardrail", "If the critic rejects the analysis twice, the run stops with "
              "<b>needs_human_review</b>: no action is drafted.", color=style.VIOLET, icon="shield")
    style.box("Handoff", "The drafter writes the actions; they stay <b>awaiting approval</b> "
              "until a human decides on the page Actions &amp; traces.", color=style.BLUE, icon="arrow")

# ─── Cost, time and evaluation of the run (P2.10: moved here from "To approve") ───────────
st.write("")
shown = real or data.run()       # real run when ClickHouse answers, demo run otherwise
left, right = st.columns([3, 2])
with left, st.container(border=True):
    st.markdown(f"**{t('scores_title')}** (sample values)")
    for r in data.scores().itertuples():
        st.markdown(f'<div class="step"><div class="what">{r.score}</div>'
                    f'<div class="detail"><b style="color:{style.INK}">{r.value:g}</b> · {r.meaning}</div></div>',
                    unsafe_allow_html=True)
with right:
    t1, t2 = st.columns(2)
    with t1:
        style.tile(t("cost"), "coins", style.BLUE, f"${shown['cost_usd']:.2f}", "per full run")
    with t2:
        style.tile(t("duration"), "clock", style.BLUE, f"{shown['latency_s']:.0f} s",
                   f"{shown['n_llm_calls']} LLM calls")
    url = data.langfuse_url(real["trace_id"]) if real else None
    if url:
        st.write("")
        st.link_button(t("open_langfuse"), url, type="primary", width="stretch")
