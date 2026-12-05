"""Agents spécialistes par cas d'usage : SQL -> Timestral -> faits.

Chaque agent suit le même schéma que l'architecture : le SQL ClickHouse produit
l'historique, Timestral prévoit avec q10/q50/q90, l'orchestrateur combine et le
Critic vérifie. Tout nombre sur le futur vient de Timestral.
"""

from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd

from .tracing import observed


class RejectionAgent:
    """UC2 : rejets et refus par plateforme agrée (PA)."""

    def __init__(self, ch):
        self.ch = ch

    @observed("rejection_agent")
    def run(self, data: dict) -> dict:
        from forecast.engine import HORIZON, TimestralEngine

        df = self.ch.query_df(
            "SELECT day, platform, rejections / greatest(submissions, 1) AS rate "
            "FROM factur.v_rejections_by_platform ORDER BY day"
        )
        if df.empty:
            return {"facts": ["UC2 : aucun rejet dans la donnée"]}

        rate = (df.pivot_table(index="day", columns="platform", values="rate")
                  .asfreq("D").fillna(0.0))
        engine = TimestralEngine()
        series = rate.reset_index().rename(columns={"index": "day"})
        scheduled = np.zeros(len(series) + HORIZON)
        forecast = engine.forecast(series, scheduled, variates=list(rate.columns))

        stored = []
        for platform, quantiles in forecast.items():
            for i in range(HORIZON):
                stored.append(dict(series_name=f"rejection_rate::{platform}",
                                   target_day=(series.day.max() + pd.Timedelta(days=i + 1)).date(),
                                   q10=float(quantiles["q10"][i]), q50=float(quantiles["q50"][i]),
                                   q90=float(quantiles["q90"][i]), model_size=engine.model_size))
        self.ch.insert_df("factur.forecasts", pd.DataFrame(stored))

        worst = max(forecast, key=lambda p: forecast[p]["q50"].mean())
        degrading = [p for p in forecast
                     if forecast[p]["q50"].mean() > df[df.platform == p]["rate"].tail(30).mean() * 1.2]
        blocked_cash = self.ch.query_df(
            "SELECT sum(o.amount_ttc) AS blocked FROM factur.v_open_receivables o "
            "JOIN factur.invoices i ON i.invoice_id = o.invoice_id "
            "WHERE i.rejection_reason != ''"
        )
        return {
            "facts": [
                f"UC2 : PA la plus à risque à 28 j : {worst} "
                f"(taux médian prévu {100 * forecast[worst]['q50'].mean():.1f} %)",
                f"UC2 : PA en dégradation : {', '.join(degrading) or 'aucune'}",
                f"UC2 : cash bloqué par factures rejetées non réémises : "
                f"{float(blocked_cash['blocked'].iloc[0] or 0):,.0f} €",
            ],
            "forecast": forecast, "worst_platform": worst,
        }


class FraudAgent:
    """UC3 : fraude et anomalies fournisseurs (doublons, IBAN, montants hors norme)."""

    def __init__(self, ch):
        self.ch = ch

    @observed("fraud_agent")
    def run(self, data: dict) -> dict:
        facts = []

        dup = self.ch.query_df(
            "SELECT count() AS n, sum(amount_ttc) AS amount FROM factur.supplier_invoices "
            "WHERE is_duplicate = 1 AND received_date >= today() - 30"
        )
        facts.append(f"UC3 : doublons fournisseurs (30 j) : {int(dup['n'].iloc[0])} "
                     f"pour {float(dup['amount'].iloc[0] or 0):,.0f} €")

        iban = self.ch.query_df(
            "SELECT s.name, count(DISTINCT si.iban) AS n_ibans "
            "FROM factur.supplier_invoices si JOIN factur.suppliers s USING supplier_id "
            "GROUP BY s.name HAVING n_ibans > 1"
        )
        for r in iban.itertuples():
            facts.append(f"UC3 : changement d'IBAN détecté chez {r.name} ({r.n_ibans} IBANs distincts)")

        outliers = self.ch.query_df(
            "SELECT supplier_id, max(amount_ttc) AS max_amount, "
            "avg(amount_ttc) AS avg_amount, stddevSamp(amount_ttc) AS std_amount "
            "FROM factur.supplier_invoices GROUP BY supplier_id "
            "HAVING max_amount > avg_amount + 4 * coalesce(std_amount, 0)"
        )
        for r in outliers.itertuples():
            facts.append(f"UC3 : montant hors norme fournisseur {r.supplier_id} "
                         f"({r.max_amount:,.0f} € vs moyenne {r.avg_amount:,.0f} €) — paiement retenable")

        return {"facts": facts or ["UC3 : aucune anomalie fournisseur détectée"]}


class VatAgent:
    """UC4 : TVA prévisionnelle (collectée / déductible) et provision à décaisser."""

    def __init__(self, ch):
        self.ch = ch

    @observed("vat_agent")
    def run(self, data: dict) -> dict:
        from forecast.engine import HORIZON, TimestralEngine

        df = self.ch.query_df("SELECT * FROM factur.v_vat_daily ORDER BY day")
        if df.empty:
            return {"facts": ["UC4 : pas de donnée TVA"]}
        series = (df.set_index("day").asfreq("D").fillna(0.0)
                    .assign(day=lambda d: d.index).reset_index())

        engine = TimestralEngine()
        scheduled = np.zeros(len(series) + HORIZON)
        forecast = engine.forecast(series, scheduled, variates=["vat_collected", "vat_deductible"])

        stored = []
        for name, quantiles in forecast.items():
            for i in range(HORIZON):
                stored.append(dict(series_name=f"vat::{name}",
                                   target_day=(series.day.max() + pd.Timedelta(days=i + 1)).date(),
                                   q10=float(quantiles["q10"][i]), q50=float(quantiles["q50"][i]),
                                   q90=float(quantiles["q90"][i]), model_size=engine.model_size))
        self.ch.insert_df("factur.forecasts", pd.DataFrame(stored))

        net_due = float(forecast["vat_collected"]["q50"].sum()
                        - forecast["vat_deductible"]["q50"].sum())
        net_high = float(forecast["vat_collected"]["q90"].sum()
                         - forecast["vat_deductible"]["q10"].sum())
        deadline = (series.day.max() + pd.offsets.MonthBegin(1) + pd.Timedelta(days=19)).date()
        return {"facts": [
            f"UC4 : TVA nette à décaisser à 28 j : médiane {net_due:,.0f} €, "
            f"haut de fourchette {net_high:,.0f} €",
            f"UC4 : provisionner avant l'échéance du {deadline} ; "
            f"le décaissement doit rester sous le seuil de trésorerie",
        ], "forecast": forecast, "net_due": net_due, "deadline": str(deadline)}


class SigAgent:
    """UC5 : SIG et ratios en temps réel (marge, VA, EBE) vs baselines INPI."""

    def __init__(self, ch):
        self.ch = ch

    @observed("sig_agent")
    def run(self, data: dict) -> dict:
        facts = []
        series = data["series"]
        last30, prev30 = series.tail(30), series.iloc[-60:-30]
        invoiced_now, invoiced_prev = float(last30.invoiced.sum()), float(prev30.invoiced.sum())
        growth = invoiced_now / max(invoiced_prev, 1.0) - 1
        facts.append(f"UC5 : facturé 30 j {invoiced_now:,.0f} € "
                     f"({'+' if growth >= 0 else ''}{100 * growth:.1f} % vs 30 j précédents)")

        baseline_path = "data/inpi_baselines.json"
        if os.path.exists(baseline_path):
            base = json.load(open(baseline_path))
            annual_ca = invoiced_now * 12.2
            va = annual_ca - base.get("achats_consommes", 0)
            ebe = va - base.get("charges_personnel", 0)
            facts.append(f"UC5 : VA et EBE annualisés sur le rythme courant : "
                         f"{va:,.0f} € / {ebe:,.0f} € "
                         f"(baseline INPI : EBE {base.get('ebe', 0):,.0f} €)")
            margin = ebe / max(annual_ca, 1)
            if margin < 0.28:
                facts.append(f"UC5 : taux de marge projeté {100 * margin:.1f} % < 28 % — "
                             f"renégocier le fournisseur principal ou revoir les prix de la gamme")
        else:
            facts.append("UC5 : baseline INPI absente — lancez `python -m ingest.inpi <SIREN>`")
        return {"facts": facts}
