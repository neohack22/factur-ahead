"""Generate the DUMMY test dataset (test_data/*.parquet) matching DATA_CONTRACT.md, for testing/demos only.
The data team can replace these files with real extracts; the agents never read this script.
    python make_test_data.py          # writes the 3 parquet files, prints the suggested as_of
    python load_test_data.py          # then loads them into ClickHouse (replaces the tables!)
"""
import numpy as np
import pandas as pd

rng = np.random.default_rng(42)
START, END = pd.Timestamp("2026-01-01"), pd.Timestamp("2026-11-15")
DAYS = pd.date_range(START, END, freq="D")
SUGGESTED_AS_OF = pd.Timestamp("2026-10-01")   # 45 days of visible future + injections inside the 60d windows

PLATFORMS = {"PA-Chorus Pro": 0.02, "PA-Business@Work": 0.03, "PA-Pennylane": 0.04, "PA-Qonto Flow": 0.03}
DEGRADING_PA, DEGRADING_TARGET = "PA-Qonto Flow", 0.18
REASONS = ["SIREN destinataire invalide", "Montant TTC incoherent", "Format XML non conforme",
           "Mention obligatoire manquante", "Reference de commande absente", "SIREN facture deja present"]
CUSTOMERS = [f"CUS-{i:03d}" for i in range(1, 31)]
SIREN_CUS = {c: f"{rng.integers(100000000, 999999999)}" for c in CUSTOMERS}
GOODS_SUPPLIERS = [f"SUP-{i:03d}" for i in range(1, 11)]      # category 'marchandises'
SERVICE_SUPPLIERS = [f"SUP-{i:03d}" for i in range(11, 23)]   # external costs
SUPPLIERS = GOODS_SUPPLIERS + SERVICE_SUPPLIERS
SIREN_SUP = {s: f"{rng.integers(100000000, 999999999)}" for s in SUPPLIERS}
IBAN_SUP = {s: f"FR76{rng.integers(10**14, 10**15 - 1)}" for s in SUPPLIERS}
SUP_BASE = {s: float(np.round(rng.uniform(900, 4200), -1)) for s in SUPPLIERS}
SUP_EVERY = {s: int(e) for s, e in zip(SUPPLIERS, rng.choice([7, 10, 14], len(SUPPLIERS)))}

invoices, movements, injected = [], [], []


def _add_inv(**kw):
    r = {"prepaid_amount": 0.0, "amount_due": 0.0, "is_rejected": False, "reject_reason": "",
         "related_invoice_id": "", "iban": "", "paid_date": None, "status": "Deposee", **kw}
    r["amount_due"] = round(r["amount_ttc"] - r["prepaid_amount"], 2)
    invoices.append(r)
    return r


def _pay(inv, day, label="facture"):
    movements.append({"movement_id": f"MOV-{len(movements) + 1:06d}", "date": day,
                      "flow": "in" if inv["direction"] == "sale" else "out",
                      "counterparty_id": inv["counterparty_id"], "amount": round(inv["amount_due"], 2),
                      "invoice_id": inv["invoice_id"], "label": label})


def _finalize(inv, rejected=None):
    if rejected:
        inv["is_rejected"], inv["reject_reason"], inv["status"] = True, rejected, "Rejetee"
        return
    if inv["paid_date"] is not None:
        inv["status"] = "Encaissee"
    elif rng.random() < 0.5:
        inv["status"] = "Approuvee"


# ------------------------------------------------------------------ purchases (suppliers), weekly cadence
for s in SUPPLIERS:
    cat = "marchandises" if s in GOODS_SUPPLIERS else rng.choice(["services", "marketing", "assurance"])
    day = START + pd.Timedelta(days=int(rng.integers(0, SUP_EVERY[s])))
    while day <= END:
        if rng.random() < 0.93:
            base = SUP_BASE[s] * float(rng.uniform(0.85, 1.15))
            vat_rate = 0.2 if cat == "marchandises" else float(rng.choice([0.2, 0.1]))
            ht = round(base / (1 + vat_rate), 2)
            inv = _add_inv(invoice_id=f"INV-P-{len(invoices) + 1:06d}", direction="purchase", doc_type=380,
                           counterparty_id=s, counterparty_siren=SIREN_SUP[s], platform="PA-Chorus Pro",
                           category=cat, issue_date=day, due_date=day + pd.Timedelta(days=30),
                           amount_ht=ht, vat_rate=vat_rate, amount_tva=round(ht * vat_rate, 2),
                           amount_ttc=round(base, 2), iban=IBAN_SUP[s])
            due = inv["due_date"]
            if due + pd.Timedelta(days=4) <= END and rng.random() < 0.94:
                inv["paid_date"] = due + pd.Timedelta(days=int(rng.integers(0, 4)))
                _pay(inv, inv["paid_date"])
            _finalize(inv)
        day += pd.Timedelta(days=SUP_EVERY[s])

# rent (external cost, monthly, always paid)
for d in pd.date_range(START + pd.offsets.MonthBegin(0), END, freq="MS"):
    day = d + pd.Timedelta(days=1)
    inv = _add_inv(invoice_id=f"INV-P-{len(invoices) + 1:06d}", direction="purchase", doc_type=380,
                   counterparty_id="SUP-IMMO", counterparty_siren="404833048", platform="PA-Chorus Pro",
                   category="loyer", issue_date=day, due_date=day, amount_ht=4000.0, vat_rate=0.2,
                   amount_tva=800.0, amount_ttc=4800.0, iban="FR7630006000011234567890189")
    inv["paid_date"] = day + pd.Timedelta(days=2)
    _pay(inv, inv["paid_date"])
    _finalize(inv)

# ------------------------------------------------------------------ fraud injections (ground truth = injected_events)
s_dup = GOODS_SUPPLIERS[0]
for k, dt in enumerate([SUGGESTED_AS_OF - pd.Timedelta(days=18), SUGGESTED_AS_OF - pd.Timedelta(days=12)]):
    amt = round(SUP_BASE[s_dup] * 1.0, 2)
    ht = round(amt / 1.2, 2)
    inv = _add_inv(invoice_id=f"INV-P-DUP{k}", direction="purchase", doc_type=380, counterparty_id=s_dup,
                   counterparty_siren=SIREN_SUP[s_dup], platform="PA-Chorus Pro", category="marchandises",
                   issue_date=dt, due_date=dt + pd.Timedelta(days=30), amount_ht=ht, vat_rate=0.2,
                   amount_tva=round(amt - ht, 2), amount_ttc=amt, iban=IBAN_SUP[s_dup])
    _finalize(inv)
    injected.append({"event_id": f"E-DUP{k}", "type": "fraud_duplicate", "counterparty_id": s_dup,
                     "date": dt, "invoice_id": inv["invoice_id"], "detail": "same amount twice"})

s_iban = GOODS_SUPPLIERS[1]
IBAN_SUP[s_iban] = f"FR76{rng.integers(10**14, 10**15 - 1)}"          # new IBAN from now on
new_iban_day = SUGGESTED_AS_OF - pd.Timedelta(days=20)
for d in pd.date_range(new_iban_day, SUGGESTED_AS_OF, freq="7D"):
    if d > END:
        break
    amt = round(SUP_BASE[s_iban] * float(rng.uniform(0.9, 1.1)), 2)
    inv = _add_inv(invoice_id=f"INV-P-{len(invoices) + 1:06d}", direction="purchase", doc_type=380,
                   counterparty_id=s_iban, counterparty_siren=SIREN_SUP[s_iban], platform="PA-Chorus Pro",
                   category="marchandises", issue_date=d, due_date=d + pd.Timedelta(days=30),
                   amount_ht=round(amt / 1.2, 2), vat_rate=0.2, amount_tva=round(amt - round(amt / 1.2, 2), 2),
                   amount_ttc=amt, iban=IBAN_SUP[s_iban])
    _finalize(inv)
injected.append({"event_id": "E-IBAN", "type": "fraud_iban_change", "counterparty_id": s_iban,
                 "date": new_iban_day, "invoice_id": "", "detail": "new IBAN, no written confirmation"})

s_spike = SERVICE_SUPPLIERS[0]
spike_day = SUGGESTED_AS_OF - pd.Timedelta(days=15)
amt = round(SUP_BASE[s_spike] * 10, 2)
inv = _add_inv(invoice_id="INV-P-SPIKE", direction="purchase", doc_type=380, counterparty_id=s_spike,
               counterparty_siren=SIREN_SUP[s_spike], platform="PA-Chorus Pro", category="services",
               issue_date=spike_day, due_date=spike_day + pd.Timedelta(days=30), amount_ht=round(amt / 1.2, 2),
               vat_rate=0.2, amount_tva=round(amt - round(amt / 1.2, 2), 2), amount_ttc=amt, iban=IBAN_SUP[s_spike])
_finalize(inv)
injected.append({"event_id": "E-SPIKE", "type": "fraud_amount_spike", "counterparty_id": s_spike,
                 "date": spike_day, "invoice_id": "INV-P-SPIKE", "detail": "10x the usual amount"})

# ------------------------------------------------------------------ sales (customers), with rejections & re-issues
n = 0
for d in DAYS:
    n_today = int(rng.integers(2, 8)) if d.day_of_week < 5 else int(rng.integers(0, 3))
    for _ in range(n_today):
        n += 1
        cus = CUSTOMERS[int(rng.integers(0, len(CUSTOMERS)))]
        pa = list(PLATFORMS)[int(rng.integers(0, len(PLATFORMS)))]
        rate = PLATFORMS[pa]
        if pa == DEGRADING_PA:
            ramp = min(max((d - (SUGGESTED_AS_OF - pd.Timedelta(days=60))).days / 60, 0), 1)
            rate = PLATFORMS[pa] + ramp * (DEGRADING_TARGET - PLATFORMS[pa])
        big = rng.random() < 0.06
        ttc = float(np.round(rng.lognormal(np.log(8000 if big else 2100), 0.55), 2))
        ht, tva = round(ttc / 1.2, 2), round(ttc - ttc / 1.2, 2)
        inv = _add_inv(invoice_id=f"INV-S-{n:06d}", direction="sale", doc_type=380, counterparty_id=cus,
                       counterparty_siren=SIREN_CUS[cus], platform=pa, category="ventes", issue_date=d,
                       due_date=d + pd.Timedelta(days=30), amount_ht=ht, vat_rate=0.2, amount_tva=tva,
                       amount_ttc=ttc)
        if rng.random() < rate:
            reason = REASONS[int(rng.integers(0, len(REASONS)))]
            _finalize(inv, rejected=reason)
            if rng.random() < 0.4:                      # never re-issued -> blocked cash (UC2)
                continue
            n += 1
            red = _add_inv(invoice_id=f"INV-S-{n:06d}", direction="sale", doc_type=380, counterparty_id=cus,
                           counterparty_siren=SIREN_CUS[cus], platform=pa, category="ventes",
                           issue_date=d + pd.Timedelta(days=int(rng.integers(3, 9))),
                           due_date=d + pd.Timedelta(days=37), amount_ht=ht, vat_rate=0.2, amount_tva=tva,
                           amount_ttc=ttc, related_invoice_id=inv["invoice_id"])
            if red["issue_date"] <= SUGGESTED_AS_OF - pd.Timedelta(days=25) and rng.random() < 0.85:
                red["paid_date"] = red["due_date"] + pd.Timedelta(days=int(max(rng.normal(6, 9), 0)))
                if red["paid_date"] <= END:
                    _pay(red, red["paid_date"])
                else:
                    red["paid_date"] = None
            _finalize(red)
            continue
        if big and d < SUGGESTED_AS_OF - pd.Timedelta(days=40) and rng.random() < 0.6:
            dep_ttc = round(ttc * 0.3, 2)
            dep = _add_inv(invoice_id=f"INV-S-{n:06d}", direction="sale", doc_type=386, counterparty_id=cus,
                           counterparty_siren=SIREN_CUS[cus], platform=pa, category="ventes",
                           issue_date=d - pd.Timedelta(days=21), due_date=d - pd.Timedelta(days=21),
                           amount_ht=round(dep_ttc / 1.2, 2), vat_rate=0.2,
                           amount_tva=round(dep_ttc - dep_ttc / 1.2, 2), amount_ttc=dep_ttc)
            dep["paid_date"] = dep["issue_date"] + pd.Timedelta(days=3)
            _pay(dep, dep["paid_date"], label="acompte")
            _finalize(dep)
            inv["related_invoice_id"] = dep["invoice_id"]
            inv["prepaid_amount"] = 0.0 if rng.random() < 0.25 else dep_ttc   # 25% forget BT-113 (UC6)
        if d < SUGGESTED_AS_OF - pd.Timedelta(days=20) and rng.random() < 0.8:
            inv["paid_date"] = inv["due_date"] + pd.Timedelta(days=int(max(rng.normal(8, 12), 0)))
            if inv["paid_date"] <= END:
                _pay(inv, inv["paid_date"])
            else:
                inv["paid_date"] = None
        _finalize(inv)
        if rng.random() < 0.02:                          # credit note 381 (negative amounts)
            n += 1
            _add_inv(invoice_id=f"INV-S-{n:06d}", direction="sale", doc_type=381, counterparty_id=cus,
                     counterparty_siren=SIREN_CUS[cus], platform=pa, category="ventes",
                     issue_date=d + pd.Timedelta(days=int(rng.integers(2, 15))),
                     due_date=d + pd.Timedelta(days=30), amount_ht=-ht, vat_rate=0.2, amount_tva=-tva,
                     amount_ttc=-ttc, related_invoice_id=inv["invoice_id"], status="Approuvee")

# one deposit credit note 503
inv503 = _add_inv(invoice_id="INV-S-503", direction="sale", doc_type=503, counterparty_id=CUSTOMERS[3],
                  counterparty_siren=SIREN_CUS[CUSTOMERS[3]], platform="PA-Chorus Pro", category="ventes",
                  issue_date=SUGGESTED_AS_OF - pd.Timedelta(days=10), due_date=SUGGESTED_AS_OF - pd.Timedelta(days=10),
                  amount_ht=-1500.0, vat_rate=0.2, amount_tva=-300.0, amount_ttc=-1800.0,
                  related_invoice_id="", status="Approuvee")

# cash received WITHOUT invoice (UC6): acomptes that need a 386
for k in range(22):
    day = SUGGESTED_AS_OF - pd.Timedelta(days=int(rng.integers(5, 100)))
    movements.append({"movement_id": f"MOV-{len(movements) + 1:06d}", "date": day, "flow": "in",
                      "counterparty_id": CUSTOMERS[int(rng.integers(0, 12))],
                      "amount": float(np.round(rng.uniform(1500, 9000), 2)), "invoice_id": "", "label": "acompte"})

# ------------------------------------------------------------------ payroll + VAT (bank only, not invoiced)
for m in pd.period_range(START, END, freq="M"):
    d = m.to_timestamp("M")
    if d < START + pd.Timedelta(days=26):
        continue
    movements.append({"movement_id": f"MOV-{len(movements) + 1:06d}", "date": d, "flow": "out",
                      "counterparty_id": "PAYROLL", "amount": 65000.0, "invoice_id": "", "label": "salaires"})
einv = pd.DataFrame(invoices)
sales = einv[(einv.direction == "sale") & (einv.doc_type.isin([380, 381]))]
purch = einv[einv.direction == "purchase"]
vat_by_month = {}
for m in pd.period_range(START, END, freq="M"):
    vc = sales[(sales.issue_date.dt.to_period("M") == m) & (~sales.is_rejected)].amount_tva.sum()
    vd = purch[(purch.issue_date.dt.to_period("M") == m)].amount_tva.sum()
    vat_by_month[m] = max(round(vc - vd, 2), 0.0)
for m, net in vat_by_month.items():
    day = (m + 1).to_timestamp("M").replace(day=min(24, (m + 1).days_in_month))
    if day <= END and net > 0:
        movements.append({"movement_id": f"MOV-{len(movements) + 1:06d}", "date": day, "flow": "out",
                          "counterparty_id": "DGFIP", "amount": net, "invoice_id": "", "label": "TVA"})

# ------------------------------------------------------------------ write parquet files
einvoices = pd.DataFrame(invoices)
for c in ["issue_date", "due_date", "paid_date"]:
    einvoices[c] = pd.to_datetime(einvoices[c])
einvoices["doc_type"] = einvoices.doc_type.astype("uint16")
bank = pd.DataFrame(movements)
bank["date"] = pd.to_datetime(bank["date"])
bank["label"] = bank.label.astype(str)
inj = pd.DataFrame(injected)
inj["date"] = pd.to_datetime(inj["date"])
import os
os.makedirs("test_data", exist_ok=True)
einvoices.to_parquet("test_data/einvoices.parquet", index=False)
bank.to_parquet("test_data/bank_movements.parquet", index=False)
inj.to_parquet("test_data/injected_events.parquet", index=False)
print(f"einvoices      {len(einvoices):>7,} rows  ({len(sales):,} sales, {len(purch):,} purchases, "
      f"{int(einvoices.is_rejected.sum()):,} rejected, {int((einv.doc_type == 386).sum())} deposits 386)")
print(f"bank_movements {len(bank):>7,} rows  ({START.date()} -> {END.date()})")
print(f"injected_events {len(inj):>6,} rows  (ground truth for fraud_recall)")
print(f"suggested demo: python -m src.app ask --as-of {SUGGESTED_AS_OF.date()} \"Full health check\"")
print("suggested .env: OPENING_BALANCE_EUR=180000 (so the stress scenario breaches in ~3 weeks)")
