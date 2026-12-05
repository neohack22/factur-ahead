"""Moteur de prévision Timestral : séries ClickHouse -> quantiles 28 jours -> ClickHouse.

Les nombres viennent toujours de Timestral ; le LLM ne fait que les lire.
Trois variates sont prévues conjointement (encaissements, facturé, refusé) avec,
en known-future covariate, les échéances déjà connues des factures émises.
"""

from __future__ import annotations

import os

import numpy as np
import pandas as pd

MODEL_REPOS = {
    "5m": "mistralai/Timestral-5M",
    "28m": "mistralai/Timestral-28M",
    "123m": "mistralai/Timestral-123M",
    "209m": "mistralai/Timestral-209M",
}

SERIES = ["cash_in", "invoiced", "refused"]
HORIZON = 28


def load_daily_series(client) -> pd.DataFrame:
    df = client.query_df("SELECT * FROM factur.v_daily_series")
    full = pd.date_range(df.day.min(), df.day.max(), freq="D")
    df = df.set_index("day").reindex(full).fillna(0.0)
    df.index.name = "day"
    return df.reset_index()


def load_scheduled_maturities(client, index: pd.DatetimeIndex) -> np.ndarray:
    df = client.query_df("SELECT day, scheduled_in FROM factur.v_scheduled_maturities")
    s = df.set_index("day")["scheduled_in"].reindex(index).fillna(0.0)
    return s.to_numpy(dtype=np.float64)


class TimestralEngine:
    def __init__(self, model_size: str | None = None):
        from timestral import TimestralForecaster

        self.model_size = model_size or os.getenv("TIMESTRAL_MODEL", "209m")
        self.forecaster = TimestralForecaster.from_pretrained(MODEL_REPOS[self.model_size])

    def forecast(self, series: pd.DataFrame, scheduled: np.ndarray,
                 variates: list[str] | None = None) -> dict[str, dict[str, np.ndarray]]:
        """Retourne {serie: {q10, q50, q90}} sur l'horizon.

        Les variates listées sont prévues conjointement ; en passer une seule
        équivaut à une prévision univariée (agents rejet, TVA...).
        """
        variates = variates or SERIES
        context = np.stack(
            [np.log1p(series[name].to_numpy(dtype=np.float64)) for name in variates]
        )[np.newaxis]  # (1, V, T)

        horizon = HORIZON
        total = context.shape[-1] + horizon
        weekend = (series.day.dt.dayofweek.to_numpy() >= 5).astype(np.float64)
        weekend = np.concatenate([weekend, (np.arange(horizon) % 7 >= 5).astype(np.float64)])[:total]
        known = np.stack(
            [np.concatenate([scheduled[: context.shape[-1]], scheduled[-horizon:]])[:total], weekend]
        )[np.newaxis]  # (1, C, T + H)

        fc = self.forecaster.forecast(context, prediction_length=horizon, known_covariates=known)
        out: dict[str, dict[str, np.ndarray]] = {}
        for v, name in enumerate(variates):
            q = lambda level: np.expm1(fc.quantile(level)[0, v])  # noqa: E731
            out[name] = {"q10": q(0.1), "q50": q(0.5), "q90": q(0.9)}
        return out

    def store(self, client, series: pd.DataFrame, forecast: dict[str, dict[str, np.ndarray]]) -> pd.DataFrame:
        target_days = pd.date_range(series.day.max() + pd.Timedelta(days=1), periods=HORIZON, freq="D")
        rows = []
        for name, quantiles in forecast.items():
            for i, day in enumerate(target_days):
                rows.append(dict(series_name=name, target_day=day.date(),
                                 q10=float(quantiles["q10"][i]), q50=float(quantiles["q50"][i]),
                                 q90=float(quantiles["q90"][i]), model_size=self.model_size))
        df = pd.DataFrame(rows)
        client.insert_df("factur.forecasts", df)
        return df


def project_balance(opening: float, q10_cash_in: np.ndarray, scheduled_out: np.ndarray,
                    threshold: float) -> dict:
    """Projette le solde dans le scénario pessimiste (q10) et donne le niveau de risque."""
    path = opening + np.cumsum(q10_cash_in - scheduled_out)
    below = np.nonzero(path < threshold)[0]
    breach_day = int(below[0]) + 1 if len(below) else None
    if breach_day is None:
        level, label = 1, "vert"
    elif breach_day > 21:
        level, label = 2, "jaune"
    elif breach_day >= 7:
        level, label = 3, "orange"
    else:
        level, label = 4, "rouge"
    return {"path": path.tolist(), "breach_day": breach_day,
            "level": level, "label": label, "threshold": threshold,
            "min_balance": float(path.min())}
