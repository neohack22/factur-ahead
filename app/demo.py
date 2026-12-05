"""Point d'entrée démo : du plan de l'orchestrateur à la prescription validée.

    python -m app.demo "Faut-il s'inquiéter pour la trésorerie des 4 prochaines semaines ?"
"""

from __future__ import annotations

import sys
from datetime import timedelta

from dotenv import load_dotenv

load_dotenv()


def main() -> None:
    question = " ".join(sys.argv[1:]) or "Faut-il s'inquiéter pour la trésorerie des 4 prochaines semaines ?"

    from agents.orchestrator import Orchestrator

    result = Orchestrator().run(question)

    print("\n=== 1. Question ===")
    print(question)

    print("\n=== 2. Plan de l'orchestrateur ===")
    for i, step in enumerate(result["plan"], 1):
        print(f"  {i}. {step}")

    print("\n=== 3. Données (SQL ClickHouse) ===")
    for fact in result["data"]["facts"]:
        print(f"  - {fact}")

    fc = result["forecast"]
    print(f"\n=== 4. Prévision Timestral-{fc['model_size']} à {fc['horizon']} j (encaissements) ===")
    for i, r in enumerate(fc["stored"][fc["stored"].series_name == "cash_in"].itertuples()):
        print(f"  J+{i + 1:>2}: q10 {r.q10:>9,.0f} | q50 {r.q50:>9,.0f} | q90 {r.q90:>9,.0f}")

    risk = fc["risk"]
    badge = {1: "🟢 vert", 2: "🟡 jaune", 3: "🟠 orange", 4: "🔴 rouge"}[risk["level"]]
    print(f"\n    Risque trésorerie : {badge}")
    if risk["breach_day"]:
        breach_date = result["data"]["series"].day.max() + timedelta(days=risk["breach_day"])
        print(f"    Seuil franchi vers J+{risk['breach_day']} ({breach_date.date()}), "
              f"solde minimal projeté {risk['min_balance']:,.0f} €")

    if result.get("blocked"):
        print(f"\n⛔ Critic a bloqué : {result['blocked']}")
        return

    p = result["prescription"]
    print("\n=== 5. Prescription (Mistral Large 4) ===")
    print(f"  Action    : {p['action']}")
    print(f"  Impact    : {p['impact_eur']:,.0f} €")
    print(f"  Raisoning : {p['reasoning']}")
    print(f"\n  Brouillon prêt à envoyer :\n  ---\n{p['draft']}\n  ---")

    answer = input("\nApprouver l'envoi (DAF) ? [o/N] ").strip().lower()
    if answer == "o":
        print(f"✅ Approuvé (run {result['run_id']}, traçé dans Langfuse).")
    else:
        print(f"Service : rien n'a été envoyé (run {result['run_id']} conservé dans factur.prescriptions).")


if __name__ == "__main__":
    main()
