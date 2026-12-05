# Sources de données réelles — mapping vers le pipeline

Le jeu synthétique (`synth/`) reste le format interne du pipeline, mais ses paramètres
et ses covariates sont calibrés sur quatre sources réelles. Chaque adapter de `ingest/`
produit soit une table de calibration ClickHouse, soit un DataFrame de covariates.

| Source | Ce qu'on en tire | Où ça atterrit | Rôle dans le pipeline |
|---|---|---|---|
| **FNFE-MPE / Factur-X** (GitHub) | Structure réelle des XML de factures (montants, échéances, types 380/386/503) et fichiers CDAR de cycle de vie (Déposée, Rejetée, Acceptée, Encaissée) | Validation du schéma `factur.invoices` / `invoice_events` ; taux de rejet réels en prior du générateur | Vraisemblance de la donnée |
| **Kaggle Customer Invoice Dataset** | Logs B2B pluriannuels : `invoice_date`, `due_date`, `payment_date`, `dispute_flag` | `factur.calibration_delays` : distribution des retards par profil client, taux de litige | **Cibles** d'entraînement/backtest réalistes pour Timestral |
| **INPI Open Data** (data.inpi.fr) | Comptes de résultat annuels de PME françaises réelles | `factur.calibration_sig` : VA, EBE, charges de personnel par secteur | Baselines SIG + seuil de sécurité de trésorerie (`CASH_SAFETY_THRESHOLD`) + sorties fixes |
| **Banque de France Webstat & INSEE BDM** | Indices mensuels de chiffre d'affaires sectoriels (saisonnalité), défaillances d'entreprises, délais de paiement B2B | `factur.macro_covariates` (mensuel, interpolé en journalier) | **Covariates** past + known-future pour Timestral |

## Pourquoi ce découpage

- Les **cibles** (encaissements, facturé, refusé) viennent du flux de facturation :
  Kaggle donne la dynamique de paiement réelle, FNFE-MPE donne la structure et les
  taux de rejet réels du flux français.
- Les **covariates** macro (saisonnalité sectorielle, délais B2B agrégés) sont
  *connus dans le futur* à court terme (indices publiés, calendrier) : c'est exactement
  le canal `known_covariates` de Timestral déjà câblé dans `forecast/engine.py`.
- L'**INPI** ne sert pas à prévoir mais à chiffrer : un seuil de trésorerie et des
  sorties fixes qui viennent de vrais comptes, pas d'un chiffre inventé — c'est ce que
  le jury vérifie sur « un call qu'un expert signerait ».

## Licences

- FNFE-MPE : échantillons publics de spécifications Factur-X (voir le dépôt source).
- Kaggle : licence du dataset d'origine, à citer dans le README de soumission.
- INPI : Licence Ouverte / Etalab 2.0.
- INSEE BDM / Banque de France Webstat : réutilisation libre avec mention de la source.
