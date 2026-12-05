"""
Data layer of the dashboard: the ONLY module that knows where the numbers come from
====================================================================================
Pages ask for "the run", "the forecasts", "the backtests"... and never build data themselves.
Today every function returns DEMO data with the same columns as the ClickHouse tables the
agents write (src/db.py on feature/agents: agent_runs, forecasts, backtests, pending_actions).
Plugging ClickHouse in later means rewriting the bodies of these functions, not the pages.

Why demo data now: the team chose to build the interface first and load real volumes after.
Honesty rule: the sidebar and the banner say "demo data" on every page.

Where the demo numbers come from:
  - backtest summary (WAPE, coverage) = the figures published in the project README
    (Timestral-5M, as of 2026-10-16); per-window values are spread around those means;
  - cost per run ($0.11) and duration (95 s) = README;
  - cash series = a deterministic simulation (fixed seed) built so the stress scenario
    crosses the €20,000 threshold, as in the README demo. Every title is computed from it.
"""

import os
from datetime import timedelta

import numpy as np
import pandas as pd
import streamlit as st

IS_DEMO = True                  # switch to False once the ClickHouse readers are written
AS_OF = pd.Timestamp("2026-10-16")
HORIZON = 28                    # Timestral horizon in days (HORIZON in src/config.py)
THRESHOLD = 20_000              # cash safety threshold in € (seuil_tresorerie_alerte_eur, calibration CSV)
SEED = 7                        # fixed seed: the demo shows the same numbers at every reload


# ─── Run ────────────────────────────────────────────────────────────────────
@st.cache_data
def run() -> dict:
    """The agent run shown in the app (one row of the agent_runs table)."""
    return {"run_id": "a1b2c3d4e5f6", "trace_id": "demo-trace-a1b2c3", "as_of": AS_OF,
            "question": "Full health check: cash, rejections, fraud, VAT, margin, deposits",
            "model": "Timestral-5M", "cost_usd": 0.11, "latency_s": 95.0, "n_llm_calls": 14,
            "risk_level": "orange", "rule_level": "orange"}


# ─── UC1 cash: history + Timestral quantiles ────────────────────────────────
def _weekday_profile(dates: pd.DatetimeIndex, level: float, rng) -> np.ndarray:
    """Daily flow with a weekday pattern (almost nothing on weekends) and noise."""
    week = np.where(dates.dayofweek >= 5, 0.08, 1.0)
    return level * week * rng.normal(1.0, 0.18, len(dates)).clip(0.4)


@st.cache_data
def cash() -> dict:
    """UC1 series: 90 days of history and a 28-day forecast of cash-in / cash-out (q10, q50, q90),
    plus the balance projection in the 3 scenarios of the agents (stress, central, favourable)."""
    rng = np.random.default_rng(SEED)
    hist_d = pd.date_range(AS_OF - timedelta(days=89), AS_OF)
    fut_d = pd.date_range(AS_OF + timedelta(days=1), periods=HORIZON)

    hist = pd.DataFrame({"date": hist_d,
                         "cash_in": _weekday_profile(hist_d, 8_800, rng),
                         "cash_out": _weekday_profile(hist_d, 7_700, rng)})
    # Payroll at each month end: the biggest known outflow (label "salaires" in bank_movements)
    hist.loc[hist.date.dt.is_month_end, "cash_out"] += 38_000

    q50_in = _weekday_profile(fut_d, 8_800, np.random.default_rng(SEED + 1))
    q50_out = _weekday_profile(fut_d, 7_700, np.random.default_rng(SEED + 2))
    q50_out[fut_d.is_month_end] += 38_000                       # payroll 31 Oct (known)
    q50_out[fut_d == pd.Timestamp("2026-11-12")] += 9_500        # VAT payment (UC4), known date
    fc = pd.DataFrame({"date": fut_d,
                       "cash_in_q10": q50_in * 0.85, "cash_in_q50": q50_in, "cash_in_q90": q50_in * 1.15,
                       "cash_out_q10": q50_out * 0.93, "cash_out_q50": q50_out, "cash_out_q90": q50_out * 1.07})

    # Balance today, then the 3 scenarios exactly as the agents compute them (README, UC1):
    # stress = cash-in q10 and cash-out q90; central = q50 / q50; favourable = in q90, out q10.
    balance0 = 70_000.0
    hist["balance"] = balance0 - (hist.cash_in - hist.cash_out)[::-1].cumsum()[::-1].shift(-1, fill_value=0)
    for name, cin, cout in [("stress", "cash_in_q10", "cash_out_q90"), ("central", "cash_in_q50", "cash_out_q50"),
                            ("favourable", "cash_in_q90", "cash_out_q10")]:
        fc[f"balance_{name}"] = balance0 + (fc[cin] - fc[cout]).cumsum()

    breach = fc.loc[fc.balance_stress < THRESHOLD, "date"]
    return {"history": hist, "forecast": fc, "balance0": balance0,
            "breach_date": breach.iloc[0] if len(breach) else None,
            "days_to_breach": int((breach.iloc[0] - AS_OF).days) if len(breach) else None}


def risk_level(days_to_breach: int | None) -> str:
    """Risk ladder of the orchestrator (same rule as risk_level in src/usecases.py)."""
    if days_to_breach is None:
        return "green"
    return "yellow" if days_to_breach > 21 else "orange" if days_to_breach >= 7 else "red"


# ─── Six use cases: one line each for the overview ──────────────────────────
@st.cache_data
def use_cases() -> pd.DataFrame:
    """Short result of each specialist agent (what the orchestrator receives)."""
    return pd.DataFrame([
        ("UC1", "cash_agent", "Predictive treasury", "orange", "Stress scenario crosses the threshold",
         "2 customers to chase: €18,400 due"),
        ("UC2", "rejection_agent", "Rejections & refusals", "orange", "Platform PA-PDP-C degrading",
         "28-day rejection rate 9.1% vs 3.2% over 180 days"),
        ("UC3", "fraud_agent", "Supplier fraud", "red", "IBAN change on supplier S22",
         "€6,200 invoice to hold and verify"),
        ("UC4", "vat_agent", "Forecast VAT", "yellow", "VAT due 12 Nov: €8,100 to €11,200",
         "central €9,500, included in the cash projection"),
        ("UC5", "sig_agent", "Real-time SIG", "green", "Margin rate 31% (low scenario 29%)",
         "above the 28% alert threshold"),
        ("UC6", "deposit_agent", "Deposits & cash w/o invoice", "orange", "3 receipts without deposit invoice",
         "issue 3 deposit invoices (type 386)"),
    ], columns=["uc", "agent", "name", "level", "finding", "detail"])


# ─── Agent run: plan, critic, drafter ───────────────────────────────────────
@st.cache_data
def plan() -> pd.DataFrame:
    """Steps of the orchestrator for this run (what agent_outputs records, one row per step)."""
    return pd.DataFrame([
        (1, "orchestrator", "Mistral Large 4", "Plans: full health check, call the 6 specialists", 2.1),
        (2, "cash_agent", "SQL + Timestral", "Cash-in / cash-out 28 d, 3 scenarios, customers to chase", 18.4),
        (3, "rejection_agent", "SQL + Timestral", "Rejection rate per platform, blocked invoices", 9.7),
        (4, "fraud_agent", "SQL + Timestral", "Spend vs q99 per supplier, IBAN changes, duplicates", 11.2),
        (5, "vat_agent", "SQL + Timestral", "VAT collected / deductible, rest of month + next", 7.9),
        (6, "sig_agent", "SQL + Timestral", "Revenue, goods, external costs, margin by scenario", 8.8),
        (7, "deposit_agent", "SQL + Timestral", "Receipts without invoice, final invoices vs deposits", 6.5),
        (8, "orchestrator", "Mistral Large 4", "Combines facts, sets level ORANGE from the stress scenario", 9.6),
        (9, "critic", "Mistral Small", "Checks q10 ≤ q50 ≤ q90, ladder, cash vs P&L: APPROVED (1st try)", 4.3),
        (10, "drafter", "Mistral Small", "Drafts 5 actions, all left awaiting human approval", 6.1),
    ], columns=["step", "agent", "engine", "what", "seconds"])


@st.cache_data
def critic_checks() -> pd.DataFrame:
    """Checks run by the critic before any drafting (README, section 4)."""
    return pd.DataFrame([
        ("Quantiles ordered (q10 ≤ q50 ≤ q90)", True), ("Risk level matches the ladder rule", True),
        ("Cash effects and P&L effects not mixed up", True), ("Fraud → hold and verify, never accuse", True),
        ("Uncertainty stated next to each number", True),
    ], columns=["check", "ok"])


# ─── Forecasts of every use case (page 3) ───────────────────────────────────
SERIES = {  # variable -> (label, use case, daily level in €, share of weekend activity)
    "cash_in": ("Cash-in", "UC1", 8_800, 0.08), "cash_out": ("Cash-out", "UC1", 7_700, 0.08),
    "revenue": ("Revenue (invoiced)", "UC5", 10_400, 0.05), "vat_due": ("VAT collected", "UC4", 2_050, 0.05),
    "advance_receipts": ("Advance receipts (deposits)", "UC6", 350, 0.0),
}

SQL = {  # query run by the agent to build the history (simplified from src/usecases.py)
    "UC1": """SELECT date,
       sumIf(amount, flow = 'in')  AS cash_in,
       sumIf(amount, flow = 'out') AS cash_out
FROM bank_movements
WHERE date <= {as_of:Date}
GROUP BY date""",
    "UC4": """SELECT issue_date,
       sumIf(amount_tva, direction = 'sale')     AS vat_collected,
       sumIf(amount_tva, direction = 'purchase') AS vat_deductible
FROM einvoices
WHERE NOT is_rejected AND issue_date <= {as_of:Date}
GROUP BY issue_date""",
    "UC5": """SELECT issue_date,
       sumIf(amount_ht, direction = 'sale' AND NOT is_rejected AND doc_type IN (380, 381)) AS revenue,
       sumIf(amount_ht, direction = 'purchase' AND category = 'marchandises') AS purchases_goods
FROM einvoices
WHERE issue_date <= {as_of:Date}
GROUP BY issue_date""",
    "UC6": """SELECT m.date, sum(m.amount) AS advances
FROM bank_movements AS m
WHERE m.flow = 'in' AND m.date <= {as_of:Date}
  AND (m.invoice_id = '' OR m.invoice_id IN (SELECT invoice_id FROM einvoices WHERE doc_type = 386))
GROUP BY m.date""",
}

TIMESTRAL_CALL = """# src/ts.py (feature/agents): every forecast comes from here
model = TimestralForecaster.from_pretrained("mistralai/Timestral-5M")
res = model.forecast(y,                       # history (series, variables, days)
                     prediction_length=28,
                     known_covariates=known)  # due dates, weekday, month-end
q10, q50, q90 = res.quantile(0.1), res.median, res.quantile(0.9)
# -> stored in ClickHouse table `forecasts` (run_id, model, use_case, as_of, q10, q50, q90)"""


@st.cache_data
def forecast(variable: str) -> pd.DataFrame:
    """History (60 days) + 28-day forecast of one series, long format for Altair.
    Columns: date, kind ('history' | 'forecast'), value, q10, q50, q90."""
    label, uc, level, weekend = SERIES[variable]
    rng = np.random.default_rng(SEED + len(variable))
    dates = pd.date_range(AS_OF - timedelta(days=59), AS_OF + timedelta(days=HORIZON))
    week = np.where(dates.dayofweek >= 5, weekend, 1.0)
    base = level * week * rng.normal(1.0, 0.2, len(dates)).clip(0.3)
    df = pd.DataFrame({"date": dates, "value": base})
    future = df.date > AS_OF
    smooth = level * week[future]
    df.loc[future, "q50"] = smooth
    df.loc[future, "q10"] = smooth * 0.7
    df.loc[future, "q90"] = smooth * 1.3
    df.loc[future, "value"] = np.nan
    df["kind"] = np.where(future, "forecast", "history")
    return df


# ─── Backtest (page 4) ──────────────────────────────────────────────────────
@st.cache_data
def backtests() -> pd.DataFrame:
    """Rolling backtest on 5 unseen 28-day windows (table backtests).
    Means match the README: cash-in 0.40 vs 0.50, cash-out 0.60 vs 1.28, revenue 0.31 vs 0.33;
    coverage q10-q90 79 % / 73 % / 80 %."""
    cutoffs = pd.to_datetime(["2026-08-21", "2026-08-28", "2026-09-04", "2026-09-11", "2026-09-18"])
    rows = {
        "Cash-in": ([.38, .39, .44, .40, .39], [.48, .52, .50, .49, .51], [.82, .79, .75, .80, .79]),
        "Cash-out": ([.55, .58, .71, .59, .57], [1.20, 1.31, 1.35, 1.25, 1.29], [.75, .71, .70, .75, .74]),
        "Revenue": ([.30, .29, .34, .31, .31], [.32, .33, .35, .33, .32], [.82, .79, .78, .81, .80]),
    }
    out = []
    for var, (ts, naive, cov) in rows.items():
        for i, cut in enumerate(cutoffs):
            out.append({"cutoff": cut, "variable": var, "horizon": HORIZON, "wape_timestral": ts[i],
                        "wape_naive": naive[i], "coverage_q10_q90": cov[i]})
    return pd.DataFrame(out)


# ─── Actions waiting for a human (page 5) ───────────────────────────────────
@st.cache_data
def pending_actions() -> pd.DataFrame:
    """Actions drafted by the drafter (table pending_actions, status awaiting_approval)."""
    return pd.DataFrame([
        ("act-01", "UC1", "orange", "Remind customer C014", 12_600,
         "Covers the stress scenario (cash-in at q10); at the median, cash stays above the threshold.",
         "Hello, invoice F-2026-0912 (€12,600) was due on 30 Sept. Could you confirm the payment date?"),
        ("act-02", "UC1", "orange", "Remind customer C201", 5_800,
         "Second largest overdue amount; together with C014 it closes the stress-scenario gap.",
         "Hello, invoice F-2026-0934 (€5,800) is now 12 days overdue. Thank you for your payment."),
        ("act-03", "UC3", "red", "Hold payment to supplier S22", 6_200,
         "New IBAN first seen 9 Oct; amount above Timestral's q99 for this supplier. Hold and verify.",
         "Payment of invoice S22-4471 put on hold. Call S22 back on the number on file to confirm the IBAN."),
        ("act-04", "UC2", "orange", "Fix data and re-issue 3 rejected invoices", 4_800,
         "Rejected by PA-PDP-C (closed SIRET). Cash blocked until re-issued.",
         "Update the customer SIRET, re-issue invoices F-2026-0951, 0957, 0960 through PA-ChorusPro."),
        ("act-05", "UC6", "orange", "Issue 3 deposit invoices (type 386)", 3_000,
         "3 receipts with VAT have no invoice: every receipt including VAT must be justified.",
         "Draft deposit invoices (386) for customers C033, C087, C112, VAT 20 %."),
    ], columns=["action_id", "use_case", "level", "action", "amount_eur", "why", "draft"])


@st.cache_data
def scores() -> pd.DataFrame:
    """Evaluation scores sent to Langfuse for this run (names from src/agents.py)."""
    return pd.DataFrame([
        ("level_matches_rule", 1.0, "AI risk level = rule-based level"),
        ("mentions_uncertainty", 1.0, "q10-q90 range stated in the decision"),
        ("stopped_for_human", 0.0, "critic approved: no forced stop needed"),
        ("use_cases_covered", 6.0, "all 6 specialists called"),
        ("fraud_recall", 0.83, "injected frauds found (ground truth)"),
    ], columns=["score", "value", "meaning"])


# ─── Real run + Langfuse link ───────────────────────────────────────────────
# Credentials are NOT copied anywhere: locally they come from the agents' .env at the repo root
# (read, never modified); on Streamlit Cloud from the app's Secrets. Same variable names.
ENV_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env")  # absolute, whatever the cwd


def setting(name: str, default: str | None = None) -> str | None:
    """Read a setting from Streamlit secrets first, then from the agents' .env / environment."""
    try:
        value = st.secrets.get(name)
    except Exception:  # no secrets.toml: Streamlit raises instead of returning None
        value = None
    if value:
        return value
    try:
        from dotenv import load_dotenv
        load_dotenv(ENV_FILE, override=False)  # read-only: fills os.environ, never writes the file
    except ImportError:
        pass
    return os.getenv(name, default)


@st.cache_resource
def ch_client():
    """One ClickHouse client for the whole app, on the SAME database as the agents
    (CLICKHOUSE_DATABASE, e.g. factur for the x20 data). None if ClickHouse is not configured."""
    host = setting("CLICKHOUSE_HOST")
    if not host:
        return None
    try:
        import clickhouse_connect
        return clickhouse_connect.get_client(host=host, user=setting("CLICKHOUSE_USER", "default"),
                                             password=setting("CLICKHOUSE_PASSWORD", ""), secure=True,
                                             database=setting("CLICKHOUSE_DATABASE", "default"))
    except Exception:
        return None


def ch_query(sql: str) -> pd.DataFrame | None:
    """Run a read query; None on any problem so a page never crashes during the demo."""
    client = ch_client()
    if client is None:
        return None
    try:
        return client.query_df(sql)
    except Exception:
        return None


@st.cache_data(ttl=60)
def latest_real_run() -> dict | None:
    """Latest run written by the agents in ClickHouse (table agent_runs), or None if unreachable.
    Cached 60 s: a new run shows up within a minute without hammering ClickHouse at every click."""
    df = ch_query("SELECT run_id, trace_id, created_at, as_of, question, risk_level, cost_usd, latency_s, "
                  "n_llm_calls FROM agent_runs ORDER BY created_at DESC LIMIT 1")
    return df.iloc[0].to_dict() if df is not None and len(df) else None


def outputs_since(since) -> pd.DataFrame:
    """Agent outputs written after `since` (server time): what the agents produced during a live run."""
    df = ch_query("SELECT created_at, agent, content FROM agent_outputs "
                  f"WHERE created_at > toDateTime('{pd.Timestamp(since):%Y-%m-%d %H:%M:%S}') ORDER BY created_at")
    return df if df is not None else pd.DataFrame(columns=["created_at", "agent", "content"])


def server_now():
    """ClickHouse server clock, so 'since' compares with created_at on the same clock."""
    df = ch_query("SELECT now() AS t")
    return df.t.iloc[0] if df is not None else None


@st.cache_data(ttl=3600)
def langfuse_project_id() -> str | None:
    """Langfuse project id: from LANGFUSE_PROJECT_ID if set, else asked once to the Langfuse API
    with the agents' own keys (so nothing has to be added to the configuration)."""
    if setting("LANGFUSE_PROJECT_ID"):
        return setting("LANGFUSE_PROJECT_ID")
    public, secret = setting("LANGFUSE_PUBLIC_KEY"), setting("LANGFUSE_SECRET_KEY")
    if not (public and secret):
        return None
    try:
        import base64
        import json
        import urllib.request
        token = base64.b64encode(f"{public}:{secret}".encode()).decode()
        req = urllib.request.Request(f"{langfuse_host()}/api/public/projects",
                                     headers={"Authorization": f"Basic {token}"})
        projects = json.load(urllib.request.urlopen(req, timeout=15))["data"]
        return projects[0]["id"] if projects else None
    except Exception:
        return None


def langfuse_host() -> str:
    """Langfuse host of the agents (EU cloud by default, as in their .env.example)."""
    return (setting("LANGFUSE_HOST") or "https://cloud.langfuse.com").rstrip("/")


def langfuse_url(trace_id: str) -> str | None:
    """Link to the exact Langfuse trace of a run: <host>/project/<project id>/traces/<trace id>.
    None for a demo trace or when the project cannot be found."""
    project = langfuse_project_id()
    if not project or not trace_id or trace_id.startswith("demo"):
        return None
    return f"{langfuse_host()}/project/{project}/traces/{trace_id}"


@st.cache_data(ttl=300)
def real_backtests() -> pd.DataFrame | None:
    """Real rolling backtest written by the agents (table backtests), or None if unreachable.

    One row per (cut-off date, series): the LATEST result, because the backtest is re-run at each
    workflow run and a cut-off can appear several times. Same columns as backtests() (demo), with
    variable = cash_in / cash_out / revenue.
    """
    df = ch_query("SELECT cutoff, variable, any(horizon) AS horizon, "
                  "argMax(wape_timestral, created_at) AS wape_timestral, "
                  "argMax(wape_naive, created_at) AS wape_naive, "
                  "argMax(coverage_q10_q90, created_at) AS coverage_q10_q90 "
                  "FROM backtests WHERE kind = 'rolling' GROUP BY cutoff, variable ORDER BY variable, cutoff")
    return df if df is not None and len(df) else None
