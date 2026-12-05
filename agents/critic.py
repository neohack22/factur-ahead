"""Critic agent : bloque toute prescription si les chiffres ou la donnée sont douteux."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .tracing import observed


class CriticAgent:
    @observed("critic_agent")
    def run(self, data: dict, forecast: dict, risk: dict) -> dict:
        cash = forecast["cash_in"]
        checks = {
            "quantiles_ordonnes": bool(np.all(cash["q10"] <= cash["q50"])
                                      and np.all(cash["q50"] <= cash["q90"])),
            "encaissements_positifs": bool(np.all(cash["q50"] >= 0)),
            "solde_projecte_fini": bool(np.isfinite(risk["path"]).all()),
            "donnees_fraiches": bool(data["series"].day.max() >= pd.Timestamp.today() - pd.Timedelta(days=3)),
        }
        return {"ok": all(checks.values()), "checks": checks,
                "notes": [k for k, v in checks.items() if not v]}
