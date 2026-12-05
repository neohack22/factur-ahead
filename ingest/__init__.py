"""Adapters vers les sources de données réelles.

Chaque module est autonome et peut être lancé seul :

    python -m ingest.kaggle_invoices   # calibration des retards et litiges
    python -m ingest.fnfe_mpe          # validation du schéma + taux de rejet
    python -m ingest.inpi              # baselines SIG + seuil de trésorerie
    python -m ingest.banque_france     # covariates macro mensuelles

Voir docs/data_sources.md pour le mapping complet.
"""
