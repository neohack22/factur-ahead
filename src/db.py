"""ClickHouse access (ClickHouse Cloud, or embedded chDB when CH_LOCAL=1) + output tables (rule 2)."""
import os, re, tempfile
from datetime import date, datetime
from functools import lru_cache
import pandas as pd
from . import config

DDL = [
    """CREATE TABLE IF NOT EXISTS forecasts (
        run_id String, created_at DateTime DEFAULT now(), model String, use_case LowCardinality(String),
        as_of Date, series_id String, variable String, target_date Date, q10 Float64, q50 Float64, q90 Float64
    ) ENGINE = MergeTree ORDER BY (use_case, as_of, series_id, variable, target_date)""",
    """CREATE TABLE IF NOT EXISTS backtests (
        run_id String, created_at DateTime DEFAULT now(), model String, kind LowCardinality(String), cutoff Date,
        horizon UInt16, variable String, wape_timestral Float64, wape_naive Float64, coverage_q10_q90 Float64
    ) ENGINE = MergeTree ORDER BY (cutoff, variable)""",
    """CREATE TABLE IF NOT EXISTS alerts (
        run_id String, created_at DateTime DEFAULT now(), as_of Date, use_case LowCardinality(String),
        alert_type LowCardinality(String), target String, invoice_id String, amount_eur Float64, score Float64,
        evidence String
    ) ENGINE = MergeTree ORDER BY (as_of, use_case)""",
    """CREATE TABLE IF NOT EXISTS agent_outputs (
        run_id String, created_at DateTime DEFAULT now(), trace_id String, agent LowCardinality(String), content String
    ) ENGINE = MergeTree ORDER BY (created_at, run_id)""",
    """CREATE TABLE IF NOT EXISTS pending_actions (
        action_id String, run_id String, created_at DateTime DEFAULT now(), use_case LowCardinality(String),
        level LowCardinality(String), action_type LowCardinality(String), target String, draft String,
        status LowCardinality(String)
    ) ENGINE = ReplacingMergeTree(created_at) ORDER BY action_id""",
    """CREATE TABLE IF NOT EXISTS agent_runs (
        run_id String, created_at DateTime DEFAULT now(), trace_id String, as_of Date, question String,
        risk_level LowCardinality(String), rule_level LowCardinality(String), cost_usd Float64, latency_s Float64,
        n_llm_calls UInt16
    ) ENGINE = MergeTree ORDER BY created_at""",
]


# ------------------------------------------------------------------ parameter rendering {name:Type}
def _lit(v, typ):
    if typ.startswith("Date"):
        return f"toDate('{pd.Timestamp(v).date()}')"
    if typ.startswith(("UInt", "Int", "Float")):
        return str(float(v) if typ.startswith("Float") else int(v))
    s = str(v).replace("\\", "\\\\").replace("'", "\\'")
    return f"'{s}'"


def render(sql: str, params: dict | None) -> str:
    params = params or {}
    return re.sub(r"\{(\w+):(\w+)\}", lambda m: _lit(params[m.group(1)], m.group(2)), sql)


# ------------------------------------------------------------------ backends
@lru_cache
def _remote():
    import clickhouse_connect
    return clickhouse_connect.get_client(
        host=os.environ["CLICKHOUSE_HOST"], user=os.getenv("CLICKHOUSE_USER", "default"),
        password=os.environ["CLICKHOUSE_PASSWORD"], secure=True,
        database=os.getenv("CLICKHOUSE_DATABASE", "default"))  # target database (default = previous behaviour)


@lru_cache
def _local():
    from chdb import session
    os.makedirs(config.CH_LOCAL_PATH, exist_ok=True)
    return session.Session(config.CH_LOCAL_PATH)


def query_df(sql: str, params: dict | None = None) -> pd.DataFrame:
    sql = render(sql, params)
    if config.CH_LOCAL:
        df = _local().query(sql, "DataFrame")
    else:
        df = _remote().query_df(sql)
    for c in df.columns:                                  # normalise date-like columns
        if len(df) and isinstance(df[c].iloc[0], (date, datetime)) and not isinstance(df[c].iloc[0], pd.Timestamp):
            df[c] = pd.to_datetime(df[c])
    return df


def command(sql: str, params: dict | None = None):
    sql = render(sql, params)
    if config.CH_LOCAL:
        _local().query(sql)
    else:
        _remote().command(sql)


def insert_df(table: str, df: pd.DataFrame):
    if df is None or not len(df):
        return
    if config.CH_LOCAL:
        with tempfile.NamedTemporaryFile(suffix=".parquet", delete=False) as f:
            path = f.name
        df.to_parquet(path, index=False)
        cols = ", ".join(f"`{c}`" for c in df.columns)
        _local().query(f"INSERT INTO {table} ({cols}) SELECT {cols} FROM file('{path}', 'Parquet')")
        os.remove(path)
    else:
        _remote().insert_df(table, df)


def init_tables():
    for ddl in DDL:
        command(ddl)


def table_exists(name: str) -> bool:
    return bool(query_df("SELECT count() AS n FROM system.tables WHERE database = currentDatabase() "
                         "AND name = {t:String}", {"t": name}).n.iloc[0])
