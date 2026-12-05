"""Run ALL tests in one go, on whatever data is in ClickHouse. Safe: never drops or modifies input tables.

  python run_all_tests.py            # connections + data contract + 6 agents + backtest
  python run_all_tests.py --llm      # + full orchestrator run (Mistral + Langfuse) and its checks
"""
import sys, json, time
import pandas as pd

RES = []


def step(name, fn):
    t0 = time.time()
    try:
        ok, detail = fn()
    except Exception as e:
        ok, detail = False, f"{type(e).__name__}: {str(e).splitlines()[0][:200]}"
    RES.append((name, ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}  ({time.time() - t0:.1f}s)" + (f"\n        {detail}" if detail else ""),
          flush=True)
    return ok


# ------------------------------------------------------------------ 1. connections
def t_clickhouse():
    from src import db
    return True, f"ClickHouse {db.query_df('SELECT version() AS v').v.iloc[0]}"


def t_langfuse():
    from dotenv import load_dotenv; load_dotenv()
    from langfuse import get_client
    return bool(get_client().auth_check()), "auth_check"


def t_mistral():
    from src import config
    from mistralai import Mistral
    ids = [m.id for m in Mistral(api_key=config.MISTRAL_API_KEY).models.list().data]
    return config.LARGE_MODEL in ids or config.LARGE_MODEL.endswith("latest"), \
        f"LARGE_MODEL={config.LARGE_MODEL} | large models available: {[i for i in ids if 'large' in i][:6]}"


def t_timestral():
    import numpy as np
    from src import ts, config
    q = ts.forecast(np.random.rand(1, 1, 200), 7)
    return q[0.5].shape == (1, 1, 7), f"{config.TIMESTRAL_MODEL} forecast shape {q[0.5].shape}"


# ------------------------------------------------------------------ 2. data contract
def t_contract():
    from src import db
    from src.app import CONTRACT
    msgs, ok = [], True
    for t, cols in CONTRACT.items():
        if not db.table_exists(t):
            ok = False; msgs.append(f"{t}: MISSING TABLE"); continue
        have = set(db.query_df(f"SELECT name FROM system.columns WHERE database = currentDatabase() AND table = '{t}'").name)
        miss = [c for c in cols if c not in have]
        n = db.query_df(f"SELECT count() AS n FROM {t}").n.iloc[0]
        ok &= not miss and n > 0
        msgs.append(f"{t}: {n:,} rows" + (f", MISSING {miss}" if miss else ""))
    return ok, " | ".join(msgs)


def t_data_quality():
    from src import db
    q = db.query_df("""SELECT min(issue_date) AS start, max(issue_date) AS end,
        countIf(direction = 'sale') AS sales, countIf(direction = 'purchase') AS purchases,
        countIf(is_rejected) AS rejected, countIf(doc_type = 386) AS deposits, uniqExact(platform) AS platforms,
        countIf(direction = 'purchase' AND iban != '') AS purch_with_iban FROM einvoices""").iloc[0]
    b = db.query_df("SELECT min(date) AS s, max(date) AS e, countIf(flow='in') AS i, countIf(flow='out') AS o FROM bank_movements").iloc[0]
    days = (pd.Timestamp(q.end) - pd.Timestamp(q.start)).days
    warn = []
    if days < 120: warn.append("less than 120 days of history: forecasts will be weak")
    if q.sales == 0: warn.append("no sales")
    if q.purchases == 0: warn.append("no purchases -> UC3/UC5 limited")
    if q.purch_with_iban == 0: warn.append("no IBAN on purchases -> no IBAN-change check")
    if q.rejected == 0: warn.append("no rejections -> UC2 limited")
    if b.i == 0 or b.o == 0: warn.append("bank flows missing in or out -> UC1 limited")
    return q.sales > 0 and days >= 60, (f"{pd.Timestamp(q.start).date()} -> {pd.Timestamp(q.end).date()} ({days} d), "
        f"{q.sales} sales, {q.purchases} purchases, {q.rejected} rejected, {q.deposits} deposits, {q.platforms} platforms"
        + (f" | WARN: {'; '.join(warn)}" if warn else ""))


def as_of_date():
    from src import db
    end = pd.Timestamp(db.query_df("SELECT max(date) AS d FROM bank_movements").d.iloc[0])
    return (end - pd.Timedelta(days=45)).normalize()


# ------------------------------------------------------------------ 3. the 6 agents
def t_uc(name, checks):
    def run():
        from src.usecases import USE_CASES
        out = USE_CASES[name](AS_OF)
        problems = [msg for cond, msg in checks(out) if not cond]
        summary = json.dumps(out, default=str, ensure_ascii=False)
        return not problems, ("; ".join(problems) + " | " if problems else "") + summary[:260] + "..."
    return run


def c_cash(o):
    p = o["projection"]; s, c, f = (p[k]["min_balance"] for k in p)
    from src.usecases import risk_level
    return [(s <= c <= f, "scenarios not ordered"),
            (o["rule_level"] == risk_level(p["stress (in q10, out q90)"]["days_to_breach"]), "level not from ladder")]


def c_rej(o):
    return [(len(o["platforms"]) > 0, "no platform"),
            (all(0 <= x["forecast_rate_q50"] <= 1 for x in o["platforms"]), "rate outside [0,1]")]


def c_fraud(o):
    return [(o["n_suppliers_scored"] > 0, "no supplier scored"),
            (len(o["suppliers_flagged"]) <= max(3, 0.25 * o["n_suppliers_scored"]), "flags too many suppliers")]


def c_vat(o):
    v = o["vat_payments"][0]["vat_due_eur"]
    return [(v["low"] <= v["central"] <= v["high"], "low/central/high not ordered")]


def c_sig(o):
    c = o["forecast"]["central (q50)"]
    return [(c["revenue"] and c["revenue"] > 0, "zero revenue forecast"),
            (c["gross_margin"] >= c["value_added"] >= c["ebitda_ebe"], "SIG cascade inconsistent")]


def c_dep(o):
    q = o["expected_advance_receipts_next_28d"]
    return [(q["q10"] <= q["q50"] <= q["q90"], "quantiles not ordered")]


# ------------------------------------------------------------------ 4. evaluation
def t_backtest():
    from src.evaluation import rolling_backtest, summarize
    s = summarize(rolling_backtest(2))
    return True, s.to_string(index=False).replace("\n", "\n        ")


def t_storage():
    from src import db
    s = db.query_df("SELECT use_case, uniqExact(series_id) AS n FROM forecasts GROUP BY use_case")
    a = db.query_df("SELECT use_case, count() AS n FROM alerts GROUP BY use_case")
    return len(s) >= 6, f"forecasts: {dict(zip(s.use_case, s.n))} | alerts: {dict(zip(a.use_case, a.n))}"


# ------------------------------------------------------------------ 5. orchestrator (LLM)
def t_ask():
    from langfuse import get_client
    from src.agents import run
    out = run("Full health check: cash, rejections, fraud, VAT, margin, deposits", str(AS_OF.date()))
    get_client().flush()
    d = out["decision"]
    return d.get("risk_level") not in (None, "unknown"), (f"level={d.get('risk_level')} cost={out['cost_usd']}$ "
        f"latency={out['latency_s']}s trace={out['trace_id']} | {str(d.get('summary', d))[:200]}")


def t_ask_checks():
    from src import db
    run = db.query_df("SELECT * FROM agent_runs ORDER BY created_at DESC LIMIT 1").iloc[0]
    agents = list(db.query_df("SELECT agent FROM agent_outputs WHERE run_id = {r:String} ORDER BY created_at",
                              {"r": run.run_id}).agent)
    spec = {"cash_agent", "rejection_agent", "fraud_agent", "vat_agent", "sig_agent", "deposit_agent"}
    pr = []
    if not spec <= set(agents): pr.append(f"missing agents {sorted(spec - set(agents))}")
    if "drafter_agent" in agents and ("critic_agent" not in agents or agents.index("critic_agent") > agents.index("drafter_agent")):
        pr.append("drafter ran before critic")
    if run.risk_level not in (run.rule_level, "needs_human_review"): pr.append(f"level {run.risk_level} != rule {run.rule_level}")
    acts = db.query_df("SELECT status, count() AS n FROM pending_actions FINAL WHERE run_id = {r:String} GROUP BY status",
                       {"r": run.run_id})
    if len(acts) and not set(acts.status) <= {"awaiting_approval", "approved_sandbox", "rejected_by_human"}:
        pr.append("unexpected action status")
    if not run.trace_id: pr.append("no Langfuse trace id")
    return not pr, ("; ".join(pr) + " | " if pr else "") + f"agents called: {agents} | actions: {acts.to_dict('records')}"


if __name__ == "__main__":
    llm = "--llm" in sys.argv
    print("=== 1. Connections ===")
    ch = step("ClickHouse reachable", t_clickhouse)
    step("Langfuse keys valid", t_langfuse)
    step("Mistral key + model id", t_mistral)
    step("Timestral loads and forecasts", t_timestral)
    if not ch:
        print("\nClickHouse unreachable: fix .env / network (phone hotspot), then rerun."); sys.exit(1)
    print("\n=== 2. Data contract ===")
    if not step("Tables einvoices + bank_movements with contract columns", t_contract):
        print("\nData contract not met: send the output above (and SHOW TABLES) to fix with views."); sys.exit(1)
    step("Data coverage", t_data_quality)
    from src import db
    db.init_tables()
    AS_OF = as_of_date()
    print(f"\n=== 3. The 6 specialist agents (as_of {AS_OF.date()}) ===")
    for label, name, chk in [("UC1 cash_agent", "cash", c_cash), ("UC2 rejection_agent", "rejections", c_rej),
                             ("UC3 fraud_agent", "fraud", c_fraud), ("UC4 vat_agent", "vat", c_vat),
                             ("UC5 sig_agent", "sig", c_sig), ("UC6 deposit_agent", "deposits", c_dep)]:
        step(label, t_uc(name, chk))
    print("\n=== 4. Evaluation & storage ===")
    step("Rolling backtest (2 windows) vs naive", t_backtest)
    step("Forecasts and alerts stored in ClickHouse", t_storage)
    if llm:
        print("\n=== 5. Orchestrator (Mistral Large + critic + drafter + Langfuse) ===")
        if step("Full run (ask)", t_ask):
            step("Run respects the rules (agents, critic before drafter, level, sandbox, trace)", t_ask_checks)
    n = sum(ok for _, ok in RES)
    print(f"\n{n}/{len(RES)} PASS" + ("" if llm else "   (add --llm to also test the orchestrator)"))