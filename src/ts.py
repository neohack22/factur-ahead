"""Timestral wrapper: every forecast and anomaly score comes from here (rule 1)."""
import uuid
from functools import lru_cache
import numpy as np
import pandas as pd
from . import config, db


@lru_cache
def model():
    from timestral import TimestralForecaster
    return TimestralForecaster.from_pretrained(config.TIMESTRAL_MODEL)


def forecast(y: np.ndarray, horizon: int, known: np.ndarray | None = None,
             levels=(0.01, 0.1, 0.5, 0.9, 0.99)) -> dict:
    """y: (B, V, T). known: (B, C, T+H) or None. Returns {level: array (B, V, H)}, clipped at 0, batched."""
    out = {lv: [] for lv in levels}
    for i in range(0, y.shape[0], config.BATCH_SIZE):
        kw = {"known_covariates": known[i:i + config.BATCH_SIZE]} if known is not None else {}
        res = model().forecast(y[i:i + config.BATCH_SIZE].astype(float), prediction_length=horizon, **kw)
        for lv in levels:
            arr = np.asarray(res.median if lv == 0.5 else res.quantile(lv))
            out[lv].append(np.maximum(arr, 0.0))
    return {lv: np.concatenate(v, axis=0) for lv, v in out.items()}


def to_long(q: dict, series_ids, variables, as_of, use_case, run_id=None) -> pd.DataFrame:
    as_of = pd.Timestamp(as_of)
    H = q[0.5].shape[-1]
    dates = pd.date_range(as_of + pd.Timedelta(days=1), periods=H)
    run_id = run_id or uuid.uuid4().hex[:12]
    parts = []
    for b, sid in enumerate(series_ids):
        for v, var in enumerate(variables):
            parts.append(pd.DataFrame({"series_id": str(sid), "variable": var, "target_date": dates,
                                       "q10": q[0.1][b, v], "q50": q[0.5][b, v], "q90": q[0.9][b, v]}))
    df = pd.concat(parts, ignore_index=True)
    df.insert(0, "as_of", as_of)
    df.insert(0, "use_case", use_case)
    df.insert(0, "model", config.TIMESTRAL_MODEL)
    df.insert(0, "run_id", run_id)
    return df


def save(df: pd.DataFrame):
    db.insert_df("forecasts", df)


# ------------------------------------------------------------------ calendar covariates
def calendar(dates: pd.DatetimeIndex) -> np.ndarray:
    """(2, len): weekday, month-end flag (0/1 rows are treated as indicators by Timestral)."""
    return np.stack([dates.dayofweek.to_numpy(dtype=float), np.asarray(dates.is_month_end, dtype=float)])


def dense(df: pd.DataFrame, date_col: str, value_cols, start, end) -> pd.DataFrame:
    """Reindex a daily aggregate onto every calendar day (missing days = 0)."""
    idx = pd.date_range(pd.Timestamp(start), pd.Timestamp(end))
    d = df.copy()
    d[date_col] = pd.to_datetime(d[date_col])
    return d.groupby(date_col)[list(value_cols)].sum().reindex(idx, fill_value=0.0)


def panel(df: pd.DataFrame, id_col: str, date_col: str, value_cols, start, end):
    """(ids, array (B, V, T)) from a long aggregate."""
    idx = pd.date_range(pd.Timestamp(start), pd.Timestamp(end))
    ids = sorted(df[id_col].astype(str).unique())
    arr = np.zeros((len(ids), len(value_cols), len(idx)))
    if not len(ids):
        return ids, arr
    d = df.copy()
    d[id_col] = d[id_col].astype(str)
    d[date_col] = pd.to_datetime(d[date_col])
    pos = {k: i for i, k in enumerate(ids)}
    t = ((d[date_col] - idx[0]).dt.days).to_numpy()
    ok = (t >= 0) & (t < len(idx))
    b = d[id_col].map(pos).to_numpy()
    for v, col in enumerate(value_cols):
        np.add.at(arr[:, v, :], (b[ok], t[ok]), d[col].to_numpy(dtype=float)[ok])
    return ids, arr
