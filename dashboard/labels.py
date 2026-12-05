"""
Every on-screen word of the dashboard, in French and English
============================================================
Why one place: the main screens speak to the owner of an SME, not to an expert. Each main screen
answers ONE question with short sentences and euro amounts. Pages call t("key") and never write
text themselves, so the wording (and the language) changes here without touching any page.

Language: French by default (the user of the product), English with the switch in the sidebar
(the jury pitch). The choice lives in st.session_state["lang"].

Wording rules for the main screens (Aujourd'hui, Mon argent à venir, À valider):
  - no technical names (Timestral, ClickHouse, Mistral, agent, run, q10/q50/q90, UC1..UC6);
  - scenarios: "si ça se passe mal / probable / si ça se passe bien";
  - colours only for urgency (red = now, orange = watch, green = fine), never for categories.
The agents' demo texts are rewritten here for display only: the data and amounts are unchanged,
amounts are always taken from the data (placeholders {amount}).
"""

import streamlit as st

DEFAULT_LANG = "fr"

TEXT = {
    "fr": {
        # Sidebar and navigation
        "lang_label": "Langue",
        "brand_sub": "Copilote de trésorerie pour PME",
        "nav_main": "Mon entreprise",
        "nav_how": "Comment ça marche",
        "page_today": "Aujourd'hui",
        "page_money": "Mon argent à venir",
        "page_approve": "À valider",
        "page_agents": "Les agents au travail",
        "page_accuracy": "Test de précision",
        "analysis_of": "ANALYSE DU",
        "demo_badge": "données de démo",
        # Urgency (the only colours of the main screens)
        "sev_red": "À faire maintenant",
        "sev_orange": "À surveiller",
        "sev_green": "Tout va bien",
        "fraud_first": "Paiement suspect : à traiter aujourd'hui",
        # Categories (no colour)
        "cat_UC1": "Trésorerie", "cat_UC2": "Factures refusées", "cat_UC3": "Fraude possible",
        "cat_UC4": "TVA", "cat_UC5": "Marge", "cat_UC6": "Acomptes",
        # Scenarios
        "bad": "Si ça se passe mal", "likely": "Probable", "good": "Si ça se passe bien",
        "past": "Passé", "safety_line": "Seuil de sécurité",
        # Today
        "today_kicker": "Aujourd'hui · est-ce que je vais manquer d'argent ?",
        "risk_l1": "Attention : votre trésorerie peut passer",
        "risk_l2": "sous {threshold} le",
        "safe_l1": "Tout va bien",
        "safe_l2": "pour les 4 prochaines semaines",
        "safe_pill": "aucun risque",
        "to_avoid": "Pour l'éviter :",
        "remind_n": "relancer {n} clients ({amount})",
        "remind_1": "relancer 1 client ({amount})",
        "block_n": "bloquer un paiement suspect ({amount})",
        "other_n": "{n} autres actions ({amount})",
        "and": "et",
        "see_actions": "Voir les actions",
        "chart_title": "Mon solde : les 3 derniers mois et les 4 prochaines semaines",
        "chart_note": "Ligne rouge : votre seuil de sécurité ({threshold}). Zone orange : ce qui peut arriver "
                      "si les clients paient en retard.",
        "below_note": "{date} : passage sous le seuil",
        "alerts_title": "Les 6 points surveillés",
        "see_figures": "Voir les chiffres",
        # Money to come
        "money_kicker": "Mon argent à venir · combien va rentrer et sortir ?",
        "var_cash_in": "Entrées d'argent", "var_cash_out": "Sorties d'argent", "var_revenue": "Chiffre d'affaires",
        "money_l1": "{what} sur les 4 prochaines semaines :",
        "money_l2": "environ {amount}",
        "range_pill": "de {low} à {high}",
        "money_caption": "Entre {low} si ça se passe mal et {high} si ça se passe bien.",
        "weekly": "Par semaine",
        "per_day": "€ par jour", "per_week": "€ par semaine",
        "money_note": "Noir : ce qui s'est passé. Bleu : le plus probable. Zone bleue : de « si ça se passe mal » "
                      "à « si ça se passe bien ».",
        "weekly_note": " Par semaine, la zone est un peu plus large que la réalité.",
        # To approve
        "approve_kicker": "À valider · qu'est-ce que je dois faire ?",
        "approve_l1": "{n} actions à valider,",
        "approve_1": "1 action à valider,",
        "at_stake": "{amount} en jeu",
        "approve_l2": "rien n'est envoyé sans votre accord",
        "none_left": "Aucune action à valider pour l'instant",
        "none_left_l2": "tout a été traité",
        "approve_caption": "Les plus urgentes sont en haut. Lisez le message, puis validez ou refusez.",
        "see_message": "Voir le message",
        "approve": "Valider", "reject": "Refuser",
        "approved": "Validé", "rejected": "Refusé",
        "toast_approved": "Validé : {action}. Rien n'est envoyé (démo).",
        "toast_rejected": "Refusé : {action}.",
        # How it works: agents
        "agents_kicker": "Comment ça marche · les agents au travail",
        "agents_l1": "{mistral} confie l'analyse à 6 spécialistes,",
        "agents_l2": "un critique vérifie avant toute proposition",
        "agents_pill": "vous décidez",
        "agents_caption": "Chaque spécialiste interroge ClickHouse en SQL, puis prévoit avec Timestral.",
        "pipeline": ["Orchestrateur", "6 spécialistes", "critique", "rédacteur", "vous"],
        "run_now": "Lancer les agents maintenant",
        "run_local_only": "Le lancement en direct demande Timestral, installé seulement sur le PC de l'équipe. "
                          "Le dernier run enregistré dans ClickHouse est affiché ci-dessous.",
        "run_date": "Date d'analyse", "run_question": "Question à l'orchestrateur",
        "run_question_default": "Bilan complet : trésorerie, refus, fraude, TVA, marge, acomptes",
        "run_button": "Lancer les agents",
        "latest_run": "Dernier run réel",
        "critic_title": "Critique (Mistral Small) : verdict avant rédaction",
        "guardrail": "Garde-fou",
        "guardrail_txt": "Si le critique rejette l'analyse deux fois, le run s'arrête avec "
                         "<b>needs_human_review</b> : aucune action n'est rédigée.",
        "handoff": "Passage de relais",
        "handoff_txt": "Le rédacteur écrit les actions ; elles attendent <b>votre validation</b> sur l'écran À valider.",
        "how_made": "Comment une prévision est faite",
        "sql_title": "SQL lancé par l'agent sur ClickHouse",
        "timestral_title": "Appel Timestral sur cet historique",
        "scores_title": "Scores d'évaluation du run (envoyés à Langfuse)",
        "sample": "valeurs d'exemple",
        "cost": "Coût", "per_run": "par run complet", "duration": "Durée", "llm_calls": "{n} appels LLM",
        "open_langfuse": "Ouvrir le dernier run réel dans Langfuse",
        # How it works: accuracy
        "acc_kicker": "Comment ça marche · test de précision",
        "acc_l1": "{model} fait mieux que la méthode simple",
        "acc_l2": "sur {wins} tests sur {n}",
        "acc_caption": "On se place dans le passé, on prévoit {h} jours sans voir la suite, puis on compare avec "
                       "ce qui s'est vraiment passé. {n_cut} dates × {n_var} séries = {n} tests, "
                       "{days} jours vérifiés au total. Erreur (WAPE) = erreur moyenne, plus bas = mieux.",
        "acc_source_real": "Résultats réels lus dans ClickHouse (table backtests).",
        "acc_source_demo": "ClickHouse injoignable : valeurs de démonstration.",
        "acc_tile": "erreur {ts} contre {naive} pour la méthode simple · gagne {w}/{k} · "
                    "{cov} de la réalité dans la fourchette (objectif 80 %)",
        "acc_chart": "Erreur à chaque test : {model} (bleu) contre la méthode simple (orange). Plus court = mieux.",
        "naive_explained": "Méthode simple : chaque jour est prévu identique au même jour de la semaine "
                           "précédente (lundi prochain = lundi dernier). C'est ce qu'on ferait sans outil : "
                           "le modèle doit faire mieux.",
        "naive": "Méthode simple",
        "honest": "Ce qui marche moins bien",
        "honest_worse": "{what} : erreur moyenne {ts} contre {naive} pour la méthode simple, le modèle ne fait pas mieux ici.",
        "honest_cov": "{what} : la fourchette contient la réalité {cov} du temps pour un objectif de 80 %.",
        "honest_none": "Rien à signaler : le modèle gagne partout et la fourchette tient son objectif.",
        "see_data": "Voir les données",
    },
    "en": {
        "lang_label": "Language",
        "brand_sub": "Cash co-pilot for French SMEs",
        "nav_main": "My business",
        "nav_how": "How it works",
        "page_today": "Today",
        "page_money": "My money to come",
        "page_approve": "To approve",
        "page_agents": "Agents at work",
        "page_accuracy": "Accuracy test",
        "analysis_of": "ANALYSIS OF",
        "demo_badge": "demo data",
        "sev_red": "Act now",
        "sev_orange": "Watch",
        "sev_green": "All good",
        "fraud_first": "Suspicious payment: act today",
        "cat_UC1": "Cash", "cat_UC2": "Rejected invoices", "cat_UC3": "Possible fraud",
        "cat_UC4": "VAT", "cat_UC5": "Margin", "cat_UC6": "Deposits",
        "bad": "If things go wrong", "likely": "Likely", "good": "If things go well",
        "past": "Past", "safety_line": "Safety line",
        "today_kicker": "Today · will I run out of money?",
        "risk_l1": "Warning: your cash could fall",
        "risk_l2": "below {threshold} on",
        "safe_l1": "All good",
        "safe_l2": "for the next 4 weeks",
        "safe_pill": "no risk",
        "to_avoid": "To avoid it:",
        "remind_n": "remind {n} customers ({amount})",
        "remind_1": "remind 1 customer ({amount})",
        "block_n": "block a suspicious payment ({amount})",
        "other_n": "{n} other actions ({amount})",
        "and": "and",
        "see_actions": "See the actions",
        "chart_title": "My balance: the last 3 months and the next 4 weeks",
        "chart_note": "Red line: your safety line ({threshold}). Orange zone: what can happen if customers pay late.",
        "below_note": "{date}: below the line",
        "alerts_title": "The 6 things we watch",
        "see_figures": "See the figures",
        "money_kicker": "My money to come · how much comes in and goes out?",
        "var_cash_in": "Money in", "var_cash_out": "Money out", "var_revenue": "Sales",
        "money_l1": "{what} over the next 4 weeks:",
        "money_l2": "about {amount}",
        "range_pill": "{low} to {high}",
        "money_caption": "Between {low} if things go wrong and {high} if things go well.",
        "weekly": "Per week",
        "per_day": "€ per day", "per_week": "€ per week",
        "money_note": "Black: what happened. Blue: most likely. Blue zone: from 'if things go wrong' "
                      "to 'if things go well'.",
        "weekly_note": " Per week, the zone is a bit wider than reality.",
        "approve_kicker": "To approve · what should I do?",
        "approve_l1": "{n} actions to approve,",
        "approve_1": "1 action to approve,",
        "at_stake": "{amount} at stake",
        "approve_l2": "nothing is sent without your consent",
        "none_left": "No action to approve right now",
        "none_left_l2": "everything has been handled",
        "approve_caption": "The most urgent come first. Read the message, then approve or decline.",
        "see_message": "See the message",
        "approve": "Approve", "reject": "Decline",
        "approved": "Approved", "rejected": "Declined",
        "toast_approved": "Approved: {action}. Nothing is sent (demo).",
        "toast_rejected": "Declined: {action}.",
        "agents_kicker": "How it works · agents at work",
        "agents_l1": "{mistral} delegates to 6 specialists,",
        "agents_l2": "a critic checks before anything is drafted",
        "agents_pill": "you decide",
        "agents_caption": "Each specialist runs SQL on ClickHouse, then forecasts with Timestral.",
        "pipeline": ["Orchestrator", "6 specialists", "critic", "drafter", "you"],
        "run_now": "Run the agents now",
        "run_local_only": "Live runs need Timestral, installed on the team's PC only. The latest run stored "
                          "in ClickHouse is shown below.",
        "run_date": "Analysis date", "run_question": "Question to the orchestrator",
        "run_question_default": "Full health check: cash, rejections, fraud, VAT, margin, deposits",
        "run_button": "Run the agents",
        "latest_run": "Latest real run",
        "critic_title": "Critic (Mistral Small): verdict before drafting",
        "guardrail": "Guardrail",
        "guardrail_txt": "If the critic rejects the analysis twice, the run stops with "
                         "<b>needs_human_review</b>: no action is drafted.",
        "handoff": "Handoff",
        "handoff_txt": "The drafter writes the actions; they wait for <b>your approval</b> on the To approve screen.",
        "how_made": "How a forecast is made",
        "sql_title": "SQL run by the agent on ClickHouse",
        "timestral_title": "Timestral call on that history",
        "scores_title": "Evaluation scores of the run (sent to Langfuse)",
        "sample": "sample values",
        "cost": "Cost", "per_run": "per full run", "duration": "Duration", "llm_calls": "{n} LLM calls",
        "open_langfuse": "Open the latest real run in Langfuse",
        "acc_kicker": "How it works · accuracy test",
        "acc_l1": "{model} beats the simple method",
        "acc_l2": "on {wins} of {n} tests",
        "acc_caption": "We stand in the past, forecast {h} days without seeing what follows, then compare with "
                       "what really happened. {n_cut} dates × {n_var} series = {n} tests, {days} days checked "
                       "in total. Error (WAPE) = average forecast error, lower is better.",
        "acc_source_real": "Real results read from ClickHouse (table backtests).",
        "acc_source_demo": "ClickHouse unreachable: demo values.",
        "acc_tile": "error {ts} vs {naive} for the simple method · wins {w}/{k} · "
                    "{cov} of reality inside the range (target 80%)",
        "acc_chart": "Error on each test: {model} (blue) vs the simple method (orange). Shorter is better.",
        "naive_explained": "Simple method: each day is forecast as identical to the same weekday of the week "
                           "before (next Monday = last Monday). It is what you would do without any tool: "
                           "the model has to do better.",
        "naive": "Simple method",
        "honest": "What works less well",
        "honest_worse": "{what}: average error {ts} vs {naive} for the simple method, the model does not do better here.",
        "honest_cov": "{what}: the range contains reality {cov} of the time, for an 80% target.",
        "honest_none": "Nothing to report: the model wins everywhere and the range meets its target.",
        "see_data": "See the data",
    },
}

# The agents' demo findings and actions, rewritten in plain words (display only, keyed by id).
# {amount} is filled from the data, so no amount is typed here.
ACTIONS = {
    "fr": {
        "act-01": ("Relancer le client C014", "Le plus gros retard de paiement : le récupérer réduit le risque du scénario difficile.",
                   "Bonjour, la facture F-2026-0912 ({amount}) était à régler le 30 septembre. "
                   "Pouvez-vous nous confirmer la date de paiement ?"),
        "act-02": ("Relancer le client C201", "Deuxième plus gros retard : avec C014, il comble le manque du scénario difficile.",
                   "Bonjour, la facture F-2026-0934 ({amount}) a maintenant 12 jours de retard. Merci pour votre règlement."),
        "act-03": ("Bloquer le paiement au fournisseur S22",
                   "Le fournisseur a changé de coordonnées bancaires le 9 octobre et le montant est inhabituel.",
                   "Paiement de la facture S22-4471 mis en attente. Rappeler S22 au numéro habituel pour "
                   "confirmer ses nouvelles coordonnées bancaires."),
        "act-04": ("Corriger et renvoyer 3 factures refusées",
                   "3 factures refusées : le numéro SIRET du client n'est plus valide. L'argent est bloqué tant qu'elles ne sont pas renvoyées.",
                   "Mettre à jour le SIRET du client, puis renvoyer les factures F-2026-0951, 0957 et 0960."),
        "act-05": ("Émettre 3 factures d'acompte",
                   "3 acomptes reçus n'ont pas de facture : chaque encaissement avec TVA doit être justifié.",
                   "Préparer les factures d'acompte des clients C033, C087 et C112, TVA 20 %."),
    },
    "en": {
        "act-01": ("Remind customer C014", "The largest late payment: collecting it reduces the risk in the difficult scenario.",
                   "Hello, invoice F-2026-0912 ({amount}) was due on 30 September. Could you confirm the payment date?"),
        "act-02": ("Remind customer C201", "Second largest late payment: with C014 it closes the gap of the difficult scenario.",
                   "Hello, invoice F-2026-0934 ({amount}) is now 12 days overdue. Thank you for your payment."),
        "act-03": ("Block the payment to supplier S22",
                   "The supplier changed its bank details on 9 October and the amount is unusual.",
                   "Payment of invoice S22-4471 put on hold. Call S22 back on the usual number to confirm its new bank details."),
        "act-04": ("Fix and resend 3 rejected invoices",
                   "3 invoices rejected: the customer's SIRET number is no longer valid. The money is blocked until they are resent.",
                   "Update the customer's SIRET, then resend invoices F-2026-0951, 0957 and 0960."),
        "act-05": ("Issue 3 deposit invoices",
                   "3 deposits received have no invoice: every receipt including VAT must be justified.",
                   "Prepare the deposit invoices for customers C033, C087 and C112, VAT 20%."),
    },
}

ALERTS = {  # one plain line per specialist finding (same facts as data.use_cases)
    "fr": {"UC1": "Votre solde peut passer sous le seuil de sécurité si les clients paient en retard.",
           "UC2": "Une plateforme refuse plus de factures que d'habitude (9,1 % contre 3,2 %).",
           "UC3": "Le fournisseur S22 a changé de coordonnées bancaires : une facture de 6 200 € à bloquer.",
           "UC4": "TVA à payer le 12 novembre : entre 8 100 € et 11 200 €.",
           "UC5": "Marge à 31 %, au-dessus du seuil d'alerte de 28 %.",
           "UC6": "3 acomptes reçus sans facture : 3 factures d'acompte à émettre."},
    "en": {"UC1": "Your balance could fall below the safety line if customers pay late.",
           "UC2": "One platform rejects more invoices than usual (9.1% vs 3.2%).",
           "UC3": "Supplier S22 changed its bank details: a €6,200 invoice to block.",
           "UC4": "VAT to pay on 12 November: between €8,100 and €11,200.",
           "UC5": "Margin at 31%, above the 28% alert level.",
           "UC6": "3 deposits received without an invoice: 3 deposit invoices to issue."},
}

MONTHS = {"fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
                 "octobre", "novembre", "décembre"],
          "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September",
                 "October", "November", "December"]}


def lang() -> str:
    """Current language, chosen in the sidebar (French by default)."""
    return st.session_state.get("lang") or DEFAULT_LANG


def t(key: str, **values):
    """Text in the current language, {placeholders} filled from values (lists returned as they are)."""
    text = TEXT[lang()][key]
    return text.format(**values) if isinstance(text, str) else text


def money(value: float) -> str:
    """Amount in euros, written the way the reader expects: 20 000 € in French, €20,000 in English."""
    sign = "-" if value < 0 else ""
    if lang() == "fr":
        return f"{sign}{abs(value):,.0f}".replace(",", " ") + " €"
    return f"{sign}€{abs(value):,.0f}"


def day(d, year: bool = False) -> str:
    """Date in words: 31 octobre / 31 October (with the year when asked)."""
    text = f"{d.day} {MONTHS[lang()][d.month - 1]}"
    return f"{text} {d.year}" if year else text


def pct(x: float) -> str:
    """Percentage: 79 % in French (space before %), 79% in English."""
    return f"{x:.0%}".replace("%", " %") if lang() == "fr" else f"{x:.0%}"


def num(x: float) -> str:
    """Decimal number with 2 digits: 0,40 in French, 0.40 in English."""
    return f"{x:.2f}".replace(".", ",") if lang() == "fr" else f"{x:.2f}"


def action_text(action_id: str, amount: float) -> tuple[str, str, str]:
    """(title, why, message) of an action in plain words, amount taken from the data."""
    title, why, message = ACTIONS[lang()][action_id]
    return title, why, message.format(amount=money(amount))


def alert(uc: str) -> str:
    """One plain line for a specialist's finding."""
    return ALERTS[lang()][uc]
