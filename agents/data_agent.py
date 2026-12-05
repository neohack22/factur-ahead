"""Data agent : tout l'historique et le contexte viennent du SQL ClickHouse."""

from __future__ import annotations

import pandas as pd

from .tracing import observed


class DataAgent:
    def __init__(self, ch):
        self.ch = ch

    @observed("data_agent")
    def run(self) -> dict:
        series = self._daily_series()
        aging = self._aging()
        outflows = self._avg_daily_outflows()
        return {
            "series": series,
            "aging": aging,
            "avg_daily_outflows": outflows,
            "facts": self._facts(series, aging),
        }

    def _daily_series(self) -> pd.DataFrame:
        from forecast.engine import load_daily_series

        return load_daily_series(self.ch)

    def _aging(self) -> pd.DataFrame:
        return self.ch.query_df(
            "SELECT client_id, count() AS n_invoices, sum(amount_ttc) AS amount, "
            "max(days_overdue) AS max_overdue "
            "FROM factur.v_open_receivables WHERE days_overdue > 0 "
            "GROUP BY client_id ORDER BY amount DESC LIMIT 10"
        )

    def _avg_daily_outflows(self) -> float:
        # Dépenses courantes indexées sur l'activité : moyenne des encaissements passés.
        df = self.ch.query_df(
            "SELECT avg(cash_in) AS avg_in FROM ("
            "SELECT day, cash_in FROM factur.v_daily_series ORDER BY day DESC LIMIT 90)"
        )
        return float(df["avg_in"].iloc[0])

    def _facts(self, series: pd.DataFrame, aging: pd.DataFrame) -> list[str]:
        last30 = series.tail(30)
        invoiced = max(float(last30.invoiced.sum()), 1.0)
        return [
            f"Encaissements 30 j : {last30.cash_in.sum():,.0f} €",
            f"Facturé 30 j : {last30.invoiced.sum():,.0f} €",
            f"Refusés 30 j : {last30.refused.sum():,.0f} € "
            f"({100 * float(last30.refused.sum()) / invoiced:.1f} % du facturé)",
            f"Créances en retard : {aging.amount.sum():,.0f} € sur {len(aging)} clients",
        ]
