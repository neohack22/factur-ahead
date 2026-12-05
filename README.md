# Factur-Ahead

Copilote de trésorerie préventive pour PME, construit sur le flux d'e-facturation française.

Une PME rentable peut manquer de cash : retards de paiement, factures refusées, avoirs.
La comptabilité classique ne le montre qu'à la clôture, quand il est trop tard pour agir
à moindre coût. Depuis le 1er septembre 2026, les factures circulent en temps réel sous
forme structurée (73 M factures, 248 Md€ au 3/12/2026 selon la DGFiP). Factur-Ahead
transforme ce flux en alerte anticipée et en décision chiffrée.

**Forecast, then prescribe** — comme l'exige le hackathon :

1. **Forecast** — Timestral prévoit encaissements, montants facturés et refusés sur 28 jours,
   avec une fourchette q10 / q50 / q90 par jour, appelé depuis SQL sur ClickHouse.
   Les known-future covariates portent les échéances déjà connues des factures émises.
2. **Prescribe** — Mistral Large 4 orchestre les agents, projette le solde de trésorerie
   dans le scénario pessimiste (q10) et propose l'action proportionnée :
   relancer un client, corriger une facture, décaler un fournisseur, affacturage
   en dernier recours. Rien ne part sans validation humaine (le DAF).

## Architecture

Un agent spécialiste par cas d'usage ; chaque agent suit le même schéma :
SQL sur ClickHouse → prévision Timestral (q10 / q50 / q90) → faits.
L'orchestrateur planifie, combine et fixe le niveau de risque ; le Critic vérifie ;
un humain approuve. **Règle : tout nombre sur le futur vient de Timestral.**

```
   question / trigger (ou « full health check » : UC1→UC5)
                        │
              ┌─────────▼──────────┐
              │ ORCHESTRATOR       │  planifie · combine les faits
              │ Mistral Large 4    │  risque : vert / jaune >21 j /
              └──┬───┬───┬───┬───┬──┘  orange 7–21 j / rouge <7 j
     ┌───────────┘   │   │   │   └──────────┐
     ▼               ▼   ▼   ▼              ▼
  cash_agent   rejection  fraud  vat    sig
   (UC1)        _agent    _agent _agent _agent
   solde q10/   taux par  doublons TVA   SIG vs
   q50/q90,     PA, cash  IBAN,   col./  baseline
   breach,      bloqué    4σ      déd.   INPI
     │               │    │        │      │
     └───────────────┴──┬─┴────────┴──────┘
                        ▼
          ClickHouse (données, prévisions, sorties)
          Langfuse   (traces, evals, coût par run)
                        ▼
            Validation humaine (DAF) → prescription
```

## Installation

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # remplir MISTRAL_API_KEY, ClickHouse, Langfuse
```

Télécharger les poids Timestral en avance (837 MB pour le 209M) :

```bash
python -c "from timestral import TimestralForecaster; TimestralForecaster.from_pretrained('mistralai/Timestral-209M')"
```

## Démarrage rapide

```bash
# 1. Schéma + données synthétiques (flux d'e-factures d'une PME, 2 ans)
python -m synth.generate

# 2. Backtest (fenêtres jamais vues par le modèle)
python -m backtest.backtest

# 3. Une question, ou le full health check UC1→UC5
python -m app.demo "Faut-il s'inquiéter pour la trésorerie des 4 prochaines semaines ?"
python -m app.demo --full
```

## Conformité aux règles du hackathon

| Règle | Comment c'est respecté |
|---|---|
| Timestral fait les prévisions | Les quantiles viennent de `TimestralForecaster`, jamais du LLM ; appel via SQL/ClickHouse |
| Tout atterrit dans ClickHouse | Données, chaque prévision (horodatée, taille de modèle), chaque sortie d'agent |
| Tout apparaît dans Langfuse | Chaque run d'agent est tracé (prompts, SQL, coût, latence) |
| Un backtest | `backtest/backtest.py` : MAE, WAPE et couverture des intervalles q10–q90 |
| Rien de réel sans humain | Gate d'approbation explicite avant toute action ; les données sont synthétiques |
| Dire ce qui est nouveau | Ce dépôt est le code écrit pendant l'événement |

## Données

Jeu de données synthétique (générateur dans `synth/`) mimant un flux d'e-facturation :
cycle de vie complet (déposée, rejetée, refusée, approuvée, litige, encaissée),
acomptes (type 386), avoirs (type 503), retards de paiement hétérogènes par client.
Il n'existe pas encore de jeu public de flux d'e-factures ; le générateur est remplaçable
par un connecteur vers une plateforme agréée sans changer le reste du code.

Le synthétique est **calibré sur quatre sources réelles** (adapters dans `ingest/`) :

- **FNFE-MPE / Factur-X** (GitHub) : XML de factures officiels + statuts CDAR →
  validation du schéma et taux de rejet réels (`python -m ingest.fnfe_mpe`)
- **Kaggle Customer Invoice Dataset** : retards de paiement et litiges B2B réels →
  calibration des cibles (`python -m ingest.kaggle_invoices`)
- **INPI Open Data** : comptes de résultat de PME françaises → baselines SIG
  (VA, EBE) et seuil de trésorerie (`python -m ingest.inpi <SIREN>`)
- **Banque de France Webstat & INSEE BDM** : saisonnalité sectorielle et défaillances →
  covariates past/known-future pour Timestral (`python -m ingest.banque_france`)

Détail du mapping : [docs/data_sources.md](docs/data_sources.md).
Matrice des cas d'usage UC1–UC6 et priorités de démo : [docs/use_cases.md](docs/use_cases.md).
Script de démo 5 minutes calé sur le barème : [docs/demo_script.md](docs/demo_script.md).
