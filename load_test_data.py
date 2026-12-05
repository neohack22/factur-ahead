"""Load the DUMMY test data (test_data/*.parquet) into ClickHouse, for testing only.
Copy this file and the test_data folder into the factur-ahead folder, then:
    python load_test_data.py
Delete the tables / this kit once the team's real data is loaded."""
import pandas as pd
from src import db

DDL = {
    "einvoices": """CREATE TABLE einvoices (
        invoice_id String, direction LowCardinality(String), doc_type UInt16, counterparty_id String,
        counterparty_siren String, platform LowCardinality(String), category LowCardinality(String),
        issue_date Date, due_date Date, paid_date Nullable(Date), amount_ht Float64, vat_rate Float64,
        amount_tva Float64, amount_ttc Float64, prepaid_amount Float64, amount_due Float64, is_rejected Bool,
        reject_reason String, related_invoice_id String, iban String, status LowCardinality(String)
    ) ENGINE = MergeTree ORDER BY (direction, issue_date, counterparty_id)""",
    "bank_movements": """CREATE TABLE bank_movements (
        movement_id String, date Date, flow LowCardinality(String), counterparty_id String, amount Float64,
        invoice_id String, label LowCardinality(String)
    ) ENGINE = MergeTree ORDER BY (date, flow)""",
    "injected_events": """CREATE TABLE injected_events (
        event_id String, type LowCardinality(String), counterparty_id String, date Date, invoice_id String, detail String
    ) ENGINE = MergeTree ORDER BY date""",
}



if __name__ == "__main__":
    for name in ["einvoices", "bank_movements", "injected_events"]:
        df = pd.read_parquet(f"test_data/{name}.parquet")
        db.command(f"DROP TABLE IF EXISTS {name}")
        db.command(DDL[name])
        db.insert_df(name, df)
        print(f"{name}: {len(df):,} rows loaded")
    db.init_tables()
    print("output tables ok. Data covers", pd.read_parquet("test_data/bank_movements.parquet").date.min().date(),
          "->", pd.read_parquet("test_data/bank_movements.parquet").date.max().date())
