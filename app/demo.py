"""Point d'entrée démo : du plan de l'orchestrateur à la prescription validée.

    python -m app.demo "Faut-il s'inquiéter pour la trésorerie des 4 prochaines semaines ?"
    python -m app.demo --full          # full health check : UC1 à UC5
"""

from __future__ import annotations

import sys
from datetime import timedelta

from dotenv import load_dotenv

load_dotenv()


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--full"]
    full = "--full" in sys.argv
    question = " ".join(args) or "Faut-il s'inquiéter pour la trésorerie des 4 prochaines semaines ?"

    from agents.orchestrator import Orchestrator

    result = Orchestrator().run(question, use_cases=[] if full else None)

    print("\n=== 1. Question ===")
    print(question)

    print("\n=== 2. Plan de l'orchestrateur ===")
    for i, step in enumerate(result["plan"], 1):
        print(f"  {i}. {step}")

    print("\n=== 3. Résumé par cas d'usage ===")
    for uc, summary in result["use_case_summaries"].items():
        print(f"  {uc}: {summary}")

    cash = result["cash"]
    print(f"\n=== 4. Prévision Timestral-{cash['model_size']} à {cash['horizon']} j (encaissements) ===")
    for i, r in enumerate(cash["stored"][cash["stored"].series_name == "cash_in"].itertuples()):
        print(f"  J+{i + 1:>2}: q10 {r.q10:>9,.0f} | q50 {r.q50:>9,.0f} | q90 {r.q90:>9,.0f}")

    risk = cash["risk"]
    badge = {1: "🟢 vert", 2: "🟡 jaune", 3: "🟠 orange", 4: "🔴 rouge"}[risk["level"]]
    print(f"\n    Risque (scénario stress q10) : {badge}")
    if risk["breach_day"]:
        breach_date = result["data"]["series"].day.max() + timedelta(days=risk["breach_day"])
        print(f"    Seuil franchi vers J+{risk['breach_day']} ({breach_date.date()}), "
              f"solde minimal projeté {risk['min_balance']:,.0f} €")

    if result.get("blocked"):
        print(f"\n⛔ Critic a bloqué : {result['blocked']}")
        return

    p = result["prescription"]
    ev = result.get("evaluation", {})
    print("\n=== 5. Prescription (Mistral Large 4) ===")
    print(f"  Action    : {p['action']}")
    print(f"  Impact    : {p['impact_eur']:,.0f} €")
    print(f"  Raisoning : {p['reasoning']}")
    if ev:
        print(f"  Eval      : règles {ev['rule_score']:.0f}/100, "
              f"juge LLM {ev['judge_score']:.1f}/5 — {ev['verdict']}")
    print(f"\n  Brouillon prêt à envoyer :\n  ---\n{p['draft']}\n  ---")

    answer = input("\nApprouver l'envoi (DAF) ? [o/N] ").strip().lower()
    if answer == "o":
        print(f"✅ Approuvé (run {result['run_id']}, traçé dans Langfuse).")
    else:
        print(f"Service : rien n'a été envoyé (run {result['run_id']} conservé dans factur.prescriptions).")


if __name__ == "__main__":
    main()
