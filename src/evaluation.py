"""Backtests (rule 4): forecast windows the model never saw, compare with truth and a seasonal-naive baseline."""
import uuid
import numpy as np
import pandas as pd
from . import config, db, ts
from .usecases import cash_series, due_covariates, _first_date, _p, SALES_OK

H = config.HORIZON


def _score(truth: pd.DataFrame, q: dict, hist: pd.DataFrame, cutoff, kind, run_id) -> list:
    rows = []
    for v, var in enumerate(truth.columns):
        actual = truth[var].to_numpy()
        naive = np.resize(hist[var].iloc[-7:].to_numpy(), len(actual))
        denom = max(np.abs(actual).sum(), 1e-9)
        q10, q50, q90 = (q[lv][0, v, :len(actual)] for lv in (0.1, 0.5, 0.9))
        rows.append({"run_id": run_id, "model": config.TIMESTRAL_MODEL, "kind": kind, "cutoff": cutoff,
                     "horizon": len(actual), "variable": var,
                     "wape_timestral": float(np.abs(q50 - actual).sum() / denom),
                     "wape_naive": float(np.abs(naive - actual).sum() / denom),
                     "coverage_q10_q90": float(((actual >= q10) & (actual <= q90)).mean())})
    return rows


def backtest(cutoff, horizon=H, kind="backtest") -> pd.DataFrame:
    cutoff = pd.Timestamp(cutoff)
    end = cutoff + pd.Timedelta(days=horizon)
    run_id = uuid.uuid4().hex[:12]
    # cash in / out (UC1) with due-date covariates known at cutoff
    full = cash_series(end)
    hist, truth = full.loc[:cutoff], full.loc[cutoff + pd.Timedelta(days=1):end]
    dates = pd.date_range(hist.index[0], end)
    known = np.vstack([due_covariates(cutoff, dates[0], dates[-1]).T.to_numpy(), ts.calendar(dates)])[None]
    rows = _score(truth, ts.forecast(hist.T.to_numpy()[None], horizon, known), hist, cutoff, kind, run_id)
    # revenue (UC5)
    d = db.query_df(f"""SELECT issue_date, sumIf(amount_ht, {SALES_OK}) AS revenue FROM einvoices
                        WHERE issue_date <= {{as_of:Date}} GROUP BY issue_date""", _p(end))
    full = ts.dense(d, "issue_date", ["revenue"], _first_date(), end)
    hist, truth = full.loc[:cutoff], full.loc[cutoff + pd.Timedelta(days=1):end]
    rows += _score(truth, ts.forecast(hist.T.to_numpy()[None], horizon, ts.calendar(dates)[None]), hist, cutoff,
                   kind, run_id)
    out = pd.DataFrame(rows)
    db.insert_df("backtests", out)
    return out


def last_date():
    return pd.Timestamp(db.query_df("SELECT max(date) AS d FROM bank_movements").d.iloc[0])


def rolling_backtest(n_cutoffs=5, step_days=28) -> pd.DataFrame:
    """Several cutoffs, all ending before the holdout window."""
    last = last_date() - pd.Timedelta(days=config.HOLDOUT_DAYS + H)
    cutoffs = [last - pd.Timedelta(days=step_days * k) for k in range(n_cutoffs)][::-1]
    return pd.concat([backtest(c, kind="rolling") for c in cutoffs], ignore_index=True)


def holdout() -> pd.DataFrame:
    """Run ONCE at the end: the last HOLDOUT_DAYS, never used during development."""
    return backtest(last_date() - pd.Timedelta(days=config.HOLDOUT_DAYS), config.HOLDOUT_DAYS, kind="holdout")


def summarize(bt: pd.DataFrame) -> pd.DataFrame:
    g = bt.groupby("variable")
    return pd.DataFrame({
        "wape_timestral_mean": g.wape_timestral.mean(), "wape_timestral_worst": g.wape_timestral.max(),
        "wape_naive_mean": g.wape_naive.mean(),
        "windows_beating_naive": g.apply(lambda x: (x.wape_timestral < x.wape_naive).mean(), include_groups=False),
        "coverage_q10_q90_mean": g.coverage_q10_q90.mean()}).round(3).reset_index()
