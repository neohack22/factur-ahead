"""Orchestrator (Mistral Large 4) : planifie, délègue, décide — l'humain approuve."""

from __future__ import annotations

import os
import uuid

import clickhouse_connect

from .critic import CriticAgent
from .data_agent import DataAgent
from .drafter import Drafter
from .forecast_agent import ForecastAgent
from .tracing import flush, observed, trace


class Orchestrator:
    def __init__(self):
        self.ch = clickhouse_connect.get_client()
        self.data_agent = DataAgent(self.ch)
        self.forecast_agent = ForecastAgent(
            self.ch,
            opening_balance=float(self.ch.query_df(
                "SELECT opening_balance FROM factur.cash_balance ORDER BY day DESC LIMIT 1"
            )["opening_balance"].iloc[0]),
            safety_threshold=float(os.getenv("CASH_SAFETY_THRESHOLD", 80_000)),
        )
        self.critic = CriticAgent()
        self.drafter = Drafter()

    @observed("orchestrator")
    def run(self, question: str, approve: bool = False) -> dict:
        run_id = uuid.uuid4().hex[:12]

        with trace("step_1_plan", run_id=run_id):
            plan = [
                "data_agent: historique et balance âgée (SQL)",
                "forecast_agent: Timestral q10/q50/q90 à 28 j + projection du solde",
                "critic: cohérence des chiffres et fraîcheur de la donnée",
                "drafter: action proportionnée + message, validation humaine",
            ]

        with trace("step_2_data", run_id=run_id):
            data = self.data_agent.run()

        with trace("step_3_forecast", run_id=run_id):
            fc = self.forecast_agent.run(data)

        with trace("step_4_critic", run_id=run_id):
            critique = self.critic.run(data, fc["forecast"], fc["risk"])

        result = {"run_id": run_id, "plan": plan, "data": data, "forecast": fc,
                  "critic": critique, "prescription": None, "approved": False}
        if not critique["ok"]:
            result["blocked"] = critique["notes"]
            flush()
            return result

        with trace("step_5_prescribe", run_id=run_id):
            prescription = self.drafter.run(question, data, fc, fc["risk"])

        self._store(run_id, fc["risk"], prescription)
        result["prescription"] = prescription

        if approve:
            result["approved"] = True
            self.ch.command(
                "ALTER TABLE factur.prescriptions UPDATE approved_by = 'DAF' WHERE run_id = {r}",
                parameters={"r": run_id},
            )
        flush()
        return result

    def _store(self, run_id, risk, prescription: dict) -> None:
        self.ch.insert("factur.prescriptions", [[
            run_id, None, risk["label"],
            None if risk["breach_day"] is None else risk["breach_day"],
            prescription["action"], prescription["reasoning"], prescription["draft"],
            "", 0.0,
        ]], column_names=["run_id", "created_at", "risk_level", "breach_day",
                          "action", "reasoning", "draft", "approved_by", "agent_cost_eur"])
