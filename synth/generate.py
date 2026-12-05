"""Générateur de flux d'e-factures synthétiques pour une PME française.

Produit deux ans de facturation : clients, factures (380), acomptes (386),
avoirs (503), cycle de vie complet (déposée, rejetée, refusée, encaissée, litige)
et retards de paiement hétérogènes par client. Écrit dans ClickHouse si
CLICKHOUSE_HOST est défini, sinon en Parquet sous data/.
"""

from __future__ import annotations

import os
import uuid
from datetime import date, timedelta

import numpy as np
import pandas as pd

RNG = np.random.default_rng(42)

SECTORS = ["services", "industrie", "commerce", "BTP", "conseil"]
VAT_RATE = 0.20

PLATFORMS = ["PA-ChorusPro", "PA-PDP-A", "PA-PDP-B", "PA-PDP-C"]
PLATFORM_WEIGHTS = [0.40, 0.30, 0.20, 0.10]
PA_FAILURE_RATE = {"PA-ChorusPro": 0.02, "PA-PDP-A": 0.05, "PA-PDP-B": 0.09, "PA-PDP-C": 0.14}
REJECTION_REASONS = ["SIRET clos", "mention manquante", "format invalide", "doublon", "SIRET inconnu"]

STATUS_IDS = {"deposee": 1, "rejetee": 2, "refusee": 3, "approuvee": 4, "litige": 5, "encaissee": 6}


def _suppliers(days: pd.DatetimeIndex, end: date, n: int = 8) -> tuple[pd.DataFrame, pd.DataFrame]:
    suppliers = pd.DataFrame({
        "supplier_id": [f"S{i:03d}" for i in range(n)],
        "name": [f"Fournisseur {i:02d}" for i in range(n)],
        "iban": [f"FR76{RNG.integers(10**11, 10**12)}" for i in range(n)],
    })
    rows: list[dict] = []
    for day, rate in zip(days, _daily_rate(days)):
        for _ in range(max(RNG.poisson(1.2), 0)):
            sid = suppliers.supplier_id[RNG.integers(n)]
            amount_ht = float(RNG.lognormal(np.log(6000), 0.7))
            outlier = RNG.random() < 0.01
            if outlier:
                amount_ht *= RNG.uniform(6, 14)
            invoice_id = f"SUP-{uuid.uuid4().hex[:10].upper()}"
            rows.append(dict(
                invoice_id=invoice_id, supplier_id=sid,
                amount_ht=round(amount_ht, 2), vat_amount=round(amount_ht * VAT_RATE, 2),
                amount_ttc=round(amount_ht * (1 + VAT_RATE), 2),
                iban=suppliers.set_index("supplier_id").iban[sid],
                received_date=day.date(), due_date=day.date() + timedelta(days=30),
                is_duplicate=0))
            if RNG.random() < 0.015:  # doublon soumis deux fois
                rows.append({**rows[-1],
                             "invoice_id": f"SUP-{uuid.uuid4().hex[:10].upper()}",
                             "is_duplicate": 1})
            if outlier:  # changement d'IBAN suspect sur la facture atypique
                rows[-1]["iban"] = f"FR76{RNG.integers(10**11, 10**12)}"
    return suppliers, pd.DataFrame(rows)


def _clients(n: int = 40) -> pd.DataFrame:
    delays = RNG.gamma(4.0, 4.0, n) + 5  # délai de paiement moyen : ~20-40 j
    return pd.DataFrame(
        {
            "client_id": [f"C{i:03d}" for i in range(n)],
            "name": [f"Client {i:02d}" for i in range(n)],
            "sector": RNG.choice(SECTORS, n),
            "avg_payment_delay_days": delays.round(1),
            "risk_score": np.clip(RNG.normal(0.3, 0.15, n), 0.05, 0.9).round(2),
        }
    )


def _daily_rate(days: pd.DatetimeIndex) -> np.ndarray:
    seasonal = 1 + 0.25 * np.sin(2 * np.pi * days.dayofyear / 365.0 - 1.2)
    weekly = np.where(days.dayofweek >= 5, 0.15, 1.0)
    trend = np.linspace(0.8, 1.15, len(days))
    return np.maximum(RNG.poisson(5.5 * seasonal * weekly * trend), 0)


def generate(end: date | None = None, n_days: int = 730) -> dict[str, pd.DataFrame]:
    end = end or date.today()
    start = end - timedelta(days=n_days - 1)
    days = pd.date_range(start, end, freq="D")

    clients = _clients()
    delay_by_client = dict(zip(clients.client_id, clients.avg_payment_delay_days))

    invoices: list[dict] = []
    events: list[dict] = []

    for day, rate in zip(days, _daily_rate(days)):
        for _ in range(rate):
            cid = clients.client_id[RNG.integers(len(clients))]
            amount_ht = float(RNG.lognormal(np.log(2800), 0.55))
            doc_type = "acompte" if RNG.random() < 0.08 else "invoice"
            if doc_type == "acompte":
                amount_ht *= 0.4
            invoice_id = f"INV-{uuid.uuid4().hex[:10].upper()}"
            issued = day.date()
            due = issued + timedelta(days=30)
            platform = PLATFORMS[RNG.choice(len(PLATFORMS), p=PLATFORM_WEIGHTS)]
            invoices.append(
                dict(invoice_id=invoice_id, client_id=cid, doc_type=doc_type,
                     amount_ht=round(amount_ht, 2), vat_rate=VAT_RATE,
                     amount_ttc=round(amount_ht * (1 + VAT_RATE), 2),
                     issued_date=issued, due_date=due, corrected_by="",
                     platform=platform, rejection_reason="")
            )
            events.append(dict(event_time=pd.Timestamp(issued) + pd.Timedelta(hours=9),
                               invoice_id=invoice_id, status="deposee"))

            # rejet / refus plateforme, puis redépôt
            roll = RNG.random()
            if roll < PA_FAILURE_RATE[platform]:
                reason = REJECTION_REASONS[RNG.integers(len(REJECTION_REASONS))]
                for inv in invoices:
                    if inv["invoice_id"] == invoice_id:
                        inv["rejection_reason"] = reason
                events.append(dict(event_time=pd.Timestamp(issued) + pd.Timedelta(hours=14),
                                   invoice_id=invoice_id, status="rejetee"))
                events.append(dict(event_time=pd.Timestamp(issued) + pd.Timedelta(days=2, hours=9),
                                   invoice_id=invoice_id, status="deposee"))
            elif roll < 0.07:
                events.append(dict(event_time=pd.Timestamp(issued) + pd.Timedelta(days=1, hours=10),
                                   invoice_id=invoice_id, status="refusee"))
                continue  # jamais encaissée, en litige

            # paiement : échue + délai client
            pay = pd.Timestamp(due) + pd.Timedelta(days=float(RNG.normal(delay_by_client[cid] - 30, 7)))
            if RNG.random() < 0.02:  # impayé -> litige
                events.append(dict(event_time=pay, invoice_id=invoice_id, status="litige"))
                continue
            events.append(dict(event_time=pay, invoice_id=invoice_id, status="encaissee"))

            # avoir (503) corrigeant un acompte non versé
            if doc_type == "acompte" and RNG.random() < 0.15:
                credit_id = f"AVR-{uuid.uuid4().hex[:10].upper()}"
                invoices.append(dict(invoice_id=credit_id, client_id=cid, doc_type="avoir",
                                     amount_ht=-amount_ht, vat_rate=VAT_RATE,
                                     amount_ttc=-round(amount_ht * (1 + VAT_RATE), 2),
                                     issued_date=due, due_date=due,
                                     corrected_by=invoice_id))
                events.append(dict(event_time=pay, invoice_id=credit_id, status="deposee"))

    invoices_df = pd.DataFrame(invoices)
    events_df = pd.DataFrame(events)

    opening = 250_000.0
    balance = pd.DataFrame({"day": [end], "opening_balance": [opening]})

    suppliers, supplier_invoices = _suppliers(days, end)
    return {"clients": clients, "invoices": invoices_df,
            "invoice_events": events_df, "cash_balance": balance,
            "suppliers": suppliers, "supplier_invoices": supplier_invoices}


def write_clickhouse(frames: dict[str, pd.DataFrame]) -> None:
    import clickhouse_connect

    client = clickhouse_connect.get_client()
    for sql_file in ("sql/001_schema.sql", "sql/002_views.sql", "sql/003_use_cases.sql",
                     "sql/004_eval.sql"):
        for stmt in open(sql_file).read().split(";"):
            if stmt.strip():
                client.command(stmt)

    client.insert_df("factur.clients", frames["clients"])
    client.insert_df("factur.invoices", frames["invoices"])
    events = frames["invoice_events"].copy()
    events["status"] = events["status"].map(STATUS_IDS)
    client.insert_df("factur.invoice_events", events)
    client.insert_df("factur.cash_balance", frames["cash_balance"])
    client.insert_df("factur.suppliers", frames["suppliers"])
    client.insert_df("factur.supplier_invoices", frames["supplier_invoices"])
    print("ClickHouse factur.* rempli.")


if __name__ == "__main__":
    frames = generate()
    for name, df in frames.items():
        print(f"{name}: {len(df)} lignes")
    os.makedirs("data", exist_ok=True)
    for name, df in frames.items():
        df.to_parquet(f"data/{name}.parquet")
    if os.getenv("CLICKHOUSE_HOST"):
        write_clickhouse(frames)
    else:
        print("CLICKHOUSE_HOST non défini : données écrites en Parquet sous data/.")
