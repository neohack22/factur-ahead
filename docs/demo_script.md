# Script de démo (5 minutes) — calé sur le barème 100 points

Objectif : que le jury coche chaque critère au fil de la démo.
Vérifications systématiques du jury : les prévisions viennent de Timestral,
et chaque run d'agent apparaît dans Langfuse.

| Minute | Étape démo | Ce que ça prouve |
|---|---|---|
| 0:00–0:45 | **1. La question.** « Faut-il s'inquiéter pour la trésorerie des 4 prochaines semaines ? » (ou déclenchement live : on injecte un refus de facture) | Décision & impact |
| 0:45–1:30 | **2. Le plan de l'orchestrateur.** Mistral Large 4 affiche les étapes et l'agent qui prend chacune (data, forecast, critic, drafter) | Multi-agent design (25 pts) |
| 1:30–2:30 | **3. Le SQL et l'appel Timestral.** Montrer la requête ClickHouse et la ligne `TimestralForecaster.forecast(...)` qui produit les q10/q50/q90 | Forecast quality + ClickHouse at scale |
| 2:30–3:30 | **4. La décision avec sa fourchette.** « Couvrir le q10 à 61 k€ sur 28 j, seuil franchi vers J+17 → décaler 12 k€ de fournisseurs et relancer Client 17 (4,8 k€ en retard) ; au médian, rien à faire » | Forecast + prescription quality (25 pts) |
| 3:30–4:30 | **5. La trace Langfuse du run exact**, avec latence et coût ; l'eval scoré sur la prescription ; le backtest (MAE, WAPE, couverture q10–q90) | Observabilité & éval (20 pts) |
| 4:30–5:00 | **Gate humain.** Le mail de relance part seulement après validation du DAF ; les données sont synthétiques, rien ne touche le réel | Règle « rien sans humain » |

## Phrases à retenir

- « Une PME rentable peut manquer de cash ; la compta le montre à la clôture, nous on le montre 3 semaines avant. »
- « Les nombres viennent de Timestral, jamais du LLM. Le LLM décide quoi prévoir et quoi en faire. »
- « Une prévision sans fourchette ne sert à rien : on commande sur le q90, on alerte sur le q10. »
- « Un run non tracé n'a pas eu lieu. »

## Si ça casse en live

1. Backup vidéo de la démo (rendue avant 16:00).
2. Les quantiles sont stockés dans `factur.forecasts` : on peut rejouer l'étape 4 sans rappeler le modèle.
3. La trace Langfuse du run de préparation est déjà dans le projet de démo.
