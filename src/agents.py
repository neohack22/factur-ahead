"""Factur-Ahead multi-agent co-pilot.
Orchestrator (Mistral Large 4) plans and decides. Specialist agents (SQL + Timestral, see usecases.py):
  UC1 cash_agent       predictive treasury
  UC2 rejection_agent  rejections & refusals, platform (PA) reliability
  UC3 fraud_agent      supplier fraud & anomalies (Timestral anomaly score + rules)
  UC4 vat_agent        forecast VAT to pay
  UC5 sig_agent        real-time management balances (margin, value added, EBITDA)
  UC6 deposit_agent    deposits & cash received without invoice
Then: critic (Mistral Small) must approve before the drafter (Mistral Small) writes actions,
which wait for a human (rule 5). Every step is traced in Langfuse; every output lands in ClickHouse."""
import json, time, uuid
import pandas as pd
try:
    from mistralai import Mistral
except ImportError:
    from mistralai.client import Mistral
from langfuse import observe, get_client
from . import config, db, usecases as U

mistral = Mistral(api_key=config.MISTRAL_API_KEY)
lf = get_client()
RUN = {}


# ------------------------------------------------------------------ Langfuse, compatible across SDK versions
def _call(names, *args, **kw):
    for n in names:
        fn = getattr(lf, n, None)
        if fn:
            try:
                return fn(*args, **kw)
            except TypeError:
                continue
    return None


def trace_id():
    return _call(["get_current_trace_id"]) or ""


def update_trace(**kw):
    _call(["update_current_trace", "update_current_span"], **kw)


def update_generation(**kw):
    if _call(["update_current_generation"], **kw) is None:
        _call(["update_current_span"], output=kw.get("output"),
              metadata={"model": kw.get("model"), "usage": kw.get("usage_details"), "cost": kw.get("cost_details")})


def score(name, value, comment=None):
    kw = {"name": name, "value": value}
    if comment:
        kw["comment"] = comment
    if _call(["score_current_trace"], **kw) is None:
        tid = trace_id()
        if tid:
            _call(["create_score"], trace_id=tid, **kw)


# ------------------------------------------------------------------ LLM call (traced, with cost)
@observe(as_type="generation")
def llm(model: str, messages: list, tools: list | None = None, json_mode=False):
    kw = {"model": model, "messages": messages}
    if tools:
        kw.update(tools=tools, tool_choice="auto")
    if json_mode:
        kw["response_format"] = {"type": "json_object"}
    resp = mistral.chat.complete(**kw)
    u = resp.usage
    p_in, p_out = ((config.PRICE_LARGE_IN, config.PRICE_LARGE_OUT) if model == config.LARGE_MODEL
                   else (config.PRICE_SMALL_IN, config.PRICE_SMALL_OUT))
    c_in, c_out = u.prompt_tokens * p_in / 1e6, u.completion_tokens * p_out / 1e6
    update_generation(model=model, input=messages, output=text_of(resp.choices[0].message.content),
                                 usage_details={"input": u.prompt_tokens, "output": u.completion_tokens},
                                 cost_details={"input": c_in, "output": c_out})
    RUN["cost"] = RUN.get("cost", 0) + c_in + c_out
    RUN["calls"] = RUN.get("calls", 0) + 1
    return resp.choices[0].message


def text_of(content) -> str:
    """Mistral reasoning models return a list of chunks (thinking + text): keep only the text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    out = []
    for ch in content:
        kind = getattr(ch, "type", None) or (ch.get("type") if isinstance(ch, dict) else None)
        if kind == "thinking" or type(ch).__name__ == "ThinkChunk":
            continue
        txt = getattr(ch, "text", None) if not isinstance(ch, dict) else ch.get("text")
        if txt:
            out.append(txt)
    return "".join(out)


def log_output(agent: str, content):
    db.insert_df("agent_outputs", pd.DataFrame([{
        "run_id": RUN.get("run_id", ""), "trace_id": trace_id(), "agent": agent,
        "content": content if isinstance(content, str) else json.dumps(content, default=str, ensure_ascii=False)}]))


def _specialist(name, fn):
    @observe(name=name)
    def run(as_of: str):
        kw = {"cash": RUN.get("results", {}).get("cash_agent")} if name == "vat_agent" else {}
        out = fn(as_of, **kw)
        RUN.setdefault("results", {})[name] = out
        if name == "cash_agent":
            RUN["rule_level"] = out["rule_level"]
        if name == "fraud_agent" and out.get("evaluation") and "fraud_recall" in out["evaluation"]:
            RUN["fraud_recall"] = out["evaluation"]["fraud_recall"]
        log_output(name, out)
        return out
    return run


SPECIALISTS = {
    "cash_agent": (U.uc1_cash, "UC1 predictive treasury: Timestral cash-in/out 28 days (q10/q50/q90) with known due "
                   "dates, cash balance projection vs safety threshold (stress/central/favourable), rule-based risk "
                   "level, customers with the largest expected payment shortfall."),
    "rejection_agent": (U.uc2_rejections, "UC2 rejections & refusals: Timestral forecast of rejection rate per "
                        "approved platform (PA), degrading platforms, top rejection reasons, cash blocked by "
                        "rejected invoices not yet re-issued."),
    "fraud_agent": (U.uc3_fraud, "UC3 supplier fraud & anomalies: Timestral anomaly score on supplier spend "
                    "(actual above q99), IBAN changes, duplicate invoices, amount outliers, unpaid amounts that can "
                    "still be held."),
    "vat_agent": (U.uc4_vat, "UC4 forecast VAT: VAT due for the current and next month (low/central/high) and "
                  "approximate payment dates. Call after cash_agent to relate it to the cash projection."),
    "sig_agent": (U.uc5_sig, "UC5 real-time SIG: Timestral forecast of revenue, purchases of goods and external "
                  "costs -> gross margin, margin rate, value added, EBITDA (EBE) for the next 28 days, by scenario; "
                  "suppliers driving costs."),
    "deposit_agent": (U.uc6_deposits, "UC6 deposits: cash received without invoice (needs a deposit invoice, type "
                      "386), final invoices ignoring the deposit (use case 21, BT-113), Timestral forecast of advance "
                      "receipts."),
}
IMPL = {k: _specialist(k, fn) for k, (fn, _) in SPECIALISTS.items()}


@observe(name="critic_agent")
def critic_agent(analysis: str) -> dict:
    msg = llm(config.SMALL_MODEL, [
        {"role": "system", "content": "You are a cautious French treasury controller. Check the analysis: numbers must "
         "come from the specialist agents, ranges must be consistent (q10<=q50<=q90), the risk level must match the "
         "stress-scenario breach date and the ladder, cash effects (late payments) and P&L effects (refusals, credit "
         "notes -> margin/EBITDA) must not be mixed up, fraud alerts must lead to holding payment pending human "
         "verification, not to accusations. Answer JSON: {\"ok\": bool, \"concerns\": [str]}."},
        {"role": "user", "content": analysis}], json_mode=True)
    out = json.loads(text_of(msg.content))
    RUN["critic_ok"] = bool(out.get("ok"))
    log_output("critic_agent", out)
    return out


@observe(name="drafter_agent")
def drafter_agent(level: str, items: list, context: str) -> dict:
    msg = llm(config.SMALL_MODEL, [
        {"role": "system", "content": "You draft actions for a French SME finance team, in English. Return JSON: "
         "{\"actions\": [{\"use_case\": \"uc1..uc6\", \"action_type\": \"payment_reminder|fix_invoice_data|"
         "escalate_platform|hold_supplier_payment|callback_supplier|provision_vat|renegotiate_supplier|"
         "issue_deposit_invoice_386|correct_final_invoice|deposit_credit_note_503|defer_supplier|factoring|"
         "credit_line\", \"target\": str, \"amount_eur\": number, \"draft\": str}]}. At most 8 actions: the most valuable ones. Drafts are never sent "
         "automatically; a human approves each one."},
        {"role": "user", "content": json.dumps({"level": level, "items": items, "context": context},
                                                default=str, ensure_ascii=False)}], json_mode=True)
    actions = json.loads(text_of(msg.content)).get("actions", [])[:8]
    rows = [{"action_id": uuid.uuid4().hex[:12], "run_id": RUN["run_id"], "use_case": str(a.get("use_case", "")),
             "level": level, "action_type": a.get("action_type", ""), "target": str(a.get("target", "")),
             "draft": f"[{a.get('amount_eur', '')} EUR] {a.get('draft', '')}", "status": "awaiting_approval"}
            for a in actions]
    db.insert_df("pending_actions", pd.DataFrame(rows))
    log_output("drafter_agent", rows)
    return {"n_actions_pending_approval": len(rows), "actions": rows}


def _tool(name, desc, props, required):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": required}}}


TOOLS = [_tool(k, d, {"as_of": {"type": "string"}}, ["as_of"]) for k, (_, d) in SPECIALISTS.items()] + [
    _tool("critic_agent", "Independent check of your full analysis and proposed level BEFORE drafting actions.",
          {"analysis": {"type": "string"}}, ["analysis"]),
    _tool("drafter_agent", "Draft concrete actions for all use cases (they wait for human approval).",
          {"level": {"type": "string", "enum": ["green", "yellow", "orange", "red"]},
           "items": {"type": "array", "items": {"type": "object"}}, "context": {"type": "string"}},
          ["level", "items", "context"])]
IMPL.update(critic_agent=critic_agent, drafter_agent=drafter_agent)

SYSTEM = """You orchestrate Factur-Ahead, a co-pilot that turns French mandatory e-invoicing data into early warnings
and costed decisions for an SME. Plan which specialist agents the question needs (for a general health check: all
six, called ALL IN ONE STEP as parallel tool calls), call them, then decide.
Rules:
- Every number about the future comes from the specialist agents (Timestral). Never invent figures.
- Risk level = cash_agent rule_level (stress scenario: low cash-in, high cash-out).
  green: no breach in 28 days; yellow: breach in >21 days; orange: 7-21 days; red: <7 days.
- Prefer the cheapest action that removes each risk: fix rejected invoices / remind customers < escalate to the
  platform / defer a supplier < factoring or credit line. Fraud alerts: hold the payment and call the supplier back
  on a known number, pending human verification.
- Late payments hit CASH; rejections, refusals and credit notes hit REVENUE, MARGIN, VALUE ADDED and EBITDA.
- Always put the uncertainty (q10-q90 range) next to each recommendation, with euros and dates.
- Call critic_agent before drafter_agent. If the critic rejects, fix your analysis once; a second rejection stops
  the run for human review. Nothing is ever sent: drafts wait for approval.
Finish with JSON only: {"risk_level": str, "breach_date_stress": str|null, "summary": str,
"by_use_case": {"uc1": str, "uc2": str, "uc3": str, "uc4": str, "uc5": str, "uc6": str},
"actions_proposed": [str], "uncertainty": str}. Answer in English."""


@observe(name="factur-ahead-run")
def run(question: str, as_of: str, max_steps: int = 14) -> dict:
    RUN.clear()
    RUN.update(run_id=uuid.uuid4().hex[:12], cost=0.0, calls=0, rule_level="", critic_ok=False, critic_rejections=0)
    t0 = time.time()
    update_trace(name="factur-ahead", metadata={"as_of": as_of, "run_id": RUN["run_id"]})
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"as_of = {as_of}. {question}"}]
    final = None
    for _ in range(max_steps):
        msg = llm(config.LARGE_MODEL, messages, tools=TOOLS)
        calls = msg.tool_calls or []
        if not calls:
            final = text_of(msg.content)
            break
        messages.append({"role": "assistant", "content": text_of(msg.content), "tool_calls": [
            {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments":
             c.function.arguments if isinstance(c.function.arguments, str) else json.dumps(c.function.arguments)}}
            for c in calls]})
        escalate = None
        for c in calls:
            name, args = c.function.name, c.function.arguments
            args = json.loads(args) if isinstance(args, str) else args
            if name == "drafter_agent" and not RUN["critic_ok"]:
                result = {"error": "Blocked: critic_agent must approve the analysis before drafting actions."}
            else:
                try:
                    result = IMPL[name](**args)
                except Exception as e:
                    result = {"error": f"{type(e).__name__}: {e}"}
            if name == "critic_agent" and not result.get("ok", False):
                RUN["critic_rejections"] += 1
                if RUN["critic_rejections"] >= 2:
                    escalate = result
            messages.append({"role": "tool", "name": name, "tool_call_id": c.id,
                             "content": json.dumps(result, default=str, ensure_ascii=False)})
        if escalate:
            final = json.dumps({"risk_level": "needs_human_review", "summary": "Critic rejected the analysis twice: "
                                "stopping, no action drafted, a human must review.",
                                "concerns": escalate.get("concerns", []), "uncertainty": "not assessed"})
            break
    try:
        decision = json.loads(final[final.find("{"): final.rfind("}") + 1])
    except Exception:
        decision = {"risk_level": "unknown", "raw": final}
    log_output("orchestrator", decision)

    # scored evaluations + cost per run
    score("level_matches_rule", float(decision.get("risk_level") == RUN["rule_level"]),
                           comment=f"agent={decision.get('risk_level')} rule={RUN['rule_level']}")
    score("mentions_uncertainty", float(bool(decision.get("uncertainty"))))
    score("stopped_for_human", float(decision.get("risk_level") == "needs_human_review"))
    score("use_cases_covered", float(len(RUN.get("results", {}))))
    if "fraud_recall" in RUN:
        score("fraud_recall", float(RUN["fraud_recall"]))
    score("cost_usd", round(RUN["cost"], 6))
    db.insert_df("agent_runs", pd.DataFrame([{
        "run_id": RUN["run_id"], "trace_id": trace_id(), "as_of": pd.Timestamp(as_of),
        "question": question, "risk_level": str(decision.get("risk_level")), "rule_level": RUN["rule_level"],
        "cost_usd": RUN["cost"], "latency_s": time.time() - t0, "n_llm_calls": RUN["calls"]}]))
    return {"run_id": RUN["run_id"], "decision": decision, "cost_usd": round(RUN["cost"], 5),
            "latency_s": round(time.time() - t0, 1), "trace_id": trace_id()}