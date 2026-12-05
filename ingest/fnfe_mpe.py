"""FNFE-MPE / Factur-X : échantillons officiels de factures XML françaises et CDAR.

Le dépôt GitHub FNFE-MPE publie des exemples Factur-X (CII) et des fichiers de
cycle de vie CDAR. On les utilise pour :
1. valider que notre schéma `factur.invoices` couvre les champs réels du flux,
2. extraire les taux de rejet observés -> priors du générateur synthétique.
"""

from __future__ import annotations

import json
import os
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter

REPO = "https://github.com/FNFE-MPE/factur-x.git"
CLONE_DIR = "data/fnfe-mpe-factur-x"

CII_NS = {"ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"}


def clone_samples() -> str:
    if not os.path.exists(CLONE_DIR):
        subprocess.run(["git", "clone", "--depth", "1", REPO, CLONE_DIR], check=True)
    return CLONE_DIR


def parse_invoice(xml_path: str) -> dict:
    root = ET.parse(xml_path).getroot()

    def txt(path: str) -> str | None:
        node = root.find(path, CII_NS)
        return node.text.strip() if node is not None and node.text else None

    return {
        "number": txt(".//ram:InvoiceNumber"),
        "type_code": txt(".//ram:TypeCode"),
        "issue_date": txt(".//ram:IssueDateTime//ram:DateTimeString"),
        "due_date": txt(".//ram:SpecifiedTradePaymentTerms//ram:DueDateDateTime//ram:DateTimeString"),
        "amount_ttc": txt(".//ram:GrandTotalAmount"),
        "amount_ht": txt(".//ram:TaxBasisTotalAmount"),
        "vat_amount": txt(".//ram:TaxTotalAmount"),
        "currency": txt(".//ram:InvoiceCurrencyCode"),
    }


def validate_schema(fields: dict) -> list[str]:
    """Champs du flux réel absents de notre schéma -> à ajouter avant la démo."""
    covered = {"number", "type_code", "issue_date", "due_date", "amount_ttc", "amount_ht"}
    return sorted(k for k in fields if k not in covered and fields[k])


def rejection_prior(root_dir: str) -> dict:
    """Compte les statuts CDAR observés -> taux de rejet réel du flux."""
    counts: Counter = Counter()
    for dp, _, files in os.walk(root_dir):
        for name in files:
            if name.lower().endswith((".xml", ".json")):
                text = open(os.path.join(dp, name), encoding="utf-8", errors="ignore").read().lower()
                for status in ("deposee", "rejetee", "refusee", "acceptee", "encaissee"):
                    if status in text:
                        counts[status] += 1
    total = sum(counts.values()) or 1
    return {k: round(v / total, 4) for k, v in counts.items()}


def run() -> dict:
    root = clone_samples()
    xmls = [os.path.join(dp, f) for dp, _, fs in os.walk(root)
            for f in fs if f.lower().endswith(".xml")]
    parsed = [parse_invoice(x) for x in xmls[:50]]
    report = {
        "n_sample_invoices": len(parsed),
        "missing_schema_fields": validate_schema(parsed[0]) if parsed else [],
        "rejection_prior": rejection_prior(root),
    }
    os.makedirs("data", exist_ok=True)
    json.dump(report, open("data/fnfe_report.json", "w"), indent=1, ensure_ascii=False)
    print(json.dumps(report, indent=1, ensure_ascii=False))
    return report


if __name__ == "__main__":
    run()
