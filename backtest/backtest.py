"""Backtest walk-forward : fenêtres de 28 jours jamais vues par le modèle.

Métriques : MAE et WAPE sur la médiane, couverture des intervalles q10-q90
(une calibration honnête couvre environ 80 % des points).
"""

from __future__ import annotations

import os

import numpy as np
import pandas as pd

from forecast.engine import HORIZON, MODEL_REPOS, load_daily_series


WINDOWS = 6
SERIES = ("cash_in", "invoiced", "refused")


def run(model_size: str | None = None, ch=None) -> list[dict]:
    size = model_size or os.getenv("TIMESTRAL_MODEL", "209m")
    series = load_daily_series(ch) if ch is not None else series_from_parquet()

    from timestral import TimestralForecaster
    forecaster = TimestralForecaster.from_pretrained(MODEL_REPOS[size])

    results = []
    total_days = len(series)
    for w in range(WINDOWS):
        cut = total_days - (w + 1) * HORIZON
        if cut < 60:
            break
        context = series.iloc[:cut]
        actual = series.iloc[cut:cut + HORIZON]

        ctx = np.stack([np.log1p(context[name].to_numpy(dtype=np.float64))
                        for name in SERIES])[np.newaxis]
        fc = forecaster.forecast(ctx, prediction_length=HORIZON)

        for v, name in enumerate(SERIES):
            truth = actual[name].to_numpy(dtype=np.float64)
            med = np.expm1(fc.median[0, v])
            q10 = np.expm1(fc.quantile(0.1)[0, v])
            q90 = np.expm1(fc.quantile(0.9)[0, v])
            mae = float(np.mean(np.abs(truth - med)))
            wape = float(mae / max(np.mean(truth), 1.0))
            covered = float(np.mean((truth >= q10) & (truth <= q90)))
            results.append(dict(window=w, series=name, mae_q50=round(mae, 1),
                                wape_q50=round(wape, 3), coverage_q10_q90=round(covered, 2)))

    _print(results)
    if ch is not None:
        _store(ch, size, results)
    return results


def series_from_parquet() -> pd.DataFrame:
    """Reconstruit les séries journalières depuis data/*.parquet (hors ClickHouse)."""
    if not os.path.exists("data/invoices.parquet"):
        raise SystemExit("Pas de ClickHouse ni de data/*.parquet — lancez d'abord `python -m synth.generate`.")
    invoices = pd.read_parquet("data/invoices.parquet")
    events = pd.read_parquet("data/invoice_events.parquet")

    j = events.merge(invoices, on="invoice_id")
    j["day"] = j.event_time.dt.date
    cash = j[j.status == "encaissee"].groupby("day").apply(
        lambda g: g[g.doc_type.isin(["invoice", "acompte"])].amount_ttc.sum()
                  - g[g.doc_type == "avoir"].amount_ttc.sum())
    invoiced = invoices[invoices.doc_type.isin(["invoice", "acompte"])].groupby("issued_date").amount_ttc.sum()
    refused = j[j.status.isin(["rejetee", "refusee"])].groupby("day").amount_ttc.sum()

    idx = pd.date_range(invoices.issued_date.min(), invoices.issued_date.max(), freq="D")
    df = pd.DataFrame(index=idx)
    df["cash_in"] = cash.reindex(idx.date).fillna(0.0).to_numpy()
    df["invoiced"] = invoiced.reindex(idx.date).fillna(0.0).to_numpy()
    df["refused"] = refused.reindex(idx.date).fillna(0.0).to_numpy()
    return df.reset_index().rename(columns={"index": "day"})


def _print(results: list[dict]) -> None:
    print(f"{'window':>6} {'series':>9} {'MAE q50':>12} {'WAPE':>7} {'cov q10-90':>11}")
    for r in results:
        print(f"{r['window']:>6} {r['series']:>9} {r['mae_q50']:>12,.1f} "
              f"{r['wape_q50']:>7.1%} {r['coverage_q10_q90']:>11.0%}")


def _store(ch, size: str, results: list[dict]) -> None:
    rows = [dict(model_size=size, window_start=pd.Timestamp.today().date(),
                 horizon_days=HORIZON, mae_q50=r["mae_q50"],
                 wape_q50=r["wape_q50"], coverage_q10_q90=r["coverage_q10_q90"])
            for r in results]
    ch.insert_df("factur.backtest_results", pd.DataFrame(rows))


if __name__ == "__main__":
    run()
