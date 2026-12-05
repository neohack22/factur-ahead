"""Forecast agent : appelle Timestral, stocke les quantiles, projette le solde."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .tracing import observed


class ForecastAgent:
    def __init__(self, ch, opening_balance: float, safety_threshold: float):
        self.ch = ch
        self.opening = opening_balance
        self.threshold = safety_threshold

    @observed("forecast_agent")
    def run(self, data: dict) -> dict:
        from forecast.engine import (
            HORIZON,
            TimestralEngine,
            load_scheduled_maturities,
            project_balance,
        )

        engine = TimestralEngine()
        series = data["series"]
        idx = pd.date_range(series.day.min(), periods=len(series) + HORIZON, freq="D")
        scheduled = load_scheduled_maturities(self.ch, idx)

        forecast = engine.forecast(series, scheduled)
        stored = engine.store(self.ch, series, forecast)

        # Sorties à couvrir sur l'horizon : dépenses courantes estimées, constantes.
        outflows = np.full(HORIZON, data["avg_daily_outflows"])
        risk = project_balance(self.opening, forecast["cash_in"]["q10"], outflows, self.threshold)
        return {"forecast": forecast, "stored": stored, "risk": risk,
                "model_size": engine.model_size, "horizon": HORIZON}
