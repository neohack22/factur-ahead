-- Extensions pour les agents par cas d'usage (UC2 rejets, UC3 fraude, UC4 TVA).

ALTER TABLE factur.invoices ADD COLUMN IF NOT EXISTS platform LowCardinality(String) DEFAULT '';
ALTER TABLE factur.invoices ADD COLUMN IF NOT EXISTS rejection_reason LowCardinality(String) DEFAULT '';

CREATE TABLE IF NOT EXISTS factur.suppliers
(
    supplier_id String,
    name String,
    iban String
)
ENGINE = MergeTree ORDER BY supplier_id;

CREATE TABLE IF NOT EXISTS factur.supplier_invoices
(
    invoice_id String,
    supplier_id String,
    amount_ht Float64,
    vat_amount Float64,
    amount_ttc Float64,
    iban String,
    received_date Date,
    due_date Date,
    is_duplicate UInt8 DEFAULT 0
)
ENGINE = MergeTree ORDER BY (received_date, invoice_id);

-- UC2 : taux de rejet par plateforme agrée (PA) et par jour.

CREATE OR REPLACE VIEW factur.v_rejections_by_platform AS
SELECT
    toDate(e.event_time) AS day,
    i.platform AS platform,
    countIf(e.status IN ('rejetee', 'refusee')) AS rejections,
    count() AS submissions
FROM factur.invoice_events AS e
JOIN factur.invoices AS i ON i.invoice_id = e.invoice_id
GROUP BY day, platform;

-- UC4 : TVA collectée (encaissements clients) et déductible (factures fournisseurs).

CREATE OR REPLACE VIEW factur.v_vat_daily AS
SELECT
    day,
    sumIf(vat_collected, src = 'client')   AS vat_collected,
    sumIf(vat_deductible, src = 'fournisseur') AS vat_deductible
FROM
(
    SELECT
        toDate(e.event_time) AS day,
        'client' AS src,
        sumIf(i.amount_ttc - i.amount_ht, i.doc_type IN ('invoice', 'acompte')) AS vat_collected,
        toFloat64(0) AS vat_deductible
    FROM factur.invoice_events AS e
    JOIN factur.invoices AS i ON i.invoice_id = e.invoice_id
    WHERE e.status = 'encaissee'
    GROUP BY day
    UNION ALL
    SELECT
        received_date AS day,
        'fournisseur' AS src,
        toFloat64(0) AS vat_collected,
        sum(vat_amount) AS vat_deductible
    FROM factur.supplier_invoices
    GROUP BY day
)
GROUP BY day;

-- UC3 : dépense journalière par fournisseur (base du score d'anomalie).

CREATE OR REPLACE VIEW factur.v_supplier_daily_spend AS
SELECT
    received_date AS day,
    supplier_id,
    sum(amount_ttc) AS spend,
    count() AS n_invoices,
    max(is_duplicate) AS has_duplicate,
    uniqExact(iban) AS n_ibans
FROM factur.supplier_invoices
GROUP BY day, supplier_id;
