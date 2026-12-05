CREATE DATABASE IF NOT EXISTS factur;

CREATE TABLE IF NOT EXISTS factur.clients
(
    client_id String,
    name String,
    sector LowCardinality(String),
    avg_payment_delay_days Float32,
    risk_score Float32
)
ENGINE = MergeTree ORDER BY client_id;

CREATE TABLE IF NOT EXISTS factur.invoices
(
    invoice_id String,
    client_id String,
    doc_type Enum8('invoice' = 380, 'acompte' = 386, 'avoir' = 503),
    amount_ht Float64,
    vat_rate Float32,
    amount_ttc Float64,
    issued_date Date,
    due_date Date,
    corrected_by String DEFAULT ''
)
ENGINE = MergeTree ORDER BY (issued_date, invoice_id);

CREATE TABLE IF NOT EXISTS factur.invoice_events
(
    event_time DateTime,
    invoice_id String,
    status Enum8('deposee' = 1, 'rejetee' = 2, 'refusee' = 3,
                 'approuvee' = 4, 'litige' = 5, 'encaissee' = 6)
)
ENGINE = MergeTree ORDER BY (event_time, invoice_id);

CREATE TABLE IF NOT EXISTS factur.cash_balance
(
    day Date,
    opening_balance Float64
)
ENGINE = MergeTree ORDER BY day;

CREATE TABLE IF NOT EXISTS factur.forecasts
(
    forecast_id UUID DEFAULT generateUUIDv4(),
    made_at DateTime DEFAULT now(),
    series_name LowCardinality(String),
    target_day Date,
    q10 Float64,
    q50 Float64,
    q90 Float64,
    model_size LowCardinality(String)
)
ENGINE = MergeTree ORDER BY (series_name, target_day);

CREATE TABLE IF NOT EXISTS factur.backtest_results
(
    run_at DateTime DEFAULT now(),
    model_size LowCardinality(String),
    window_start Date,
    horizon_days UInt16,
    mae_q50 Float64,
    wape_q50 Float64,
    coverage_q10_q90 Float64
)
ENGINE = MergeTree ORDER BY (run_at, window_start);

CREATE TABLE IF NOT EXISTS factur.prescriptions
(
    run_id String,
    created_at DateTime DEFAULT now(),
    risk_level Enum8('vert' = 1, 'jaune' = 2, 'orange' = 3, 'rouge' = 4),
    breach_day Nullable(Date),
    action LowCardinality(String),
    reasoning String,
    draft String,
    approved_by String DEFAULT '',
    agent_cost_eur Float32
)
ENGINE = MergeTree ORDER BY (created_at, run_id);
