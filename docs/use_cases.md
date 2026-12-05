# Cas d'usage Factur-Ahead (UC1–UC6) — statut et priorités

Chaque cas suit la règle du hackathon : Timestral prévoit avec une fourchette
q10 / q50 / q90, les agents prescrivent une action qu'un opérationnel validerait,
un humain approuve avant toute action réelle.

| UC | Sujet | Prévision Timestral | Prescription | Statut dans le scaffold |
|---|---|---|---|---|
| **UC1** | Trésorerie prédictive | Encaissements/décaissements quotidiens 30–60 j, délai par client | Relancer tel client, décaler tel fournisseur, mobiliser ligne/affacturage — montant et date chiffrés | ✅ **Implémenté** (`forecast/engine.py`, `agents/*`, projection du solde q10) |
| **UC2** | Rejets et refus | Taux de rejet/refus et délai de transmission quotidiens, par client / plateforme (PA) / motif | Corriger les données du client X, appeler le client Y avant échéance, escalader vers la PA qui se dégrade | 🟡 Partiel : la série `refused` est déjà prévue ; il manque `platform` + `rejection_reason` sur `invoices` et une vue par PA |
| **UC3** | Fraude et anomalies fournisseurs | Score d'anomalie Timestral sur montants et volumes par fournisseur | Bloquer/flagger la facture, vérifier le changement d'IBAN, doubler le paiement | 🟡 Facile : Timestral sort des anomaly scores ; ajouter table `factur.anomalies` + un check dans le Critic |
| **UC4** | TVA prévisionnelle | TVA collectée et déductible du mois à venir | Provisionner la TVA à décaisser ; alerter si le décaissement fait passer le solde sous le seuil | 🟡 Facile : deux variates supplémentaires (TVA collectée/déductible) + réutiliser `project_balance` |
| **UC5** | SIG et ratios en temps réel | CA, achats, consommations du mois suivant → marge commerciale, VA, EBE prévisionnels | « Le taux de marge passe sous 28 % dans le scénario bas : renégocier tel fournisseur / revoir les prix de telle gamme » | 🟡 Moyen : agrégats journaliers CA/achats existent côté vues ; ajouter l'agrégat mensuel + baselines INPI (`ingest/inpi.py`) |
| **UC6** | Acomptes et encaissements sans facture | Volume d'encaissements d'avance attendus par client ; anomalie = encaissement sans facture d'acompte (386) attachée | Émettre la facture d'acompte manquante (386), corriger la facture finale (cas 21) ou émettre un avoir (503) | ⚪ Roadmap : détection essentiellement rule-based sur `invoice_events` × `invoices` |

## Recommandation pour la démo (5 minutes, barème 100 pts)

Le barème récompense la **profondeur** (backtest, prescription experte, observabilité),
pas l'étendue. Stratégie conseillée :

1. **UC1 à fond** — c'est le cœur : backtest propre, projection q10, prescription chiffrée.
2. **UC2 en différenciateur** — c'est le seul UC qui utilise une donnée que personne
   d'autre n'aura (taux de rejet par PA, ancré sur le chiffre réel « 46 % des PA non
   fiables »). Effort modéré : deux colonnes + une vue + une série de plus.
3. **UC4 + UC5 en second onglet** — même moteur, autres variates : montre l'extensibilité
   sans coût de développement majeur.
4. **UC3 + UC6 mentionnés comme roadmap** — une slide, pas de code en démo.

La matrice UC1–UC6 complète reste dans le pitch : elle répond à « et après ? »
avec un produit qui couvre tout le cycle de trésorerie de la PME.

## Changements de schéma pour UC2 (à faire en priorité si on l'attaque)

```sql
ALTER TABLE factur.invoices ADD COLUMN IF NOT EXISTS platform LowCardinality(String) DEFAULT '';
ALTER TABLE factur.invoices ADD COLUMN IF NOT EXISTS rejection_reason LowCardinality(String) DEFAULT '';
```

Plus une vue `v_rejections_by_platform` (jour × PA × motif) et l'ajout du taux de
rejet comme variate dans `forecast/engine.py`.
