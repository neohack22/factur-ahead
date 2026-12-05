# Data contract — what the agents read

The data team fills these tables in ClickHouse from any source (Factur-X/CDAR samples, payment histories, INPI,
synthetic...). The agents only depend on these columns. Check with `python -m src.app check`.

## `einvoices` — one row per e-invoice (sales AND purchases)
| column | type | meaning | used by |
|---|---|---|---|
| invoice_id | String | invoice number (BT-1) | all |
| direction | String | `sale` or `purchase` | all |
| doc_type | UInt16 | 380 invoice, 381 credit note, 386 deposit invoice, 503 deposit credit note | UC5, UC6 |
| counterparty_id | String | customer id (sale) or supplier id (purchase) | all |
| counterparty_siren | String | SIREN (fictitious if synthetic) | display |
| platform | String | approved platform (PA) that carried the invoice | UC2 |
| category | String | purchases: `marchandises` or other (external costs); sales: anything | UC5 |
| issue_date / due_date | Date | BT-2 / BT-9 | all |
| paid_date | Nullable(Date) | date fully paid (status Encaissée), NULL if unpaid | UC1, UC3 |
| amount_ht, vat_rate, amount_tva, amount_ttc | Float64 | BT-109, rate, BT-110, BT-112 (credit notes negative) | all |
| prepaid_amount | Float64 | BT-113 amount already paid (deposit) | UC6 |
| amount_due | Float64 | BT-115 amount due for payment | UC1 |
| is_rejected | Bool | rejected/refused in the lifecycle (Rejetée) | UC2 |
| reject_reason | String | rejection reason | UC2 |
| related_invoice_id | String | preceding invoice (deposit 386 for a final invoice; rejected invoice for a re-issue) | UC2, UC6 |
| iban | String | supplier IBAN on purchase invoices | UC3 |
| status | String | latest lifecycle status (Déposée, Rejetée, Refusée, Approuvée, Encaissée...) | display |

## `bank_movements` — one row per bank movement
| column | type | meaning | used by |
|---|---|---|---|
| movement_id | String | id | — |
| date | Date | value date | UC1, UC6 |
| flow | String | `in` or `out` | UC1, UC6 |
| counterparty_id | String | customer/supplier id, or e.g. `PAYROLL`, `DGFIP` | UC1, UC5, UC6 |
| amount | Float64 | positive amount | all |
| invoice_id | String | matched invoice, `''` if none (cash without invoice → UC6) | UC6 |
| label | String | e.g. `salaires`, `TVA`, `acompte` (payroll is found via `salaire`/`PAYROLL`) | UC5 |

## Optional: `injected_events` — ground truth, evaluation only (never read by the agents' reasoning)
`event_id, type ('fraud_iban_change' | 'fraud_duplicate' | 'fraud_amount_spike' | ...), counterparty_id, date,
invoice_id, detail` → enables the `fraud_recall` score in Langfuse.

## Settings you may need (`.env`)
`CASH_BALANCE_AT_AS_OF` (real balance if bank flows don't start from zero), `CASH_THRESHOLD_EUR`,
`MONTHLY_PAYROLL_EUR`, `MONTHLY_TAXES_EUR`, `MARGIN_RATE_THRESHOLD`, `VAT_PAYMENT_DAY`.
