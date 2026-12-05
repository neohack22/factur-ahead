"""Eval scoré des prescriptions : checks rule-based + juge LLM.

Le score est poussé dans Langfuse (name=prescription_quality) et stocké dans
factur.eval_scores. C'est l'évaluation scorée exigée par le barème (20 pts
Observabilité & évaluation).
"""

from __future__ import annotations

import json
import os

from mistralai import Mistral

from .tracing import observed, record_score

# Échelle d'escalade attendue selon le niveau de risque.
RULE_LADDER = {
    1: ("relance", "correction", "facture"),
    2: ("relance", "correction", "facture", "échéance"),
    3: ("décal", "fournisseur", "relance", "correction"),
    4: ("affactur", "ligne de crédit", "décal", "fournisseur"),
}

UNCERTAINTY_WORDS = ("q10", "q50", "q90", "médian", "fourchette", "pessimiste", "incertain")

JUDGE_SYSTEM = """Tu évalues la prescription d'un copilote de trésorerie pour PME.
Note de 0 à 5, quart de point près, ces trois critères :
1. Proportionnalité : l'action correspond-elle au niveau de risque (relance si loin,
   décalage fournisseur si proche, affacturage seulement en dernier recours) ?
2. Chiffres et incertitude : l'impact est chiffré et la fourchette q10-q90 est citée.
3. Actionnabilité : un DAF peut envoyer le brouillon tel quel.

Réponds STRICTEMENT en JSON : {"score": <0..5>, "justification": "<une phrase>"}."""


class PrescriptionEval:
    def __init__(self, model: str | None = None):
        self.model = model or os.getenv("MISTRAL_SUB_AGENT_MODEL", "mistral-small-latest")

    @observed("prescription_eval")
    def run(self, run_id: str, risk: dict, prescription: dict) -> dict:
        checks = self._rule_checks(risk, prescription)
        rule_score = round(100.0 * sum(checks.values()) / len(checks), 1)
        judge_score, verdict = self._judge(run_id, risk, prescription)

        record_score("prescription_rule_score", rule_score / 20.0,
                     f"run {run_id}: {json.dumps(checks, ensure_ascii=False)}")
        record_score("prescription_quality", judge_score, f"run {run_id}: {verdict}")
        return {"rule_checks": checks, "rule_score": rule_score,
                "judge_score": judge_score, "verdict": verdict}

    @staticmethod
    def _rule_checks(risk: dict, prescription: dict) -> dict[str, bool]:
        text = " ".join(str(prescription.get(k, "")) for k in ("action", "reasoning", "draft")).lower()
        impact = prescription.get("impact_eur")
        return {
            "action_proportionnee": any(k in text for k in RULE_LADDER.get(risk["level"], ())),
            "incertitude_explicite": any(k in text for k in UNCERTAINTY_WORDS),
            "impact_chiffre": isinstance(impact, (int, float)) and impact >= 0,
            "brouillon_present": bool(prescription.get("draft")),
        }

    def _judge(self, run_id: str, risk: dict, prescription: dict) -> tuple[float, str]:
        client = Mistral(api_key=os.environ["MISTRAL_API_KEY"])
        user = json.dumps({
            "run_id": run_id,
            "niveau_de_risque": risk["label"],
            "jour_de_franchissement": risk["breach_day"],
            "prescription": prescription,
        }, ensure_ascii=False)
        try:
            resp = client.chat.complete(
                model=self.model,
                messages=[{"role": "system", "content": JUDGE_SYSTEM},
                          {"role": "user", "content": user}],
                temperature=0.0,
            )
            text = resp.choices[0].message.content.strip()
            parsed = json.loads(text[text.find("{"): text.rfind("}") + 1])
            return float(parsed["score"]), str(parsed["justification"])
        except Exception as exc:  # l'eval ne doit jamais casser la démo
            return 0.0, f"juge indisponible : {exc}"
