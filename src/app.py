"""Factur-Ahead CLI.
  python -m src.app init                          # create output tables
  python -m src.app check                         # data contract check
  python -m src.app uc cash --as-of 2026-11-01    # run one use case alone (cash|rejections|fraud|vat|sig|deposits)
  python -m src.app backtest-rolling --n 5        # rule 4: several unseen windows vs seasonal-naive
  python -m src.app holdout                       # ONCE at the end: last HOLDOUT_DAYS
  python -m src.app ask --as-of 2026-11-01 "Full health check: cash, rejections, fraud, VAT, margin, deposits"
  python -m src.app approve                       # human approval of drafted actions (rule 5)
"""
import argparse, json
import pandas as pd
from . import db

CONTRACT = {
    "einvoices": ["invoice_id", "direction", "doc_type", "counterparty_id", "counterparty_siren", "platform",
                  "category", "issue_date", "due_date", "paid_date", "amount_ht", "vat_rate", "amount_tva",
                  "amount_ttc", "prepaid_amount", "amount_due", "is_rejected", "reject_reason", "related_invoice_id",
                  "iban", "status"],
    "bank_movements": ["movement_id", "date", "flow", "counterparty_id", "amount", "invoice_id", "label"],
}


def cmd_check(_):
    for t, cols in CONTRACT.items():
        if not db.table_exists(t):
            print(f"MISSING table {t}"); continue
        have = set(db.query_df(f"SELECT name FROM system.columns WHERE database = currentDatabase() AND table = '{t}'").name)
        miss = [c for c in cols if c not in have]
        n = db.query_df(f"SELECT count() AS n FROM {t}").n.iloc[0]
        print(f"{t}: {n:,} rows | " + ("OK" if not miss else f"MISSING columns {miss}"))


def cmd_uc(a):
    from .usecases import USE_CASES
    print(json.dumps(USE_CASES[a.name](a.as_of), indent=2, default=str, ensure_ascii=False))


def cmd_backtest_rolling(a):
    from .evaluation import rolling_backtest, summarize
    bt = rolling_backtest(a.n)
    print(bt[["cutoff", "variable", "wape_timestral", "wape_naive", "coverage_q10_q90"]].round(3).to_string(index=False))
    print("\nSummary:\n" + summarize(bt).to_string(index=False))


def cmd_holdout(_):
    from .evaluation import holdout
    print(holdout()[["cutoff", "variable", "wape_timestral", "wape_naive", "coverage_q10_q90"]].round(3).to_string(index=False))


def cmd_ask(a):
    from langfuse import get_client
    from .agents import run
    out = run(a.question, a.as_of)
    get_client().flush()
    print(json.dumps(out, indent=2, ensure_ascii=False, default=str))


def cmd_approve(_):
    pend = db.query_df("SELECT * FROM pending_actions FINAL WHERE status = 'awaiting_approval' ORDER BY created_at")
    if pend.empty:
        print("No action awaiting approval.")
    for _, r in pend.iterrows():
        print(f"\n[{r.level}] {r.use_case} {r.action_type} -> {r.target}\n{r.draft}")
        ok = input("Approve? (y/n) ").strip().lower() == "y"
        r = r.copy()
        r["status"] = "approved_sandbox" if ok else "rejected_by_human"     # nothing is actually sent
        r["created_at"] = pd.Timestamp.now()
        db.insert_df("pending_actions", pd.DataFrame([r]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init"); sub.add_parser("check"); sub.add_parser("holdout"); sub.add_parser("approve")
    u = sub.add_parser("uc"); u.add_argument("name", choices=["cash", "rejections", "fraud", "vat", "sig", "deposits"])
    u.add_argument("--as-of", required=True)
    r = sub.add_parser("backtest-rolling"); r.add_argument("--n", type=int, default=5)
    k = sub.add_parser("ask"); k.add_argument("--as-of", required=True); k.add_argument("question")
    a = ap.parse_args()
    {"init": lambda _: (db.init_tables(), print("tables ok")), "check": cmd_check, "uc": cmd_uc,
     "backtest-rolling": cmd_backtest_rolling, "holdout": cmd_holdout, "ask": cmd_ask,
     "approve": cmd_approve}[a.cmd](a)
