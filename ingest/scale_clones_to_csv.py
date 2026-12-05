"""Build CSV files that scale the e-invoicing dataset by cloning it, for a manual load into ClickHouse.

Reads (read-only) the 3 data-contract tables the agents use: einvoices, bank_movements,
injected_events. Writes, for clones k = 1 .. FACTOR - 1, only the NEW rows:
    data/scaled/einvoices_clones_x<F>.csv
    data/scaled/bank_movements_clones_x<F>.csv
    data/scaled/injected_events_clones_x<F>.csv
Appended to the existing tables, they make the dataset FACTOR times bigger.

Design choices:
- Everything is cloned (customers, suppliers, payroll, VAT, frauds), not only customers:
  otherwise cash-in would grow x20 while cash-out stays flat and the cash story breaks.
- Clones must not look like copies, so every id CONTINUES the original numbering:
      customer C0000..C0299  -> clone k: C(n + 300 k)       (up to C5999)
      supplier S000..S059    -> clone k: S(n + 60 k)        (up to S1199)
      invoice  F380-0000001  -> clone k: number + 13,000 k  (originals stop at 12,452)
      movement M0000000      -> clone k: number + 12,000 k  (originals stop at 11,103)
      event    E0000         -> clone k: number + 100 k     (originals stop at 76)
  The offsets are above the original maxima, so a clone never collides with an original,
  and clones can still be removed with one filter (see ROLLBACK below).
- SIREN and IBAN are regenerated per clone: unique, fictitious, but with VALID checksums
  (Luhn for SIREN, mod 97 for IBAN) so they pass a format check. One original IBAN always maps
  to the same new IBAN within a clone, so an injected "IBAN change" fraud stays an IBAN change.
- Counterparties shared by the whole company (PAYROLL, DGFIP) and platform names keep their
  name: the agents find payroll through that exact id.
- Amounts of one (counterparty, clone) pair are multiplied by ONE random factor in
  [0.8, 1.2]: an invoice and its bank payment stay equal, so payment matching still works.
- NULL dates are written as \\N, the NULL marker of ClickHouse CSV formats.

ROLLBACK (removes the clones only):
    DELETE FROM einvoices       WHERE toUInt32(splitByChar('-', invoice_id)[2]) > 12452;
    DELETE FROM bank_movements  WHERE toUInt32(substring(movement_id, 2)) > 11103;
    DELETE FROM injected_events WHERE toUInt32(substring(event_id, 2)) > 76;

Run from the repository root (needs the .env of the agents):
    python -m ingest.scale_clones_to_csv --factor 20
"""

from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path

import numpy as np
import pandas as pd

from src import db

OUT_DIR = Path(__file__).resolve().parents[1] / "data" / "scaled"
AMOUNT_COLS = {
    "einvoices": ["amount_ht", "amount_tva", "amount_ttc", "prepaid_amount", "amount_due"],
    "bank_movements": ["amount"],
}
SEED = 42  # fixed seed: the same files are produced at every run

# Offsets per clone, each above the maximum of the original numbering (checked in ClickHouse)
N_CUSTOMERS, N_SUPPLIERS = 300, 60
INVOICE_STEP, MOVEMENT_STEP, EVENT_STEP = 13_000, 12_000, 100


# ─── Id renumbering ─────────────────────────────────────────────────────────
def party(pid: str, k: int) -> str:
    """Customer / supplier id of clone k; any other id (PAYROLL, DGFIP, platform) is kept."""
    if re.fullmatch(r"C\d{4}", pid):
        return f"C{int(pid[1:]) + N_CUSTOMERS * k:04d}"
    if re.fullmatch(r"S\d{3}", pid):
        return f"S{int(pid[1:]) + N_SUPPLIERS * k:03d}"
    return pid


def invoice(iid: str, k: int) -> str:
    """Invoice id of clone k: same prefix (F380, A380, FA386...), number + INVOICE_STEP * k."""
    if not iid:
        return iid  # empty related_invoice_id / bank invoice_id stays empty
    prefix, number = iid.rsplit("-", 1)
    return f"{prefix}-{int(number) + INVOICE_STEP * k:07d}"


def numbered(mid: str, k: int, step: int, width: int) -> str:
    """Movement (M0000000) or event (E0000) id of clone k: first letter + number + step * k."""
    return f"{mid[0]}{int(mid[1:]) + step * k:0{width}d}"


# ─── Fictitious SIREN / IBAN with valid checksums ───────────────────────────
def _digits(seed: str, n: int) -> str:
    """n reproducible pseudo-random digits derived from a text (same text -> same digits)."""
    h = hashlib.sha256(seed.encode()).hexdigest()
    return "".join(str(int(c, 16) % 10) for c in h)[:n]


def siren(original: str, k: int) -> str:
    """Fictitious 9-digit SIREN with a valid Luhn check digit (the rule real SIRENs follow)."""
    body = _digits(f"siren|{original}|{k}", 8)
    for check in "0123456789":
        s = body + check
        total = sum(int(d) if i % 2 == 0 else sum(divmod(int(d) * 2, 10)) for i, d in enumerate(s))
        if total % 10 == 0:
            return s
    return body + "0"  # unreachable: one check digit always satisfies Luhn


def iban(original: str, k: int) -> str:
    """Fictitious French IBAN (FR + 2 check digits + 23 characters) with valid mod-97 check digits."""
    if not original:
        return original
    bban = _digits(f"iban|{original}|{k}", 23)
    numeric = int(bban + "1527" + "00")  # 'FR' -> F=15, R=27, then '00' placeholder
    return f"FR{98 - numeric % 97:02d}{bban}"


# ─── Cloning ────────────────────────────────────────────────────────────────
def factors(parties: pd.Series, k: int) -> pd.Series:
    """One amount factor per (counterparty, clone), reproducible: same pair -> same factor."""
    uniq = sorted(parties.fillna("").astype(str).unique())
    rng = np.random.default_rng(SEED + k)
    return parties.fillna("").astype(str).map(dict(zip(uniq, rng.uniform(0.8, 1.2, len(uniq)))))


def clone(table: str, df: pd.DataFrame, k: int) -> pd.DataFrame:
    """Return clone number k of a table, renumbered ids, new SIREN / IBAN, varied amounts."""
    c = df.copy()
    f = factors(c.counterparty_id, k) if table in AMOUNT_COLS else None
    c["counterparty_id"] = c.counterparty_id.fillna("").map(lambda p: party(p, k))
    if table == "einvoices":
        c["invoice_id"] = c.invoice_id.map(lambda i: invoice(i, k))
        c["related_invoice_id"] = c.related_invoice_id.fillna("").map(lambda i: invoice(i, k))
        c["counterparty_siren"] = c.counterparty_siren.fillna("").map(lambda s: siren(s, k) if s else s)
        c["iban"] = c.iban.fillna("").map(lambda b: iban(b, k))
    elif table == "bank_movements":
        c["movement_id"] = c.movement_id.map(lambda m: numbered(m, k, MOVEMENT_STEP, 7))
        c["invoice_id"] = c.invoice_id.fillna("").map(lambda i: invoice(i, k))
    else:  # injected_events
        c["event_id"] = c.event_id.map(lambda e: numbered(e, k, EVENT_STEP, 4))
        c["invoice_id"] = c.invoice_id.fillna("").map(lambda i: invoice(i, k))
    for col in AMOUNT_COLS.get(table, []):
        c[col] = (c[col] * f).round(2)
    return c


def main() -> None:
    """Export, clone FACTOR-1 times, write one CSV per table and print a summary."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--factor", type=int, default=20, help="final size = factor x current size")
    factor = ap.parse_args().factor
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    for table in ["einvoices", "bank_movements", "injected_events"]:
        df = db.query_df(f"SELECT * FROM {table}")
        out = pd.concat([clone(table, df, k) for k in range(1, factor)], ignore_index=True)
        for col in out.columns:  # dates as YYYY-MM-DD, NULL as \N (ClickHouse CSV NULL marker)
            if pd.api.types.is_datetime64_any_dtype(out[col]):
                out[col] = out[col].dt.strftime("%Y-%m-%d").fillna("\\N")
        if "is_rejected" in out:
            out["is_rejected"] = out["is_rejected"].map({True: "true", False: "false"})
        path = OUT_DIR / f"{table}_clones_x{factor}.csv"
        out.to_csv(path, index=False)
        print(f"{table:<16} original {len(df):>7,} rows -> clones {len(out):>9,} rows "
              f"({path.stat().st_size / 1e6:.1f} MB) {path.name}")


if __name__ == "__main__":
    main()
