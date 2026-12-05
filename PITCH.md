# Factur-Ahead: problem & solution

## The problem
**How can an SME see a cash crunch coming before it happens, when its accounting only shows it afterwards?**

- **A profitable SME can still run out of cash.** Customers pay late, invoices get refused or cancelled
  (credit notes), and the gap only shows up at month-end, when the cheap options are gone.
- **Traditional accounting looks backwards**: monthly close, annual accounts, management balances (SIG).
  By the time EBITDA (EBE) drops in the books, the problem is weeks old.
- **The data now exists in real time.** With France's mandatory e-invoicing (every company must be able to receive
  e-invoices since 1 September 2026), invoices flow in structured form: 73 million invoices and EUR 248 billion
  exchanged as of 3 Dec 2026 (DGFiP figures, via AFDCC). SMEs don't use this flow to anticipate.

**In one sentence:** the data to prevent cash crises exists, but nobody turns it into a decision in time.

## Our solution
A multi-agent system that **reads the e-invoicing flow, forecasts the next 4 weeks, and proposes the cheapest action
that removes the risk**, approved by a human.

1. **Understand: data agent (ClickHouse).** Overdue invoices, refusal/credit-note rates, risky customers, in SQL.
2. **Forecast: forecast agent (Timestral).** Cash-in, invoiced and refused amounts over 28 days, with a pessimistic /
   median / optimistic range (q10 / q50 / q90). The model uses the **already-known due dates** of issued invoices
   as future covariates.
3. **Assess risk.** Project the cash balance and find when it falls below the safety threshold in the pessimistic
   scenario: green / yellow / orange / red.
4. **Check: critic agent.** A second agent checks consistency and data quality before anything happens
   (46 % of approved e-invoicing platforms are rated unreliable, Quadient study cited by AFDCC).
5. **Prescribe: Mistral Large 4 + drafter.** The action proportional to the risk: remind a customer or fix an
   invoice if the breach is far away, defer a supplier or offer an early-payment discount if it gets closer,
   factoring or a credit line as a last resort.
6. **Approve: human in the loop.** Nothing is sent without the CFO's approval.
7. **Trace: Langfuse.** Every decision is traced, scored and costed.

**Key distinction:** late payments hit **cash**; refused invoices and credit notes hit **revenue, hence EBITDA (EBE)**.
We track both separately.

## 20-second pitch
> "A profitable SME can still go under for lack of cash. Since September 2026, all its invoices are electronic,
> so readable in real time. Our co-pilot forecasts its cash four weeks ahead with Timestral, spots the day it will
> fall below its safety threshold, and prepares the cheapest fix while there is still time. The CFO just approves."

**The earlier you see it, the cheaper the fix.**

## Data honesty
State clearly which tables come from real sources and which are synthetic (see DATA_CONTRACT.md).
