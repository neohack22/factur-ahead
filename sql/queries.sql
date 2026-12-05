-- Forecast inventory: how many series, by use case and model size (ClickHouse at scale)
SELECT use_case, model, uniqExact(series_id) AS n_series, count() AS n_rows, max(created_at) AS last_run
FROM forecasts GROUP BY use_case, model ORDER BY n_series DESC;

-- Backtests: Timestral vs seasonal-naive
SELECT kind, cutoff, variable, round(wape_timestral, 3) AS wape_ts, round(wape_naive, 3) AS wape_naive,
       round(coverage_q10_q90, 2) AS coverage
FROM backtests ORDER BY created_at DESC;

-- Latest alerts by use case
SELECT as_of, use_case, alert_type, target, round(amount_eur) AS eur, round(score, 2) AS score, evidence
FROM alerts WHERE run_id IN (SELECT run_id FROM alerts ORDER BY created_at DESC LIMIT 50)
ORDER BY use_case, score DESC;

-- Agent runs: cost, latency, ladder consistency
SELECT created_at, as_of, risk_level, rule_level, risk_level = rule_level AS consistent,
       round(cost_usd, 4) AS cost_usd, round(latency_s, 1) AS latency_s, n_llm_calls, trace_id
FROM agent_runs ORDER BY created_at DESC;

-- Actions waiting for a human
SELECT action_id, use_case, level, action_type, target, status FROM pending_actions FINAL ORDER BY created_at DESC;

-- Rejection rate per approved platform, by month (UC2)
SELECT toStartOfMonth(issue_date) AS month, platform, round(countIf(is_rejected) / count(), 4) AS rejection_rate
FROM einvoices WHERE direction = 'sale' GROUP BY month, platform ORDER BY month, platform;

-- Monthly SIG from invoices (UC5)
SELECT toStartOfMonth(issue_date) AS month,
       round(sumIf(amount_ht, direction = 'sale' AND NOT is_rejected AND doc_type IN (380, 381))) AS revenue,
       round(sumIf(amount_ht, direction = 'purchase' AND category = 'marchandises')) AS goods,
       round(sumIf(amount_ht, direction = 'purchase' AND category != 'marchandises')) AS external_costs,
       revenue - goods AS gross_margin, gross_margin - external_costs AS value_added
FROM einvoices GROUP BY month ORDER BY month;
