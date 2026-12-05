"""Drafter : Mistral Large 4 transforme la prévision en action proportionnée.

Échelle d'escalade : relance client -> correction de facture -> décalage
fournisseur -> affacturage / ligne de crédit en dernier recours.
Rien n'est envoyé : le projet est soumis à la validation du DAF.
"""

from __future__ import annotations

import json
import os

from mistralai import Mistral

from .tracing import observed, trace


SYSTEM = """Tu es le copilote trésorerie d'une PME française. Tu reçois :
- les faits du mois écoulé (SQL ClickHouse),
- les quantiles Timestral q10/q50/q90 des encaissements à 28 jours,
- la projection du solde dans le scénario pessimiste (q10),
- la balance âgée des créances.

Règles :
1. L'action doit être PROPORTIONNÉE au risque : relance ou correction de facture si la
   tension est loin ; décalage de fournisseur si elle se rapproche ; affacturage ou ligne
   de crédit seulement en dernier recours.
2. Chiffre toujours l'impact avec l'incertitude à côté (q10 vs q50 vs q90).
3. Distingue retards de paiement (trésorerie) et refus/avoirs (CA, EBE).
4. Réponds STRICTEMENT en JSON: {"action": "...", "reasoning": "...", "draft": "...",
   "impact_eur": <nombre>} où draft est le message prêt à envoyer (mail de relance,
   demande de correction, etc.)."""


class Drafter:
    def __init__(self, model: str | None = None):
        self.model = model or os.getenv("MISTRAL_ORCHESTRATOR_MODEL", "mistral-large-latest")
        self.client = Mistral(api_key=os.environ["MISTRAL_API_KEY"])

    @observed("drafter")
    def run(self, question: str, data: dict, forecast: dict, risk: dict) -> dict:
        user = self._prompt(question, data, forecast, risk)
        with trace("mistral_large_4", model=self.model):
            resp = self.client.chat.complete(
                model=self.model,
                messages=[{"role": "system", "content": SYSTEM},
                          {"role": "user", "content": user}],
                temperature=0.2,
            )
        text = resp.choices[0].message.content.strip()
        return self._parse(text)

    def _prompt(self, question, data, forecast, risk) -> str:
        days = forecast["stored"][forecast["stored"].series_name == "cash_in"]
        table = "\n".join(
            f"J+{i + 1}: q10 {r.q10:,.0f} | q50 {r.q50:,.0f} | q90 {r.q90:,.0f}"
            for i, r in enumerate(days.itertuples())
        )
        aging = data["aging"].to_string(index=False) if len(data["aging"]) else "aucune"
        return json.dumps({
            "question": question,
            "faits_30j": data["facts"],
            "previsions_encaissements_28j_q10_q50_q90": table,
            "risque": {"niveau": risk["label"],
                       "jour_de_franchissement": risk["breach_day"],
                       "solde_min_projete": risk["min_balance"],
                       "securite": risk["threshold"]},
            "balance_agee_top10": aging,
        }, ensure_ascii=False, indent=1)

    @staticmethod
    def _parse(text: str) -> dict:
        start, end = text.find("{"), text.rfind("}")
        return json.loads(text[start:end + 1])
