# Cas d'usage Factur-Ahead (UC1–UC6) — statut et priorités

Chaque cas suit la règle du hackathon : Timestral prévoit avec une fourchette
q10 / q50 / q90, les agents prescrivent une action qu'un opérationnel validerait,
un humain approuve avant toute action réelle.

| UC | Sujet | Prévision Timestral | Prescription | Statut dans le scaffold |
|---|---|---|---|---|
| **UC1** | Trésorerie prédictive | Encaissements/décaissements quotidiens 30–60 j, délai par client | Relancer tel client, décaler tel fournisseur, mobiliser ligne/affacturage — montant et date chiffrés | ✅ **Implémenté** : `agents/cash_agent.py` (solde stress q10 / central q50 / favorable q90, date de franchissement, clients à relancer) |
| **UC2** | Rejets et refus | Taux de rejet/refus et délai de transmission quotidiens, par client / plateforme (PA) / motif | Corriger les données du client X, appeler le client Y avant échéance, escalader vers la PA qui se dégrade | ✅ **Implémenté** : `agents/specialists.py::RejectionAgent` (taux de rejet prévu par PA, PA en dégradation, cash bloqué) — tables + vue dans `sql/003_use_cases.sql` |
| **UC3** | Fraude et anomalies fournisseurs | Score d'anomalie Timestral sur montants et volumes par fournisseur | Bloquer/flagger la facture, vérifier le changement d'IBAN, doubler le paiement | ✅ **Implémenté (règles)** : `FraudAgent` (doublons, changements d'IBAN, montants > 4σ, paiement retenable) — score Timestral q99 par fournisseur = prochaine étape |
| **UC4** | TVA prévisionnelle | TVA collectée et déductible du mois à venir | Provisionner la TVA à décaisser ; alerter si le décaissement fait passer le solde sous le seuil | ✅ **Implémenté** : `VatAgent` (Timestral sur TVA collectée/déductible, échéance de paiement, effet sur le solde) — vue `v_vat_daily` |
| **UC5** | SIG et ratios en temps réel | CA, achats, consommations du mois suivant → marge commerciale, VA, EBE prévisionnels | « Le taux de marge passe sous 28 % dans le scénario bas : renégocier tel fournisseur / revoir les prix de telle gamme » | ✅ **Implémenté (rythme courant + baseline INPI)** : `SigAgent` — prévision mensuelle Timestral à ajouter quand l'historique mensuel le permet |
| **UC6** | Acomptes et encaissements sans facture | Volume d'encaissements d'avance attendus par client ; anomalie = encaissement sans facture d'acompte (386) attachée | Émettre la facture d'acompte manquante (386), corriger la facture finale (cas 21) ou émettre un avoir (503) | ⚪ Roadmap : détection essentiellement rule-based sur `invoice_events` × `invoices` |

## Recommandation pour la démo (5 minutes, barème 100 pts)

Le barème récompense la **profondeur** (backtest, prescription experte, observabilité),
pas l'étendue. Stratégie conseillée :

1. **UC1 à fond** (`python -m app.demo`) — c'est le cœur : backtest propre, projection q10,
   prescription chiffrée.
2. **UC2 en différenciateur** — le taux de rejet par PA est une donnée que personne
   d'autre n'aura, ancrée sur le chiffre réel « 46 % des PA non fiables ».
3. **Full health check en fin de démo** (`python -m app.demo --full`) : l'orchestrateur
   montre le résumé UC1 à UC5 d'un coup — extensibilité immédiate, sans code en live.
4. **UC6 mentionné comme roadmap** — une slide, pas de code en démo.

La matrice UC1–UC6 complète reste dans le pitch : elle répond à « et après ? »
avec un produit qui couvre tout le cycle de trésorerie de la PME.

## Changements de schéma pour UC2 (à faire en priorité si on l'attaque)

```sql
ALTER TABLE factur.invoices ADD COLUMN IF NOT EXISTS platform LowCardinality(String) DEFAULT '';
ALTER TABLE factur.invoices ADD COLUMN IF NOT EXISTS rejection_reason LowCardinality(String) DEFAULT '';
```

Plus une vue `v_rejections_by_platform` (jour × PA × motif) et l'ajout du taux de
rejet comme variate dans `forecast/engine.py`.
