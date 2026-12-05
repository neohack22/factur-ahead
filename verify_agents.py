"""Functional verification: do the agents do what they claim? PASS / FAIL per check.

  python verify_agents.py specialists          # part A: the 6 use-case agents (SQL + Timestral, no LLM)
  python verify_agents.py orchestrator         # part B: the latest `ask` run (LLM agents, critic, drafter, Langfuse)

Part A uses the ground truth in `injected_events` (test data). On real data without ground truth, those checks are
skipped and only consistency checks run."""
import sys, json
import pandas as pd
from src import db, usecases as U

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ->  {detail}" if detail else ""))


def has_truth():
    return db.table_exists("injected_events")


def truth(types, start, end):
    if not has_truth():
        return pd.DataFrame()
    ev = db.query_df("SELECT * FROM injected_events")
    ev["date"] = pd.to_datetime(ev["date"])
    return ev[ev.type.isin(types) & (ev.date > pd.Timestamp(start)) & (ev.date <= pd.Timestamp(end))]


def last_day():
    return pd.Timestamp(db.query_df("SELECT max(date) AS d FROM bank_movements").d.iloc[0])


# ======================================================================== PART A — specialist agents
def part_a():
    end = last_day()
    as_of = (end - pd.Timedelta(days=45)).normalize()          # leaves 28+ days of truth after as_of
    mid = (as_of - pd.offsets.MonthBegin(1)) + pd.Timedelta(days=14)   # mid-month, for VAT
    print(f"\n=== PART A: specialist agents (as_of {as_of.date()}) ===")

    # ---- UC1 cash
    r = U.uc1_cash(as_of)
    p = r["projection"]
    mins = [p[k]["min_balance"] for k in ["stress (in q10, out q90)", "central (q50)", "favourable (in q90, out q10)"]]
    check("UC1 scenarios ordered (stress <= central <= favourable)", mins[0] <= mins[1] <= mins[2], mins)
    check("UC1 risk level follows the ladder", r["rule_level"] ==
          U.risk_level(p["stress (in q10, out q90)"]["days_to_breach"]), r["rule_level"])
    actual = U.cash_series(as_of + pd.Timedelta(days=28)).loc[as_of + pd.Timedelta(days=1):]
    w = r["weekly_forecast_eur"]
    lo = sum(w["cash_in"][k]["q10"] for k in w["cash_in"]); hi = sum(w["cash_in"][k]["q90"] for k in w["cash_in"])
    check("UC1 actual cash-in (next 28 d) inside forecast q10-q90 sum",
          lo <= actual.cash_in.sum() <= hi, f"actual {actual.cash_in.sum():.0f} vs [{lo:.0f}, {hi:.0f}]")
    check("UC1 per-customer forecasts produced (customers to chase)", len(r["customers_to_chase"]) > 0,
          [c["counterparty_id"] for c in r["customers_to_chase"]])

    # ---- UC2 rejections
    r = U.uc2_rejections(as_of)
    deg = [x["platform"] for x in r["platforms"] if x["degrading"]]
    t = truth(["platform_degradation"], "2000-01-01", as_of - pd.Timedelta(days=30))
    if len(t):
        check("UC2 finds the degrading platform (ground truth)", set(t.counterparty_id) <= set(deg),
              f"flagged {deg}, truth {list(t.counterparty_id)}")
        check("UC2 no more than 1 false platform alert", len(set(deg) - set(t.counterparty_id)) <= 1, deg)
    check("UC2 rejection reasons reported", len(r["top_reasons_30d"]) > 0)

    # ---- UC3 fraud
    r = U.uc3_fraud(as_of)
    t = truth(["fraud_iban_change", "fraud_duplicate", "fraud_amount_spike"], as_of - pd.Timedelta(days=60), as_of)
    if len(t):
        found = set(t.counterparty_id) & set(r["suppliers_flagged"])
        check("UC3 fraud recall >= 2/3 (injected frauds in last 60 d)", len(found) / len(set(t.counterparty_id)) >= 0.66,
              f"found {sorted(found)} of {sorted(set(t.counterparty_id))}")
        check("UC3 precision >= 20% (not flagging everyone)",
              len(found) / max(len(r["suppliers_flagged"]), 1) >= 0.2, f"{len(r['suppliers_flagged'])} flagged")
        iban = t[t.type == "fraud_iban_change"]
        if len(iban):
            got = {a["target"] for a in r["alerts"] if a["alert_type"] == "iban_change"}
            check("UC3 detects the IBAN change", set(iban.counterparty_id) <= got, sorted(got))
    else:
        check("UC3 ran (no injected fraud in window)", "alerts" in r)

    # ---- UC4 VAT: forecast at mid-month vs the VAT actually paid next month
    r = U.uc4_vat(mid)
    m = r["vat_payments"][0]
    paid = db.query_df("""SELECT sum(amount) AS a FROM bank_movements WHERE flow = 'out' AND
                          (counterparty_id = 'DGFIP' OR label ILIKE '%TVA%') AND toStartOfMonth(date) = {d:Date}""",
                       {"d": (pd.Timestamp(mid) + pd.offsets.MonthBegin(1))}).a.iloc[0]
    v = m["vat_due_eur"]
    check("UC4 low <= central <= high", v["low"] <= v["central"] <= v["high"], v)
    if paid:
        err = abs(v["central"] - paid) / paid
        check("UC4 VAT actually paid is inside [low, high]", v["low"] <= paid <= v["high"],
              f"paid {paid:.0f}, central {v['central']:.0f} (error {err:.0%})")

    # ---- UC5 SIG: forecast vs actual revenue next 28 days
    r = U.uc5_sig(as_of)
    rev = db.query_df(f"""SELECT sumIf(amount_ht, {U.SALES_OK}) AS r FROM einvoices
                          WHERE issue_date > {{a:Date}} AND issue_date <= {{b:Date}}""",
                      {"a": as_of, "b": as_of + pd.Timedelta(days=28)}).r.iloc[0]
    f = r["forecast"]
    lo, mid_r, hi = (f["low (revenue q10, costs q90)"]["revenue"], f["central (q50)"]["revenue"],
                     f["high (revenue q90, costs q10)"]["revenue"])
    check("UC5 actual revenue inside [low, high]", lo <= rev <= hi,
          f"actual {rev:.0f}, central {mid_r:.0f} (error {abs(mid_r - rev) / max(rev, 1):.0%})")
    c = f["central (q50)"]
    check("UC5 SIG cascade consistent (margin >= VA >= EBITDA)",
          c["gross_margin"] >= c["value_added"] >= c["ebitda_ebe"], c)

    # ---- UC6 deposits
    r = U.uc6_deposits(as_of)
    t = truth(["missing_deposit_invoice"], as_of - pd.Timedelta(days=120), as_of)
    if len(t):
        flagged = set(db.query_df("SELECT target FROM alerts WHERE use_case = 'uc6' AND alert_type = "
                                  "'receipt_without_invoice' AND as_of = {a:Date}", {"a": as_of}).target)
        n_found = len(set(t.counterparty_id) & flagged)
        check("UC6 finds receipts without deposit invoice (recall >= 80%)",
              n_found / len(set(t.counterparty_id)) >= 0.8, f"{n_found}/{len(set(t.counterparty_id))}")
    t = truth(["final_invoice_ignores_deposit"], as_of - pd.Timedelta(days=120), as_of)
    if len(t):
        allf = set(db.query_df("SELECT invoice_id FROM alerts WHERE use_case = 'uc6' AND alert_type = "
                               "'final_invoice_ignores_deposit' AND as_of = {a:Date}", {"a": as_of}).invoice_id)
        check("UC6 finds final invoices ignoring the deposit (recall >= 80%)",
              len(set(t.invoice_id) & allf) / len(t) >= 0.8, f"{len(set(t.invoice_id) & allf)}/{len(t)}")

    # ---- storage (rule 2)
    s = db.query_df("SELECT use_case, uniqExact(series_id) AS n, any(model) AS model FROM forecasts GROUP BY use_case")
    check("Forecasts stored for all 6 use cases with model size", len(s) >= 6, s.to_dict("records"))


# ======================================================================== PART B — orchestrator run
def part_b():
    print("\n=== PART B: latest orchestrator run (python -m src.app ask ...) ===")
    runs = db.query_df("SELECT * FROM agent_runs ORDER BY created_at DESC LIMIT 1")
    if runs.empty:
        print("No run yet: python -m src.app ask --as-of <date> \"Full health check ...\"")
        return
    run = runs.iloc[0]
    outs = db.query_df("SELECT agent, content, created_at FROM agent_outputs WHERE run_id = {r:String} "
                       "ORDER BY created_at", {"r": run.run_id})
    agents = list(outs.agent)
    specialists = {"cash_agent", "rejection_agent", "fraud_agent", "vat_agent", "sig_agent", "deposit_agent"}
    called = specialists & set(agents)
    check("All 6 specialist agents called for a health check", called == specialists, sorted(called))
    if "drafter_agent" in agents:
        check("Critic ran before the drafter", "critic_agent" in agents and
              agents.index("critic_agent") < agents.index("drafter_agent"), agents)
    check("Final risk level = rule-based level (or stopped for human)",
          run.risk_level in (run.rule_level, "needs_human_review"), f"{run.risk_level} vs rule {run.rule_level}")
    final = json.loads(outs[outs.agent == "orchestrator"].content.iloc[-1]) if "orchestrator" in agents else {}
    check("Decision mentions uncertainty (q10-q90)", bool(final.get("uncertainty")), final.get("uncertainty", "")[:120])
    check("Decision covers the use cases", len(final.get("by_use_case", {})) >= 6 or run.risk_level == "needs_human_review",
          list(final.get("by_use_case", {})))
    acts = db.query_df("SELECT status, count() AS n FROM pending_actions FINAL WHERE run_id = {r:String} GROUP BY status",
                       {"r": run.run_id})
    check("Actions drafted and waiting for a human (nothing auto-approved)",
          len(acts) > 0 and set(acts.status) <= {"awaiting_approval", "approved_sandbox", "rejected_by_human"},
          acts.to_dict("records"))
    check("Cost per run recorded", run.cost_usd > 0, f"{run.cost_usd:.4f} USD, {run.n_llm_calls} LLM calls")
    check("Langfuse trace id recorded", bool(run.trace_id), run.trace_id)


if __name__ == "__main__":
    part = sys.argv[1] if len(sys.argv) > 1 else "specialists"
    (part_a if part == "specialists" else part_b)()
    n_ok = sum(ok for _, ok in RESULTS)
    print(f"\n{n_ok}/{len(RESULTS)} checks passed")
