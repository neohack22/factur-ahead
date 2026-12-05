"""Orchestrator (Mistral Large 4) : planifie les agents, combine leurs faits,
fixe le niveau de risque et fait prescrire — l'humain approuve.

Niveau de risque, échelle du scénario de stress (q10) :
    vert : pas de franchissement — jaune : > 21 j — orange : 7–21 j — rouge : < 7 j.
"""

from __future__ import annotations

import json
import os
import uuid

import clickhouse_connect

from .cash_agent import CashAgent
from .critic import CriticAgent
from .data_agent import DataAgent
from .drafter import Drafter
from .eval import PrescriptionEval
from .specialists import FraudAgent, RejectionAgent, SigAgent, VatAgent
from .tracing import flush, observed, trace

AGENTS = {"UC2": RejectionAgent, "UC3": FraudAgent, "UC4": VatAgent, "UC5": SigAgent}


class Orchestrator:
    def __init__(self):
        self.ch = clickhouse_connect.get_client()
        self.data_agent = DataAgent(self.ch)
        self.cash_agent = CashAgent(
            self.ch,
            opening_balance=float(self.ch.query_df(
                "SELECT opening_balance FROM factur.cash_balance ORDER BY day DESC LIMIT 1"
            )["opening_balance"].iloc[0]),
            safety_threshold=float(os.getenv("CASH_SAFETY_THRESHOLD", 80_000)),
        )
        self.critic = CriticAgent()
        self.eval = PrescriptionEval()
        self.drafter = Drafter()

    @observed("orchestrator")
    def run(self, question: str, use_cases: list[str] | None = None,
            approve: bool = False) -> dict:
        """use_cases=None -> UC1 seul ; ['UC2','UC4',...] -> sélection ; [] -> full health check."""
        run_id = uuid.uuid4().hex[:12]
        selected = list(AGENTS.keys()) if use_cases == [] else (use_cases or [])

        with trace("step_1_plan", run_id=run_id):
            plan = [
                "data_agent: historique et balance âgée (SQL)",
                "cash_agent (UC1): Timestral q10/q50/q90 à 28 j + solde stress/central/favorable",
            ] + [f"{uc} agent" for uc in selected] + [
                "critic: cohérence des chiffres et fraîcheur de la donnée",
                "drafter: actions proportionnées + messages, validation humaine",
            ]

        with trace("step_2_data", run_id=run_id):
            data = self.data_agent.run()

        with trace("step_3_cash", run_id=run_id):
            cash = self.cash_agent.run(data)

        with trace("step_4_specialists", run_id=run_id):
            summaries = {"UC1": cash["risk"]["label"] + " — " + "; ".join(data["facts"])}
            specialist_facts = []
            for uc in selected:
                out = AGENTS[uc](self.ch).run(data)
                summaries[uc] = " ; ".join(out["facts"])
                specialist_facts.extend(out["facts"])
            data["facts"] = data["facts"] + specialist_facts

        with trace("step_5_critic", run_id=run_id):
            critique = self.critic.run(data, cash["forecast"], cash["risk"])

        result = {"run_id": run_id, "plan": plan, "data": data, "cash": cash,
                  "critic": critique, "use_case_summaries": summaries,
                  "prescription": None, "approved": False}
        if not critique["ok"]:
            result["blocked"] = critique["notes"]
            flush()
            return result

        with trace("step_6_prescribe", run_id=run_id):
            prescription = self.drafter.run(question, data, cash, cash["risk"])

        self._store(run_id, cash["risk"], prescription)
        result["prescription"] = prescription

        with trace("step_7_eval", run_id=run_id):
            evaluation = self.eval.run(run_id, cash["risk"], prescription)
            self._store_eval(run_id, evaluation)
        result["evaluation"] = evaluation

        if approve:
            result["approved"] = True
            self.ch.command(
                "ALTER TABLE factur.prescriptions UPDATE approved_by = 'DAF' WHERE run_id = {r}",
                parameters={"r": run_id},
            )
        flush()
        return result

    def _store_eval(self, run_id, evaluation: dict) -> None:
        self.ch.insert("factur.eval_scores", [[
            run_id, None, evaluation["rule_score"], evaluation["judge_score"],
            json.dumps(evaluation["rule_checks"], ensure_ascii=False),
            evaluation["verdict"],
        ]], column_names=["run_id", "created_at", "rule_score", "judge_score",
                          "checks", "verdict"])

    def _store(self, run_id, risk, prescription: dict) -> None:
        self.ch.insert("factur.prescriptions", [[
            run_id, None, risk["label"],
            None if risk["breach_day"] is None else risk["breach_day"],
            prescription["action"], prescription["reasoning"], prescription["draft"],
            "", 0.0,
        ]], column_names=["run_id", "created_at", "risk_level", "breach_day",
                          "action", "reasoning", "draft", "approved_by", "agent_cost_eur"])
