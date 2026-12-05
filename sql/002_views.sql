-- Séries journalières utilisées par Timestral et par le backtest.
-- Encaissements nets (factures + acomptes encaissés, moins les avoirs encaissés).

CREATE OR REPLACE VIEW factur.v_daily_cash_in AS
SELECT
    toDate(e.event_time) AS day,
    sumIf(i.amount_ttc, i.doc_type IN ('invoice', 'acompte'))
      - sumIf(i.amount_ttc, i.doc_type = 'avoir') AS cash_in
FROM factur.invoice_events AS e
JOIN factur.invoices AS i ON i.invoice_id = e.invoice_id
WHERE e.status = 'encaissee'
GROUP BY day;

CREATE OR REPLACE VIEW factur.v_daily_invoiced AS
SELECT
    issued_date AS day,
    sum(amount_ttc) AS invoiced
FROM factur.invoices
WHERE doc_type IN ('invoice', 'acompte')
GROUP BY day;

CREATE OR REPLACE VIEW factur.v_daily_refused AS
SELECT
    toDate(e.event_time) AS day,
    sum(i.amount_ttc) AS refused
FROM factur.invoice_events AS e
JOIN factur.invoices AS i ON i.invoice_id = e.invoice_id
WHERE e.status IN ('rejetee', 'refusee')
GROUP BY day;

CREATE OR REPLACE VIEW factur.v_daily_series AS
SELECT
    d.day,
    coalesce(c.cash_in, 0)   AS cash_in,
    coalesce(v.invoiced, 0)  AS invoiced,
    coalesce(r.refused, 0)   AS refused
FROM
(
    SELECT DISTINCT day FROM factur.v_daily_cash_in
    UNION DISTINCT SELECT DISTINCT day FROM factur.v_daily_invoiced
    UNION DISTINCT SELECT DISTINCT day FROM factur.v_daily_refused
) AS d
LEFT JOIN factur.v_daily_cash_in   AS c ON c.day = d.day
LEFT JOIN factur.v_daily_invoiced  AS v ON v.day = d.day
LEFT JOIN factur.v_daily_refused   AS r ON r.day = d.day
ORDER BY d.day;

-- Échéances déjà connues : maturités des factures émises, jour par jour.
-- Sert de known-future covariate pour Timestral et de sorties pour la projection de solde.

CREATE OR REPLACE VIEW factur.v_scheduled_maturities AS
SELECT
    due_date AS day,
    sumIf(amount_ttc, doc_type IN ('invoice', 'acompte'))
      - sumIf(amount_ttc, doc_type = 'avoir') AS scheduled_in
FROM factur.invoices
GROUP BY day;

-- Balance âgée : créances ouvertes (émises, pas encore encaissées ni avoirées).

CREATE OR REPLACE VIEW factur.v_open_receivables AS
SELECT
    i.client_id,
    i.invoice_id,
    i.amount_ttc,
    i.issued_date,
    i.due_date,
    dateDiff('day', i.due_date, today()) AS days_overdue
FROM factur.invoices AS i
WHERE i.doc_type IN ('invoice', 'acompte')
  AND i.corrected_by = ''
  AND NOT EXISTS (
      SELECT 1 FROM factur.invoice_events e
      WHERE e.invoice_id = i.invoice_id AND e.status = 'encaissee'
  );
