"""Banque de France Webstat & INSEE BDM : covariates macro mensuelles.

- Indices mensuels de chiffre d'affaires sectoriels (saisonnalité) -> covariate
  past + known-future pour Timestral (le calendrier de publication est connu).
- Défaillances d'entreprises et délais de paiement B2B agrégés -> contexte du risque.

Les séries INSEE BDM s'identifient par idbank (https://www.insee.fr/fr/statistiques)
et se téléchargent en CSV via l'API BDM ; Webstat propose les mêmes flux côté
Banque de France. Les idbank utilisés sont paramétrables par variable d'environnement.
"""

from __future__ import annotations

import io
import os
import urllib.request

import pandas as pd

BDM_BASE = "https://bdm.insee.fr/series/sdmx/data/SERIES_BDM/{idbank}"

IDBANKS = {
    # À ajuster : idbank des indices de CA sectoriels (INSEE, indices d'affaires)
    "sector_turnover": os.getenv("INSEE_IDBANK_TURNOVER", ""),
    # À ajuster : idbank des défaillances d'entreprises (INSEE)
    "bankruptcies": os.getenv("INSEE_IDBANK_BANKRUPTCIES", ""),
}


def fetch_bdm_series(idbank: str) -> pd.Series:
    if not idbank:
        raise SystemExit("Définissez INSEE_IDBANK_TURNOVER / INSEE_IDBANK_BANKRUPTCIES (idbank INSEE BDM).")
    url = BDM_BASE.format(idbank=idbank) + "?startPeriod=2015-01&format=csv"
    with urllib.request.urlopen(url, timeout=60) as resp:
        df = pd.read_csv(io.BytesIO(resp.read()))
    value_col = next(c for c in df.columns if c.upper() in ("VALUE", "OBS_VALUE"))
    date_col = next(c for c in df.columns if "PERIOD" in c.upper() or "DATE" in c.upper())
    s = df.set_index(date_col)[value_col]
    s.index = pd.to_datetime(s.index).to_period("M")
    return s.sort_index().rename(idbank)


def monthly_covariates() -> pd.DataFrame:
    parts = {}
    for name, idbank in IDBANKS.items():
        if idbank:
            parts[name] = fetch_bdm_series(idbank)
    if not parts:
        raise SystemExit("Aucun idbank configuré — voir IDBANKS en tête de fichier.")
    out = pd.concat(parts.values(), axis=1)
    out.columns = list(parts)
    os.makedirs("data", exist_ok=True)
    out.to_csv("data/macro_covariates.csv")
    return out


def to_daily_known_future(monthly: pd.DataFrame, daily_index: pd.DatetimeIndex,
                          horizon_days: int = 28) -> pd.DataFrame:
    """Interpole en journalier ; les valeurs restent connues à venir (publication planifiée)."""
    periods = daily_index.to_period("M").union(monthly.index)
    daily = monthly.reindex(periods).interpolate()
    end = (daily_index.max() + pd.Timedelta(days=horizon_days)).to_period("M")
    return daily.loc[daily_index.min().to_period("M"): end]


if __name__ == "__main__":
    print(monthly_covariates().tail())
