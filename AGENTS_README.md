# Factur-Ahead — Ahead of Time hackathon (Mistral × ClickHouse)

Companies now have all their invoicing data in real time, yet they still use it looking backwards: a rejection,
a late payment or a fraud is only noticed afterwards. **Factur-Ahead** turns France's mandatory e-invoicing flows
into early warnings and costed decisions, with the impact on cash and on management balances (margin, value added,
EBITDA). See `PITCH.md`.

## Use cases → agents
| | Agent | Timestral forecasts | The agent recommends |
|---|---|---|---|
| UC1 | `cash_agent` | daily cash-in/out 28 d (q10/q50/q90) with known due dates; per-customer collections | remind customer X, defer supplier Y, factoring/credit line — amount and date |
| UC2 | `rejection_agent` | rejection rate per approved platform (PA) | fix customer data, call before due date, escalate to a degrading PA |
| UC3 | `fraud_agent` | anomaly score on supplier spend (actual > q99) + IBAN change, duplicates, outliers | hold the payment pending human verification, call the supplier back |
| UC4 | `vat_agent` | VAT collected and deductible for this month and next | provision the VAT, alert if the payment breaks the cash threshold |
| UC5 | `sig_agent` | revenue, purchases of goods, external costs | margin / value added / EBITDA by scenario; renegotiate the supplier driving costs |
| UC6 | `deposit_agent` | advance receipts | issue missing deposit invoices (386), fix final invoices (BT-113), credit note 503 |

Orchestrator: Mistral Large 4. Critic and drafter: Mistral Small. The drafter is blocked until the critic approves;
two critic rejections stop the run (`needs_human_review`). Actions are stored in `pending_actions`, never sent.

## Setup
```bash
pip install -r requirements.txt
cp .env.example .env              # keys + exact Mistral Large 4 id
python -m src.app init            # output tables
python -m src.app check           # are einvoices / bank_movements loaded with the right columns? (DATA_CONTRACT.md)
```
No ClickHouse Cloud yet? `CH_LOCAL=1` in `.env` uses embedded chDB (same SQL).

## Run
```bash
python -m src.app uc cash --as-of 2026-11-01          # one use case alone: cash|rejections|fraud|vat|sig|deposits
python -m src.app backtest-rolling --n 5              # Timestral vs seasonal-naive on unseen windows
python -m src.app ask --as-of 2026-11-01 "Full health check: cash, rejections, fraud, VAT, margin, deposits"
python -m src.app approve                             # human approval (sandbox)
python -m src.app holdout                             # ONCE at the end: last 28 days, never used before
```

## Rules compliance
1. Forecasts and anomaly scores come from Timestral (`src/ts.py`); seasonal-naive only as a baseline.
2. ClickHouse stores data, every forecast (timestamp, model size, use case), alerts, agent outputs, actions, runs.
3. Langfuse: one trace per run, one span per agent, tokens and cost per LLM call; scores `level_matches_rule`,
   `mentions_uncertainty`, `stopped_for_human`, `use_cases_covered`, `fraud_recall` (if ground truth), `cost_usd`.
4. Rolling backtest + holdout (`src/evaluation.py`).
5. Nothing touches the real world: drafts wait for `approve`.
6. Built during the event (5 Dec 2026). State the data sources and what is synthetic.
