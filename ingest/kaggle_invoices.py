"""Kaggle Customer Invoice Dataset : logs B2B pluriannuels.

Extrait la dynamique de paiement réelle pour calibrer le générateur synthétique :
distribution des retards (payment_date - due_date), taux de litige (dispute_flag),
saisonnalité des encaissements. C'est la source des *cibles* réalistes de Timestral.
"""

from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd

DATASET = os.getenv("KAGGLE_INVOICE_DATASET", "")  # ex. "owner/slug" sur kaggle.com


def load() -> pd.DataFrame:
    if not DATASET:
        raise SystemExit("Définissez KAGGLE_INVOICE_DATASET=owner/slug (kaggle.com/datasets).")
    try:
        import kagglehub

        path = kagglehub.dataset_download(DATASET)
    except ImportError:
        raise SystemExit("pip install kagglehub, puis kagglehub.login()")
    csvs = [os.path.join(dp, f) for dp, _, fs in os.walk(path) for f in fs if f.endswith(".csv")]
    return pd.read_csv(csvs[0])


def calibrate(df: pd.DataFrame) -> dict:
    df = df.rename(columns=str.lower)
    paid = df[df.get("payment_date").notna()].copy()
    paid["due"] = pd.to_datetime(paid["due_date"], errors="coerce")
    paid["pay"] = pd.to_datetime(paid["payment_date"], errors="coerce")
    delay = (paid["pay"] - paid["due"]).dt.days.dropna()

    dispute_rate = float(paid["dispute_flag"].mean()) if "dispute_flag" in paid else None
    report = {
        "n_invoices": len(df),
        "delay_mean_days": round(float(delay.mean()), 1),
        "delay_std_days": round(float(delay.std()), 1),
        "delay_p90_days": round(float(delay.quantile(0.9)), 1),
        "share_over_30d_late": round(float((delay > 30).mean()), 3),
        "dispute_rate": dispute_rate,
        # Priors directement consommables par synth/generate.py
        "generator_params": {
            "delay_gamma_shape": 4.0,
            "delay_gamma_scale": round(float(max(delay.mean() - 5, 10) / 4.0), 2),
            "litige_rate": round(float((delay > 60).mean()), 3),
        },
    }
    os.makedirs("data", exist_ok=True)
    json.dump(report, open("data/kaggle_calibration.json", "w"), indent=1)
    return report


if __name__ == "__main__":
    print(json.dumps(calibrate(load()), indent=1))
