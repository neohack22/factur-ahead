# Factur-Ahead

**From French e-invoices to early warnings and costed decisions, before the problem shows up.**

Built at **Ahead of Time** (Mistral AI × ClickHouse hackathon, Paris, 5 December 2026), open track.

![Factur-Ahead workflow](docs/factur_ahead_workflow.png)

---

## Table of contents
1. [The problem](#1-the-problem)
2. [Our solution](#2-our-solution)
3. [Architecture](#3-architecture)
4. [The six use cases and their agents](#4-the-six-use-cases-and-their-agents)
5. [End-to-end workflow](#5-end-to-end-workflow)
6. [Results](#6-results)
7. [Data](#7-data)
8. [Repository structure](#8-repository-structure)
9. [Setup](#9-setup)
10. [How to run](#10-how-to-run)
11. [Testing and verification](#11-testing-and-verification)
12. [Observability with Langfuse](#12-observability-with-langfuse)
13. [Hackathon rules compliance](#13-hackathon-rules-compliance)
14. [Limitations and next steps](#14-limitations-and-next-steps)

---

## 1. The problem

Since **1 September 2026**, every French company must be able to **receive** electronic invoices; large companies and mid-caps must also **issue** them, and SMEs follow in September 2027. Invoices now flow in structured form (Factur-X, UBL, CII) through approved platforms (*plateformes agréées*, PA), with lifecycle statuses (submitted, rejected, refused, approved, paid).

Companies now have all their invoicing data **in real time**, yet they still use it **looking backwards**:

- a **rejected or refused invoice** is noticed when the customer does not pay;
- a **late payment** shows up at month-end, when the cheap options to cover the cash gap are gone;
- a **supplier fraud** (IBAN change, duplicate invoice) is found after the money has left;
- **VAT** to pay, **margin** and **EBITDA** (*SIG: marge, valeur ajoutée, EBE*) are computed once a month or once a year;
- **deposits received without a deposit invoice** break the rule that every receipt including VAT must be justified by an invoice.

A profitable SME can still go under for lack of cash.

## 2. Our solution

**Factur-Ahead** is a multi-agent co-pilot that turns e-invoicing flows into **forecasts**, **alerts** and **costed decisions**:

1. **Timestral** forecasts the next 28 days (cash-in, cash-out, revenue, rejections, VAT, advance receipts) with a **range** (q10 / q50 / q90), not a single number.
2. **Six specialist agents** query ClickHouse in SQL and call Timestral, one per use case.
3. **Mistral Large 4** orchestrates them, sets the risk level from the stress scenario and proposes the cheapest action that removes each risk.
4. A **critic** must approve the analysis before a **drafter** writes any action.
5. A **human** approves or rejects each action: nothing is ever sent automatically.
6. Everything is **stored in ClickHouse** and **traced in Langfuse** (spans, scores, cost per run).

> *The earlier you see it, the cheaper the fix.*

## 3. Architecture

![Architecture](docs/factur_ahead_architecture.png)

```mermaid
flowchart TB
    Q["CFO question / daily check<br/>+ as_of date"] --> O
    O["ORCHESTRATOR<br/>Mistral Large 4<br/>plans, delegates, decides"]
    O <--> A1["UC1 cash_agent<br/>predictive treasury"]
    O <--> A2["UC2 rejection_agent<br/>rejections & platforms"]
    O <--> A3["UC3 fraud_agent<br/>supplier fraud & anomalies"]
    O <--> A4["UC4 vat_agent<br/>forecast VAT"]
    O <--> A5["UC5 sig_agent<br/>margin, value added, EBITDA"]
    O <--> A6["UC6 deposit_agent<br/>deposits & cash without invoice"]
    O --> C["CRITIC (Mistral Small)<br/>must approve"]
    C -- ok --> D["DRAFTER (Mistral Small)<br/>costed actions"]
    C -- rejected twice --> S["STOP: needs_human_review"]
    D --> H["HUMAN APPROVAL<br/>sandbox, nothing sent"]
    CH[("ClickHouse<br/>e-invoices, bank movements<br/>forecasts, alerts, actions, runs")]
    A1 & A2 & A3 & A4 & A5 & A6 <--> CH
    T["Timestral<br/>q10 / q50 / q90"] --- A1 & A2 & A3 & A4 & A5 & A6
    LF["Langfuse<br/>1 trace per run, 1 span per agent<br/>scores + cost per run"]
    O -.-> LF
```

| Component | Role | Implementation |
|---|---|---|
| **Timestral** (Mistral) | Every forecast and anomaly score: zero-shot, multivariate, known-future covariates (amounts falling due, weekday, month-end), 21 quantiles | `src/ts.py` |
| **ClickHouse** | Input data, aggregations in SQL (thousands of series), storage of every forecast (timestamp, model size, use case), alerts, agent outputs, actions, runs | `src/db.py`, `src/usecases.py` |
| **Mistral Large 4** | Orchestrator with tool calling: plans which agents to call, combines their facts, decides | `src/agents.py` |
| **Mistral Small** | Critic (consistency check, can block) and drafter (writes actions) | `src/agents.py` |
| **Langfuse** | Traces every LLM call and agent, scored evaluations, cost per run | `src/agents.py` |

Detailed view of every agent (what it reads in SQL, what Timestral forecasts, what it returns):

![Agents in detail](docs/factur_ahead_agents_detailed.png)

## 4. The six use cases and their agents

Each specialist agent follows the same pattern: **SQL on ClickHouse → Timestral forecast → facts** returned to the orchestrator, and stored in ClickHouse.

| | Agent | Real problem since the reform | What Timestral forecasts | What the agent recommends |
|---|---|---|---|---|
| **UC1** | `cash_agent` · Predictive treasury | "Paid" statuses and due dates are available, but cash forecasting is still done by hand in Excel | Daily cash-in and cash-out for 28 days, with the **already-known due dates** as future covariates; collections per customer (hundreds of series) | Remind customer X, defer supplier Y, factoring or credit line, with amount and date. Three scenarios: stress (cash-in q10, cash-out q90), central, favourable |
| **UC2** | `rejection_agent` · Rejections & refusals | Many platforms are rated unreliable; closed SIRET, missing mandatory mentions: the invoice is blocked, so is the payment | Rejection rate per approved platform (PA) | Fix the customer's data, call before the due date, escalate to a degrading platform; cash blocked by rejected invoices not yet re-issued |
| **UC3** | `fraud_agent` · Supplier fraud & anomalies | Fake suppliers, IBAN changes, duplicates and abnormal amounts hide in the volume of received invoices | Anomaly score: actual supplier spend above Timestral's q99 (with a robust floor for sparse series) + SQL rules (IBAN change, duplicates, 8× outliers) | Hold the payment pending verification, call the supplier back on a known number; never accuse, always a human check |
| **UC4** | `vat_agent` · Forecast VAT | Invoicing and e-reporting data feed the tax administration: VAT due is known earlier but rarely anticipated in cash planning | VAT collected and deductible for the rest of the month and the next month | Provision the VAT (low / central / high) for the payment date; alert if the payment pushes cash below the threshold |
| **UC5** | `sig_agent` · Real-time SIG | Management balances are computed once a year while sales and purchase invoices are available every day | Revenue, purchases of goods and external costs for 28 days | Gross margin, margin rate, value added, EBITDA by scenario; alert if the margin rate falls below 28 % in the low scenario; renegotiate the supplier driving costs |
| **UC6** | `deposit_agent` · Deposits & cash without invoice | A deposit must be invoiced (use case 20, type 386); the final invoice must deduct it (use case 21, BT-113); every receipt including VAT must be justified by an invoice | Advance receipts for 28 days | Issue the missing deposit invoice (386), correct the final invoice, or issue a deposit credit note (503), as a draft awaiting approval |

**Risk ladder** (from the stress scenario of UC1): 🟢 green = no breach within 28 days · 🟡 yellow = breach in more than 21 days · 🟠 orange = 7 to 21 days · 🔴 red = less than 7 days.

**Key distinction the agents enforce:** late payments hit **cash**; rejections, refusals and credit notes hit **revenue, margin, value added and EBITDA**.

## 5. End-to-end workflow

One command runs everything and prints a readable report:

```bash
python run_workflow.py --as-of 2026-10-16 --holdout
```

| Step | What happens | Where to see it |
|---|---|---|
| **1. Data** | Count of sales and purchase e-invoices, rejections, platforms, bank movements, period | Terminal, ClickHouse |
| **2. Evidence** | Rolling backtest: Timestral vs seasonal-naive on windows the model never saw | Terminal, `backtests` table |
| **3. Agents** | Mistral Large 4 calls the six specialist agents (in parallel), then the critic, then the drafter | Langfuse trace |
| **4. Decision** | Risk level, breach date (stress scenario), summary per use case, uncertainty (q10–q90) | Terminal |
| **5. Human approval** | Each drafted action is shown; the user answers `y` or `n`; nothing is sent | Terminal, `pending_actions` table |
| **6. Trace** | Forecasts stored (series per use case, model size), alerts raised, order of agents, Langfuse link | Terminal, ClickHouse, Langfuse |
| **7. Holdout** *(optional, once)* | Final test on the last 28 days, never used during development | Terminal, `backtests` table |

**Safety by design**
- The drafter is **technically blocked** until the critic approves.
- After **two critic rejections**, the run stops with `needs_human_review` and no action is drafted.
- Drafted actions are stored as `awaiting_approval`; approval only changes their status to `approved_sandbox` or `rejected_by_human`. **Nothing touches the real world.**
- The orchestrator never writes SQL: specialist agents run fixed, tested, read-only queries.

## 6. Results

Measured on the evaluation dataset (see [Data](#7-data)) with **Timestral-5M**, as of 2026-10-16.

**Forecast quality: rolling backtest on unseen windows vs seasonal-naive**

| Series | WAPE Timestral (mean) | WAPE Timestral (worst) | WAPE naive | Windows where Timestral beats naive | Actuals inside q10–q90 |
|---|---|---|---|---|---|
| Cash-in | **0.40** | 0.44 | 0.50 | **100 %** | 79 % |
| Cash-out | **0.60** | 0.71 | 1.28 | **100 %** | 73 % |
| Revenue | **0.31** | 0.34 | 0.33 | **100 %** | 80 % |

**Multi-agent run (Mistral Large 4 + 6 agents + critic + drafter)**
- All six specialist agents called; **critic ran before the drafter**; final risk level matches the rule-based level.
- Actions drafted and left **awaiting human approval**.
- **≈ $0.11 per full run**, ≈ 95 s, fully traced in Langfuse.

**Detection on injected ground truth** (evaluation dataset): `verify_agents.py specialists` checks that the rejection agent flags the degrading platform, that the fraud agent finds the injected IBAN change and frauds (recall and precision), and that the deposit agent finds the receipts without deposit invoice and the final invoices that ignore the deposit. Run it to reproduce the figures.

**Honest about the misses**
- The median rejection rate forecast by Timestral is close to 0 on sparse daily counts; the platform alert therefore also relies on the last 28 days vs the last 180 days.
- The fraud agent favours recall: it flags more suppliers than the true frauds, which is acceptable because the action is "hold and verify", never "accuse".
- Results above use the 5M model; the 209M model is a configuration switch (`TIMESTRAL_MODEL`).

## 7. Data

**Data contract.** The agents only depend on two tables, documented in [`DATA_CONTRACT.md`](DATA_CONTRACT.md):
- `einvoices`: one row per e-invoice, sales **and** purchases, with EN 16931 fields (doc type 380/381/386/503, issue/due/paid dates, HT/VAT/TTC, BT-113 prepaid amount, BT-115 amount due), approved platform, lifecycle status, rejection reason, related invoice, supplier IBAN;
- `bank_movements`: cash in and out, matched invoice (or none), label (payroll, VAT, deposit…).

Any source can feed them (Factur-X/CDAR files, ERP exports, bank statements), directly or through ClickHouse views.

**Evaluation dataset.** Real French e-invoices are confidential tax data and no public invoice-level dataset exists. The demo therefore uses a **synthetic French e-invoicing dataset** (allowed by the rules): about 12,500 invoices and 11,000 bank movements over two years, 300 customers, 60 suppliers, 5 fictitious approved platforms, French seasonality (August dip, year-end peak), VAT rates 20 / 10 / 5.5 %, deposits and final invoices, payroll and VAT payments. It includes **injected events with ground truth** (`injected_events` table): a degrading platform, supplier frauds (IBAN change, duplicate, amount spike), missing deposit invoices, final invoices ignoring the deposit. All SIREN, IBAN and platform names are fictitious.

**Context data.** Banque de France payment-delay indicators (`delays_bdf` table) are loaded to ground the payment-delay assumptions.

**Assumptions to state** (set in `.env`): starting cash balance, safety threshold, monthly payroll and taxes, VAT payment day, margin-rate threshold.

## 8. Repository structure

```
├── run_workflow.py          # the whole workflow in one command (demo)
├── run_all_tests.py         # all tests in one command (PASS/FAIL)
├── verify_agents.py         # functional checks against injected ground truth
├── load_test_data.py        # loads the evaluation dataset (never on real data: it replaces the tables)
├── make_test_data.py        # regenerates test_data/ (dummy dataset matching the data contract)
├── DATA_CONTRACT.md         # the two input tables the agents read
├── PITCH.md                 # problem, solution, pitch
├── sql/queries.sql          # queries to show in the ClickHouse console
├── docs/                    # diagrams
└── src/
    ├── config.py            # settings from .env
    ├── db.py                # ClickHouse access + output tables
    ├── ts.py                # Timestral wrapper (batching, quantiles, covariates)
    ├── usecases.py          # the 6 use cases: SQL + Timestral
    ├── agents.py            # orchestrator, specialist agents, critic, drafter, Langfuse
    ├── evaluation.py        # rolling backtest and holdout vs seasonal-naive
    ├── app.py               # CLI (init, check, uc, backtest-rolling, holdout, ask, approve)
    └── ui.py                # Gradio UI: live run, forecast bands, approval gate, backtest, alerts
```

## 9. Setup

Requirements: Python 3.10+, a ClickHouse Cloud service, a Mistral API key, a Langfuse project.

```bash
pip install -r requirements.txt
cp .env.example .env      # then fill in the values below
```

```ini
MISTRAL_API_KEY=...
MISTRAL_LARGE_MODEL=mistral-large-4
MISTRAL_SMALL_MODEL=mistral-small-latest

CLICKHOUSE_HOST=xxxx.<region>.clickhouse.cloud   # without https:// and without :8443
CLICKHOUSE_USER=default
CLICKHOUSE_PASSWORD=...

LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com

TIMESTRAL_MODEL=mistralai/Timestral-5M          # or mistralai/Timestral-209M
CASH_BALANCE_AT_AS_OF=500000                    # assumption, state it
TOP_CUSTOMERS=50
```

Notes:
- Timestral installs from the GitHub archive (`timestral @ https://github.com/mistralai/timestral/archive/refs/heads/main.zip`); the weights download on first use.
- The Mistral SDK must be **1.x** (`mistralai>=1.9,<2`); the code also handles reasoning-model responses (thinking + text chunks).
- Some networks block **port 8443** (ClickHouse HTTPS): use another network or a phone hotspot. Check with `Test-NetConnection <host> -Port 8443` (Windows).
- Never commit `.env`.

## 10. How to run

```bash
python -m src.app init                              # create output tables (safe)
python -m src.app check                             # check the data contract
python load_test_data.py                            # evaluation dataset only, never on real data
                                                    # (regenerate it with: python make_test_data.py)

python -m src.app uc cash --as-of 2026-10-16        # one use case alone: cash|rejections|fraud|vat|sig|deposits
python -m src.app backtest-rolling --n 5            # Timestral vs seasonal-naive
python -m src.app ask --as-of 2026-10-16 "Full health check: cash, rejections, fraud, VAT, margin, deposits"
python -m src.app approve                           # human approval (sandbox)
python -m src.app holdout                           # ONCE, at the end

python -m src.ui                                    # Gradio UI on http://127.0.0.1:7860
SHARE=1 python -m src.ui                            # same UI with a public link (Colab-friendly)

python run_workflow.py --as-of 2026-10-16 --holdout # everything, for the demo
```

The UI (`src/ui.py`, Gradio) is the one screen for the five-minute demo, in demo order: risk badge
(green/yellow/orange/red) with cost, latency and the Langfuse trace link of the last run → live multi-agent
run (question + as_of → decision with q10-q90 ranges and per-use-case detail) → Timestral forecast bands
(q10/q50/q90, read back from `forecasts`) → human approval gate on `pending_actions` → measured backtest vs
seasonal-naive → alerts (fraud, rejections, anomalies).

## 11. Testing and verification

```bash
python run_all_tests.py --llm        # 16 checks: connections, data contract, 6 agents, backtest, storage, orchestrator
python verify_agents.py specialists  # functional checks against injected ground truth
python verify_agents.py orchestrator # checks on the latest orchestrator run
```

`run_all_tests.py --llm` result: **16/16 PASS** (connections to ClickHouse, Langfuse, Mistral and Timestral; data contract; the six agents with consistency checks; rolling backtest; storage; full orchestrator run; rules respected: all agents called, critic before drafter, level consistent, actions in sandbox, Langfuse trace recorded).

## 12. Observability with Langfuse

Every run of the orchestrator produces **one trace** with:
- one span per specialist agent, plus the critic and the drafter;
- every Mistral call as a generation, with prompt, response, tokens and **cost**;
- **scores**: `level_matches_rule`, `mentions_uncertainty`, `stopped_for_human`, `use_cases_covered`, `fraud_recall` (when ground truth exists) and `cost_usd`.

The same information is mirrored in ClickHouse (`agent_runs`, `agent_outputs`) so it can be queried in SQL.

## 13. Hackathon rules compliance

| Rule | How Factur-Ahead complies |
|---|---|
| **Timestral does the forecasting** | Every forecast and anomaly score comes from `src/ts.py`; Mistral Large 4 decides what to forecast and what to do; seasonal-naive is used only as a baseline to beat |
| **Everything lands in ClickHouse** | Input data, every forecast (timestamp, model size, use case), backtests, alerts, agent outputs, pending actions and runs |
| **Everything shows up in Langfuse** | One trace per run, one span per agent, scores and cost per run |
| **Show one backtest** | Rolling backtest on several unseen windows + a final holdout on the last 28 days, both vs seasonal-naive |
| **Nothing touches the real world unsupervised** | Critic gate, drafter blocked until approval, actions stored as drafts, human approval, sandbox only |
| **Tell us what's new** | Everything in this repository was built during the event on 5 December 2026 |

## 14. Limitations and next steps

- **Real data**: plug real Factur-X / CDAR flows and bank statements through the data contract (views in ClickHouse).
- **Timestral-209M** for final accuracy; per-supplier and per-customer covariates.
- **VAT on services** due on collection (currently simplified to invoice date for goods).
- **Calibration** of payment delays and sector margins on Banque de France and INSEE / INPI sector ratios.
- **Read-only SQL tool** for the orchestrator to answer ad-hoc questions, with guardrails.
- **Connectors** to approved platforms to receive statuses in real time and trigger the agents automatically.

---

*Factur-Ahead: Timestral forecasts, ClickHouse stores, Mistral agents decide, a human approves, Langfuse proves it.*
