-- Eval scoré des prescriptions (règle « at least one scored evaluation »).

CREATE TABLE IF NOT EXISTS factur.eval_scores
(
    run_id String,
    created_at DateTime DEFAULT now(),
    rule_score Float32,
    judge_score Float32,
    checks String,
    verdict String
)
ENGINE = MergeTree ORDER BY (created_at, run_id);
