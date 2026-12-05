"""INPI Open Data (data.inpi.fr) : comptes de résultat annuels de PME françaises.

Sert à ancrer les baselines SIG (marge, VA, EBE) et à fixer le seuil de sécurité
de trésorerie et les sorties fixes (charges de personnel) sur des chiffres réels,
pas inventés — c'est ce que le jury vérifie sur la qualité de la prescription.
"""

from __future__ import annotations

import json
import os
import urllib.request

API_BASE = "https://data.inpi.fr"


def fetch_income_statement(siren: str, token: str | None = None) -> dict:
    """Récupère le dernier compte de résultat publié pour un SIREN.

    L'API data.inpi.fr exige un jeton (création gratuite) ; les données sont
    réutilisables sous Licence Ouverte / Etalab 2.0.
    """
    url = f"{API_BASE}/search/companies/{siren}/financial"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def sig_baselines(income_statement: dict) -> dict:
    """Extrait les agrégats SIG utiles au copilote.

    Champs attendus (libellés INPI, tolérants aux variantes) : chiffre d'affaires
    net, achats consommés, charges de personnel, valeur ajoutée, EBE.
    """
    def pick(*names: str) -> float | None:
        for n in names:
            v = income_statement.get(n)
            if v is not None:
                return float(v)
        return None

    ca = pick("chiffre_d_affaires_net", "CA_net")
    if not ca:
        return {}
    achats = pick("achats_consommes", "consommations") or 0.0
    personnel = pick("charges_de_personnel", "charges_personnel") or 0.0
    va = pick("valeur_ajoutee") or (ca - achats)
    ebe = pick("excedent_brut_exploitation", "EBE") or (va - personnel)
    return {
        "ca": ca,
        "achats_consommes": achats,
        "charges_personnel": personnel,
        "valeur_ajoutee": va,
        "ebe": ebe,
        "taux_marge_commerciale": round(va / ca, 3),
        # Seuil de trésorerie : un mois de charges de personnel + charges externes
        "safety_threshold_suggestion": round((personnel + achats) / 12, 0),
    }


def run(siren: str) -> dict:
    token = os.getenv("INPI_TOKEN")
    data = fetch_income_statement(siren, token)
    report = sig_baselines(data)
    os.makedirs("data", exist_ok=True)
    json.dump(report, open("data/inpi_baselines.json", "w"), indent=1, ensure_ascii=False)
    print(json.dumps(report, indent=1, ensure_ascii=False))
    return report


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        raise SystemExit("Usage : python -m ingest.inpi <SIREN>")
    run(sys.argv[1])
