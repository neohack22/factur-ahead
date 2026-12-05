"""Factur-Ahead — the whole workflow in one command (made to be shown in the demo video).

  python run_workflow.py --as-of 2026-10-16
  python run_workflow.py --no-approve          # skip the interactive human approval
  python run_workflow.py --holdout             # also run the final holdout (ONCE, at the end)
"""
import argparse, textwrap
import pandas as pd
from src import db, config

LINE = "=" * 88


def title(n, t):
    print(f"\n{LINE}\n STEP {n} · {t}\n{LINE}", flush=True)


def wrap(s, indent="   "):
    return textwrap.fill(str(s), 100, initial_indent=indent, subsequent_indent=indent)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of")
    ap.add_argument("--question", default="Full health check: cash, rejections, fraud, VAT, margin, deposits")
    ap.add_argument("--no-approve", action="store_true")
    ap.add_argument("--holdout", action="store_true")
    a = ap.parse_args()

    # 1. data
    title(1, "E-invoicing data in ClickHouse")
    db.init_tables()
    s = db.query_df("""SELECT min(issue_date) AS start, countIf(direction='sale') AS sales,
                       countIf(direction='purchase') AS purchases, countIf(is_rejected) AS rejected,
                       uniqExact(counterparty_id) AS counterparties, uniqExact(platform) AS platforms FROM einvoices""").iloc[0]
    b = db.query_df("SELECT count() AS n, max(date) AS last FROM bank_movements").iloc[0]
    print(f"   {s.sales:,} sales + {s.purchases:,} purchase e-invoices, {s.rejected:,} rejected, "
          f"{s.counterparties:,} customers/suppliers, {s.platforms} approved platforms (PA)")
    print(f"   {b.n:,} bank movements | period {pd.Timestamp(s.start).date()} -> {pd.Timestamp(b['last']).date()}")
    as_of = a.as_of or str((pd.Timestamp(b["last"]) - pd.Timedelta(days=45)).date())
    print(f"   Analysis date (as_of): {as_of}   | Timestral model: {config.TIMESTRAL_MODEL}"
          f"   | Orchestrator: {config.LARGE_MODEL}")

    # 2. backtest
    title(2, "Evidence first: Timestral backtest on unseen windows vs seasonal-naive")
    from src.evaluation import rolling_backtest, summarize
    sm = summarize(rolling_backtest(3))
    for r in sm.itertuples():
        print(f"   {r.variable:<10} WAPE Timestral {r.wape_timestral_mean:.2f} (worst {r.wape_timestral_worst:.2f}) "
              f"vs naive {r.wape_naive_mean:.2f} | beats naive in {r.windows_beating_naive:.0%} of windows "
              f"| q10-q90 coverage {r.coverage_q10_q90_mean:.0%}")

    # 3. agents
    title(3, f"Multi-agent run: \"{a.question}\"")
    print("   Mistral Large 4 plans -> cash / rejection / fraud / VAT / SIG / deposit agents (SQL + Timestral)")
    print("   -> critic checks -> drafter writes actions (sandbox). Running...", flush=True)
    from src.agents import run
    from langfuse import get_client
    out = run(a.question, as_of)
    getattr(get_client(), "flush", lambda: None)()
    d = out["decision"]

    # 4. decision
    title(4, "Decision")
    lvl = str(d.get("risk_level", "unknown")).upper()
    print(f"   RISK LEVEL: {lvl}   | breach date (stress scenario): {d.get('breach_date_stress')}")
    print(wrap(d.get("summary", "")))
    for uc, txt in (d.get("by_use_case") or {}).items():
        print(f"\n   [{uc.upper()}]")
        print(wrap(txt, "     "))
    if d.get("uncertainty"):
        print("\n   UNCERTAINTY:")
        print(wrap(d["uncertainty"], "     "))
    if d.get("concerns"):
        print("\n   CRITIC CONCERNS:")
        for c in d["concerns"]:
            print(wrap(c, "     - "))
    print(f"\n   cost {out['cost_usd']} USD | latency {out['latency_s']} s | Langfuse trace {out['trace_id']}")

    # 5. human approval
    title(5, "Human approval (nothing is sent: sandbox)")
    pend = db.query_df("""SELECT * FROM pending_actions FINAL WHERE run_id = {r:String}
                          AND status = 'awaiting_approval' ORDER BY use_case""", {"r": out["run_id"]})
    if pend.empty:
        print("   No action drafted" + (" (run stopped for human review)." if lvl == "NEEDS_HUMAN_REVIEW" else "."))
    for _, r in pend.iterrows():
        print(f"\n   [{r.use_case}] {r.action_type} -> {r.target}")
        print(wrap(r.draft, "     "))
        if a.no_approve:
            continue
        ok = input("   Approve? (y/n) ").strip().lower() == "y"
        r = r.copy()
        r["status"] = "approved_sandbox" if ok else "rejected_by_human"
        r["created_at"] = pd.Timestamp.now()
        db.insert_df("pending_actions", pd.DataFrame([r]))
        print("   ->", r["status"])

    # 6. evidence
    title(6, "Evidence stored in ClickHouse and Langfuse")
    f = db.query_df("""SELECT use_case, uniqExact(series_id) AS series, count() AS rows FROM forecasts
                       WHERE as_of = {a:Date} AND run_id IN (SELECT argMax(run_id, created_at) FROM forecasts
                       WHERE as_of = {a:Date} GROUP BY use_case)
                       GROUP BY use_case ORDER BY use_case""", {"a": as_of})
    print("   Forecasts stored for this run (with model size and timestamp):")
    for r in f.itertuples():
        print(f"     {r.use_case:<20} {r.series:>5} series  {r.rows:>7} rows")
    al = db.query_df("""SELECT use_case, alert_type, count() AS n FROM alerts
                        WHERE as_of = {a:Date} AND run_id IN (SELECT argMax(run_id, created_at) FROM alerts
                        WHERE as_of = {a:Date} GROUP BY use_case)
                        GROUP BY use_case, alert_type ORDER BY use_case""", {"a": as_of})
    print("   Alerts raised:")
    for r in al.itertuples():
        print(f"     {r.use_case:<5} {r.alert_type:<32} {r.n}")
    ag = db.query_df("SELECT agent FROM agent_outputs WHERE run_id = {r:String} ORDER BY created_at",
                     {"r": out["run_id"]}).agent.tolist()
    print(f"   Agent outputs (in order): {' -> '.join(ag)}")
    url = None
    fn = getattr(get_client(), "get_trace_url", None)
    if fn:
        try:
            url = fn(trace_id=out["trace_id"])
        except Exception:
            pass
    print(f"   Langfuse: {url or 'cloud.langfuse.com -> Tracing -> Traces -> trace ' + str(out['trace_id'])}")

    if a.holdout:
        title(7, "Final holdout (last days never used during development)")
        from src.evaluation import holdout
        for r in holdout().itertuples():
            print(f"   {r.variable:<10} WAPE Timestral {r.wape_timestral:.2f} vs naive {r.wape_naive:.2f} "
                  f"| q10-q90 coverage {r.coverage_q10_q90:.0%}")
    print(f"\n{LINE}\n Done.\n{LINE}")


if __name__ == "__main__":
    main()