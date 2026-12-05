"""The 6 Factur-Ahead use cases. Each one: SQL (ClickHouse) -> Timestral forecast -> facts for the agents.
Every function takes as_of (YYYY-MM-DD), stores its forecasts/alerts in ClickHouse and returns a compact dict.

Reads only the DATA CONTRACT tables: einvoices, bank_movements (see DATA_CONTRACT.md)."""
import uuid
import numpy as np
import pandas as pd
from . import config, db, ts

H = config.HORIZON
LADDER = "green: no breach in horizon | yellow: >21 days | orange: 7-21 days | red: <7 days"
SALES_OK = "direction = 'sale' AND NOT is_rejected AND doc_type IN (380, 381)"   # revenue (deposits 386 excluded)
UNPAID_AT = "(paid_date IS NULL OR paid_date > {as_of:Date})"


def _p(as_of, **kw):
    return {"as_of": pd.Timestamp(as_of), **kw}


def _first_date():
    return pd.Timestamp(db.query_df("SELECT min(issue_date) AS d FROM einvoices").d.iloc[0])


def _alerts(rows, as_of, use_case, run_id):
    if rows:
        df = pd.DataFrame(rows)
        df.insert(0, "use_case", use_case)
        df.insert(0, "as_of", pd.Timestamp(as_of))
        df.insert(0, "run_id", run_id)
        for c, d in [("invoice_id", ""), ("amount_eur", 0.0), ("score", 0.0), ("evidence", "")]:
            df[c] = df[c].fillna(d) if c in df else d
        df["target"] = df["target"].astype(str)
        db.insert_df("alerts", df[["run_id", "as_of", "use_case", "alert_type", "target", "invoice_id",
                                   "amount_eur", "score", "evidence"]])


def risk_level(days_to_breach):
    if days_to_breach is None:
        return "green"
    return "yellow" if days_to_breach > 21 else "orange" if days_to_breach >= 7 else "red"


def _records(df):
    return df.astype(object).where(pd.notna(df), None).to_dict("records")


def _r(x, n=0):
    return None if x is None else round(float(x), n)


# =================================================================== UC1 — predictive treasury
def cash_series(as_of):
    start = _first_date()
    d = db.query_df("""SELECT date, sumIf(amount, flow = 'in') AS cash_in, sumIf(amount, flow = 'out') AS cash_out
                       FROM bank_movements WHERE date <= {as_of:Date} GROUP BY date""", _p(as_of))
    return ts.dense(d, "date", ["cash_in", "cash_out"], start, as_of)


def cash_balance(as_of):
    if config.CASH_BALANCE_AT_AS_OF is not None:
        return config.CASH_BALANCE_AT_AS_OF
    s = db.query_df("""SELECT sumIf(amount, flow = 'in') - sumIf(amount, flow = 'out') AS net
                       FROM bank_movements WHERE date <= {as_of:Date}""", _p(as_of)).net.iloc[0]
    return config.OPENING_BALANCE_EUR + float(s)


def due_covariates(as_of, start, end):
    """Amounts still unpaid at as_of, by due date: receivables (sales) and payables (purchases). No leakage."""
    d = db.query_df(f"""
        SELECT due_date, sumIf(amount_due, direction = 'sale') AS recv_due, sumIf(amount_due, direction = 'purchase') AS pay_due
        FROM einvoices
        WHERE NOT is_rejected AND doc_type != 381 AND issue_date <= {{as_of:Date}} AND {UNPAID_AT}
        GROUP BY due_date""", _p(as_of))
    return ts.dense(d, "due_date", ["recv_due", "pay_due"], start, end)


def uc1_cash(as_of, store=True) -> dict:
    as_of = pd.Timestamp(as_of)
    run_id = uuid.uuid4().hex[:12]
    hist = cash_series(as_of)
    dates = pd.date_range(hist.index[0], as_of + pd.Timedelta(days=H))
    due = due_covariates(as_of, dates[0], dates[-1])
    known = np.vstack([due.T.to_numpy(), ts.calendar(dates)])[None]
    q = ts.forecast(hist.T.to_numpy()[None], H, known)
    fc = ts.to_long(q, ["company"], ["cash_in", "cash_out"], as_of, "uc1_cash", run_id)

    bal0 = cash_balance(as_of)
    avg_out = float(hist.cash_out.iloc[-90:].mean())
    threshold = config.CASH_THRESHOLD_EUR or 10 * avg_out
    tdates = pd.date_range(as_of + pd.Timedelta(days=1), periods=H)
    scen = {"stress (in q10, out q90)": q[0.1][0, 0] - q[0.9][0, 1],
            "central (q50)": q[0.5][0, 0] - q[0.5][0, 1],
            "favourable (in q90, out q10)": q[0.9][0, 0] - q[0.1][0, 1]}
    proj = {}
    for name, net in scen.items():
        bal = bal0 + np.cumsum(net)
        below = np.where(bal < threshold)[0]
        proj[name] = {"min_balance": _r(bal.min()), "breach_date": str(tdates[below[0]].date()) if len(below) else None,
                      "days_to_breach": int(below[0] + 1) if len(below) else None}
    stress = proj["stress (in q10, out q90)"]

    # per-customer collections (many series): expected shortfall vs what is due in the horizon
    pc = db.query_df(f"""
        WITH top AS (SELECT counterparty_id FROM einvoices WHERE {SALES_OK} AND issue_date <= {{as_of:Date}}
                     GROUP BY counterparty_id ORDER BY sum(amount_ttc) DESC LIMIT {{n:UInt32}})
        SELECT counterparty_id, date, sum(amount) AS paid FROM bank_movements
        WHERE flow = 'in' AND date <= {{as_of:Date}} AND counterparty_id IN (SELECT counterparty_id FROM top)
        GROUP BY counterparty_id, date""", _p(as_of, n=config.TOP_CUSTOMERS))
    watch = []
    if len(pc):
        ids, arr = ts.panel(pc, "counterparty_id", "date", ["paid"], hist.index[0], as_of)
        qc = ts.forecast(arr, H)
        fcc = ts.to_long(qc, ids, ["cash_in"], as_of, "uc1_cash_customer", run_id)
        exp = pd.DataFrame({"counterparty_id": ids, "expected_q50": qc[0.5][:, 0, :].sum(1),
                            "expected_q10": qc[0.1][:, 0, :].sum(1)})
        due_c = db.query_df(f"""
            SELECT counterparty_id, sum(amount_due) AS due_in_horizon,
                   sumIf(amount_due, due_date < {{as_of:Date}}) AS already_overdue,
                   round(avgIf(dateDiff('day', due_date, paid_date), paid_date IS NOT NULL AND paid_date <= {{as_of:Date}}
                         AND paid_date > {{as_of:Date}} - 180), 1) AS avg_days_late_180d
            FROM einvoices WHERE direction = 'sale' AND NOT is_rejected AND doc_type != 381
              AND issue_date <= {{as_of:Date}} AND {UNPAID_AT} AND due_date <= {{as_of:Date}} + {{h:UInt32}}
            GROUP BY counterparty_id""", _p(as_of, h=H))
        exp = exp.merge(due_c, on="counterparty_id", how="inner")
        exp["expected_shortfall_q50"] = exp.due_in_horizon - exp.expected_q50
        watch = _records(exp.sort_values("expected_shortfall_q50", ascending=False).head(5).round(0))
        if store:
            ts.save(fcc)
    if store:
        ts.save(fc)
    weekly = {v: {f"week_{w + 1}": {k: _r(q[lv][0, i, w * 7:(w + 1) * 7].sum()) for k, lv in
                                    [("q10", 0.1), ("q50", 0.5), ("q90", 0.9)]} for w in range(H // 7)}
              for i, v in enumerate(["cash_in", "cash_out"])}
    return {"use_case": "UC1 predictive treasury", "forecast_run_id": run_id, "model": config.TIMESTRAL_MODEL,
            "balance_at_as_of": _r(bal0), "safety_threshold": _r(threshold), "weekly_forecast_eur": weekly,
            "projection": proj, "rule_level": risk_level(stress["days_to_breach"]), "ladder": LADDER,
            "customers_to_chase": watch}


# =================================================================== UC2 — rejections & refusals
def uc2_rejections(as_of, store=True) -> dict:
    as_of = pd.Timestamp(as_of)
    run_id = uuid.uuid4().hex[:12]
    start = _first_date()
    d = db.query_df("""SELECT platform, issue_date, count() AS n, countIf(is_rejected) AS n_rej
                       FROM einvoices WHERE direction = 'sale' AND issue_date <= {as_of:Date}
                       GROUP BY platform, issue_date""", _p(as_of))
    ids, arr = ts.panel(d, "platform", "issue_date", ["n", "n_rej"], start, as_of)
    q = ts.forecast(arr, H)
    if store:
        ts.save(ts.to_long(q, ids, ["n_invoices", "n_rejected"], as_of, "uc2_rejections", run_id))
    hist = db.query_df("""
        SELECT platform,
               countIf(is_rejected AND issue_date > {as_of:Date} - 180) / greatest(countIf(issue_date > {as_of:Date} - 180), 1) AS rate_180d,
               countIf(is_rejected AND issue_date > {as_of:Date} - 28) / greatest(countIf(issue_date > {as_of:Date} - 28), 1) AS rate_28d
        FROM einvoices WHERE direction = 'sale' AND issue_date <= {as_of:Date} GROUP BY platform""", _p(as_of))
    fc = pd.DataFrame({"platform": ids,
                       "forecast_rate_q50": q[0.5][:, 1].sum(1) / np.maximum(q[0.5][:, 0].sum(1), 1e-9),
                       "forecast_rate_q90": q[0.9][:, 1].sum(1) / np.maximum(q[0.5][:, 0].sum(1), 1e-9)})
    pa = hist.merge(fc, on="platform").round(4)
    pa["degrading"] = (pa.forecast_rate_q50 > 2 * pa.rate_180d) | (pa.rate_28d > 2 * pa.rate_180d)
    reasons = db.query_df("""SELECT reject_reason, count() AS n FROM einvoices
                             WHERE is_rejected AND issue_date > {as_of:Date} - 30 AND issue_date <= {as_of:Date}
                             GROUP BY reject_reason ORDER BY n DESC""", _p(as_of))
    blocked = db.query_df("""
        SELECT r.counterparty_id AS counterparty_id, r.platform AS platform, count() AS n_rejected_not_reissued,
               round(sum(r.amount_ttc)) AS blocked_eur, groupUniqArray(r.reject_reason) AS reasons
        FROM einvoices AS r
        WHERE r.direction = 'sale' AND r.is_rejected AND r.issue_date > {as_of:Date} - 60 AND r.issue_date <= {as_of:Date}
          AND r.invoice_id NOT IN (SELECT related_invoice_id FROM einvoices
                                   WHERE related_invoice_id != '' AND issue_date <= {as_of:Date})
        GROUP BY counterparty_id, platform ORDER BY blocked_eur DESC LIMIT 10""", _p(as_of))
    blocked["reasons"] = blocked["reasons"].apply(list)
    if store:
        _alerts([{"alert_type": "platform_degrading", "target": r.platform, "score": float(r.forecast_rate_q50),
                  "evidence": f"28d {r.rate_28d:.1%} vs 180d {r.rate_180d:.1%}, forecast q50 {r.forecast_rate_q50:.1%}"}
                 for r in pa[pa.degrading].itertuples()]
                + [{"alert_type": "invoice_blocked", "target": r.counterparty_id, "amount_eur": float(r.blocked_eur),
                    "evidence": ", ".join(r.reasons)} for r in blocked.itertuples()], as_of, "uc2", run_id)
    return {"use_case": "UC2 rejections & refusals", "forecast_run_id": run_id,
            "platforms": pa.to_dict("records"), "top_reasons_30d": reasons.to_dict("records"),
            "blocked_cash_rejected_not_reissued": blocked.to_dict("records"),
            "total_blocked_eur": _r(blocked.blocked_eur.sum())}


# =================================================================== UC3 — supplier fraud & anomalies
def uc3_fraud(as_of, window=28, store=True) -> dict:
    """Timestral anomaly score: forecast each supplier's last `window` days from data BEFORE the window,
    then score actual spend above q99. Plus SQL rules: IBAN change, duplicates, amount outliers."""
    as_of = pd.Timestamp(as_of)
    cutoff = as_of - pd.Timedelta(days=window)
    run_id = uuid.uuid4().hex[:12]
    start = _first_date()
    d = db.query_df("""SELECT counterparty_id, issue_date, sum(amount_ttc) AS spend FROM einvoices
                       WHERE direction = 'purchase' AND issue_date <= {as_of:Date}
                       GROUP BY counterparty_id, issue_date""", _p(as_of))
    ids, arr = ts.panel(d, "counterparty_id", "issue_date", ["spend"], start, as_of)
    n_hist = (cutoff - start).days + 1
    q = ts.forecast(arr[:, :, :n_hist], window)
    actual = arr[:, 0, n_hist:n_hist + window]
    q99 = q[0.99][:, 0, :actual.shape[1]]
    # robust floor for sparse (intermittent) supplier series: 3x the usual non-zero daily spend (last 180 d)
    recent = arr[:, 0, max(0, n_hist - 180):n_hist]
    usual = np.array([np.median(r[r > 0]) if (r > 0).any() else 0.0 for r in recent])
    bound = np.maximum(q99, 3 * usual[:, None])
    ratio = np.where(actual > 0, actual / np.maximum(bound, 1.0), 0.0)
    score = ratio.max(1)
    alerts = []
    for i in np.where(score > 1.0)[0]:
        day = int(np.argmax(ratio[i]))
        alerts.append({"alert_type": "timestral_anomaly", "target": ids[i], "score": float(score[i]),
                       "amount_eur": float(actual[i, day]),
                       "evidence": f"{(cutoff + pd.Timedelta(days=day + 1)).date()}: spend {actual[i, day]:.0f} EUR "
                                   f"vs Timestral q99 {q99[i, day]:.0f} (usual day {usual[i]:.0f})"})
    ib = db.query_df("""SELECT counterparty_id, iban, min(issue_date) AS first_seen FROM einvoices
                        WHERE direction = 'purchase' AND issue_date <= {as_of:Date} AND iban != ''
                        GROUP BY counterparty_id, iban""", _p(as_of))
    for sid, g in ib.groupby("counterparty_id"):
        g = g.sort_values("first_seen")
        if len(g) > 1 and g.first_seen.iloc[-1] > as_of - pd.Timedelta(days=60):
            alerts.append({"alert_type": "iban_change", "target": sid, "score": 5.0,
                           "evidence": f"new IBAN ...{g.iban.iloc[-1][-4:]} first seen {g.first_seen.iloc[-1].date()}"})
    dup = db.query_df("""
        SELECT counterparty_id, amount_ttc, groupArray(invoice_id) AS ids, count() AS n
        FROM einvoices WHERE direction = 'purchase' AND issue_date > {as_of:Date} - 60 AND issue_date <= {as_of:Date}
        GROUP BY counterparty_id, amount_ttc HAVING n > 1 AND max(issue_date) - min(issue_date) <= 30""", _p(as_of))
    for r in dup.itertuples():
        alerts.append({"alert_type": "duplicate_invoice", "target": r.counterparty_id, "invoice_id": list(r.ids)[-1],
                       "amount_eur": float(r.amount_ttc), "score": 5.0, "evidence": f"same amount on {list(r.ids)}"})
    out = db.query_df("""
        WITH med AS (SELECT counterparty_id, median(amount_ttc) AS m FROM einvoices
                     WHERE direction = 'purchase' AND issue_date > {as_of:Date} - 240 AND issue_date <= {as_of:Date} - 60
                     GROUP BY counterparty_id HAVING count() >= 5)
        SELECT e.counterparty_id AS counterparty_id, e.invoice_id AS invoice_id, e.amount_ttc AS amount_ttc,
               e.amount_ttc / med.m AS ratio
        FROM einvoices AS e INNER JOIN med ON e.counterparty_id = med.counterparty_id
        WHERE e.direction = 'purchase' AND e.issue_date > {as_of:Date} - 60 AND e.issue_date <= {as_of:Date}
          AND e.amount_ttc > 8 * med.m""", _p(as_of))
    for r in out.itertuples():
        alerts.append({"alert_type": "amount_outlier", "target": r.counterparty_id, "invoice_id": r.invoice_id,
                       "amount_eur": float(r.amount_ttc), "score": float(r.ratio),
                       "evidence": f"{r.ratio:.1f}x the supplier's usual amount"})
    # can the payment still be held? (unpaid at as_of)
    unpaid = db.query_df(f"""SELECT counterparty_id, round(sum(amount_due)) AS unpaid_eur FROM einvoices
                             WHERE direction = 'purchase' AND issue_date <= {{as_of:Date}} AND {UNPAID_AT}
                             GROUP BY counterparty_id""", _p(as_of)).set_index("counterparty_id").unpaid_eur
    for a in alerts:
        a["unpaid_eur_can_hold"] = float(unpaid.get(a["target"], 0.0))
    if store:
        _alerts(alerts, as_of, "uc3", run_id)
    flagged = sorted({a["target"] for a in alerts})
    res = {"use_case": "UC3 supplier fraud & anomalies", "n_suppliers_scored": len(ids),
           "anomaly_window": f"{(cutoff + pd.Timedelta(days=1)).date()} to {as_of.date()}",
           "suppliers_flagged": flagged, "alerts": sorted(alerts, key=lambda a: -a["score"])[:12]}
    res["evaluation"] = fraud_recall(as_of, flagged)
    return res


def fraud_recall(as_of, flagged):
    """Only for evaluation: compare with injected ground truth if the data team provides it."""
    if not db.table_exists("injected_events"):
        return None
    ev = db.query_df("""SELECT DISTINCT counterparty_id FROM injected_events WHERE type LIKE 'fraud%'
                        AND date > {as_of:Date} - 60 AND date <= {as_of:Date}""", _p(as_of))
    truth = set(ev.counterparty_id)
    if not truth:
        return {"note": "no injected fraud in the window"}
    tp = len(truth & set(flagged))
    return {"fraud_recall": round(tp / len(truth), 3), "precision": round(tp / max(len(flagged), 1), 3),
            "n_true": len(truth), "n_flagged": len(flagged)}


# =================================================================== UC4 — forecast VAT
def uc4_vat(as_of, store=True, cash=None) -> dict:
    """VAT of the current month = actual so far + Timestral forecast for the rest of the month (and next month)."""
    as_of = pd.Timestamp(as_of)
    run_id = uuid.uuid4().hex[:12]
    start = _first_date()
    d = db.query_df("""SELECT issue_date, sumIf(amount_tva, direction = 'sale') AS vat_collected,
                              sumIf(amount_tva, direction = 'purchase') AS vat_deductible
                       FROM einvoices WHERE NOT is_rejected AND issue_date <= {as_of:Date} GROUP BY issue_date""",
                    _p(as_of))
    hist = ts.dense(d, "issue_date", ["vat_collected", "vat_deductible"], start, as_of)
    end_next = (as_of + pd.offsets.MonthEnd(0)) + pd.offsets.MonthEnd(1)
    h = (end_next - as_of).days
    q = ts.forecast(hist.T.to_numpy()[None], h)
    if store:
        ts.save(ts.to_long(q, ["company"], ["vat_collected", "vat_deductible"], as_of, "uc4_vat", run_id))
    fdates = pd.date_range(as_of + pd.Timedelta(days=1), periods=h)
    out = []
    for m_end in [as_of + pd.offsets.MonthEnd(0), end_next]:
        m_start = m_end - pd.offsets.MonthBegin(1)
        known = hist.loc[(hist.index >= m_start) & (hist.index <= as_of)].sum()
        mask = (fdates >= m_start) & (fdates <= m_end)
        col = lambda lv, v: float(q[lv][0, v, :][mask].sum())
        net = {"low": known.vat_collected + col(0.1, 0) - known.vat_deductible - col(0.9, 1),
               "central": known.vat_collected + col(0.5, 0) - known.vat_deductible - col(0.5, 1),
               "high": known.vat_collected + col(0.9, 0) - known.vat_deductible - col(0.1, 1)}
        pay_date = (m_end + pd.Timedelta(days=1)).replace(day=min(config.VAT_PAYMENT_DAY, 28))
        out.append({"vat_month": m_end.strftime("%Y-%m"), "payment_date_approx": str(pay_date.date()),
                    "share_already_invoiced": round(float(known.vat_collected /
                                                    max(known.vat_collected + col(0.5, 0), 1e-9)), 2),
                    "vat_due_eur": {k: _r(max(v, 0)) for k, v in net.items()}})
    res = {"use_case": "UC4 forecast VAT", "forecast_run_id": run_id, "vat_payments": out,
           "note": "simplified: VAT on goods at invoice date; services are due on collection (to refine)."}
    if cash:   # impact of the high VAT scenario on the stress cash projection
        res["cash_note"] = (f"stress cash min balance {cash['projection']['stress (in q10, out q90)']['min_balance']} EUR "
                            f"vs threshold {cash['safety_threshold']} EUR; historical VAT payments are already part "
                            f"of the cash_out forecast")
    return res


# =================================================================== UC5 — real-time management balances (SIG)
def uc5_sig(as_of, store=True) -> dict:
    as_of = pd.Timestamp(as_of)
    run_id = uuid.uuid4().hex[:12]
    start = _first_date()
    d = db.query_df(f"""
        SELECT issue_date,
               sumIf(amount_ht, {SALES_OK}) AS revenue,
               sumIf(amount_ht, direction = 'purchase' AND category = 'marchandises' AND NOT is_rejected) AS purchases_goods,
               sumIf(amount_ht, direction = 'purchase' AND category != 'marchandises' AND NOT is_rejected) AS external_costs
        FROM einvoices WHERE issue_date <= {{as_of:Date}} GROUP BY issue_date""", _p(as_of))
    cols = ["revenue", "purchases_goods", "external_costs"]
    hist = ts.dense(d, "issue_date", cols, start, as_of)
    dates = pd.date_range(hist.index[0], as_of + pd.Timedelta(days=H))
    q = ts.forecast(hist.T.to_numpy()[None], H, ts.calendar(dates)[None])
    if store:
        ts.save(ts.to_long(q, ["company"], cols, as_of, "uc5_sig", run_id))
    payroll = config.MONTHLY_PAYROLL_EUR
    if payroll is None:
        p = db.query_df("""SELECT sum(amount) / 3 AS m FROM bank_movements WHERE flow = 'out'
                           AND (label ILIKE '%salaire%' OR counterparty_id = 'PAYROLL') AND date > {as_of:Date} - 90
                           AND date <= {as_of:Date}""", _p(as_of)).m.iloc[0]
        payroll = float(p or 0)
    staff, taxes = payroll * H / 30.4, config.MONTHLY_TAXES_EUR * H / 30.4

    def sig(rev, goods, ext):
        marge = rev - goods
        va = marge - ext
        return {"revenue": _r(rev), "gross_margin": _r(marge), "margin_rate": round(marge / rev, 3) if rev else None,
                "value_added": _r(va), "ebitda_ebe": _r(va - staff - taxes)}
    s = lambda lv, i: float(q[lv][0, i].sum())
    last = hist.iloc[-H:].sum()
    scen = {"low (revenue q10, costs q90)": sig(s(0.1, 0), s(0.9, 1), s(0.9, 2)),
            "central (q50)": sig(s(0.5, 0), s(0.5, 1), s(0.5, 2)),
            "high (revenue q90, costs q10)": sig(s(0.9, 0), s(0.1, 1), s(0.1, 2))}
    drivers = db.query_df("""
        SELECT counterparty_id, category,
               round(sumIf(amount_ht, issue_date > {as_of:Date} - 28)) AS last_28d,
               round(sumIf(amount_ht, issue_date > {as_of:Date} - 56 AND issue_date <= {as_of:Date} - 28)) AS prev_28d,
               last_28d - prev_28d AS increase
        FROM einvoices WHERE direction = 'purchase' AND NOT is_rejected AND issue_date <= {as_of:Date}
        GROUP BY counterparty_id, category ORDER BY increase DESC LIMIT 5""", _p(as_of))
    low_rate = scen["low (revenue q10, costs q90)"]["margin_rate"]
    return {"use_case": "UC5 real-time SIG", "forecast_run_id": run_id, "period": f"next {H} days",
            "assumptions": {"staff_costs": _r(staff), "taxes": _r(taxes),
                            "note": "no stock variation; purchases of goods = cost of goods sold"},
            "last_period_actual": sig(last.revenue, last.purchases_goods, last.external_costs),
            "forecast": scen, "margin_rate_threshold": config.MARGIN_RATE_THRESHOLD,
            "margin_alert": bool(low_rate is not None and low_rate < config.MARGIN_RATE_THRESHOLD),
            "suppliers_driving_costs": drivers.to_dict("records")}


# =================================================================== UC6 — deposits & cash without invoice
def uc6_deposits(as_of, store=True) -> dict:
    as_of = pd.Timestamp(as_of)
    run_id = uuid.uuid4().hex[:12]
    start = _first_date()
    no_inv = db.query_df("""
        SELECT m.movement_id AS movement_id, m.date AS date, m.counterparty_id AS counterparty_id, m.amount AS amount
        FROM bank_movements AS m
        WHERE m.flow = 'in' AND m.invoice_id = '' AND m.date > {as_of:Date} - 120 AND m.date <= {as_of:Date}
          AND m.counterparty_id IN (SELECT DISTINCT counterparty_id FROM einvoices WHERE direction = 'sale')
        ORDER BY m.amount DESC""", _p(as_of))
    wrong_final = db.query_df("""
        SELECT f.invoice_id AS invoice_id, f.counterparty_id AS counterparty_id, f.amount_ttc AS total_ttc,
               d.amount_ttc AS deposit_ttc, f.prepaid_amount AS prepaid_declared
        FROM einvoices AS f INNER JOIN (SELECT invoice_id, amount_ttc FROM einvoices WHERE doc_type = 386) AS d
             ON f.related_invoice_id = d.invoice_id
        WHERE f.doc_type = 380 AND f.issue_date > {as_of:Date} - 120 AND f.issue_date <= {as_of:Date}
          AND abs(f.prepaid_amount - d.amount_ttc) > 0.01""", _p(as_of))
    # Timestral: expected advance receipts (deposits) over the horizon
    adv = db.query_df("""
        SELECT m.date AS date, sum(m.amount) AS advances FROM bank_movements AS m
        WHERE m.flow = 'in' AND m.date <= {as_of:Date} AND (m.invoice_id = '' OR m.invoice_id IN
              (SELECT invoice_id FROM einvoices WHERE doc_type = 386))
          AND m.counterparty_id IN (SELECT DISTINCT counterparty_id FROM einvoices WHERE direction = 'sale')
        GROUP BY m.date""", _p(as_of))
    hist = ts.dense(adv, "date", ["advances"], start, as_of)
    q = ts.forecast(hist.T.to_numpy()[None], H)
    if store:
        ts.save(ts.to_long(q, ["company"], ["advance_receipts"], as_of, "uc6_deposits", run_id))
        _alerts([{"alert_type": "receipt_without_invoice", "target": r.counterparty_id, "amount_eur": float(r.amount),
                  "evidence": f"received {r.date.date()}, issue a deposit invoice (type 386), VAT "
                              f"~{r.amount / 6:.0f} EUR at 20%"} for r in no_inv.itertuples()]
                + [{"alert_type": "final_invoice_ignores_deposit", "target": r.counterparty_id,
                    "invoice_id": r.invoice_id, "amount_eur": float(r.deposit_ttc),
                    "evidence": f"prepaid declared {r.prepaid_declared} vs deposit {r.deposit_ttc} (BT-113)"}
                   for r in wrong_final.itertuples()], as_of, "uc6", run_id)
    return {"use_case": "UC6 deposits & cash without invoice", "forecast_run_id": run_id,
            "receipts_without_invoice": _records(no_inv.head(10).assign(date=no_inv.date.dt.date.astype(str))),
            "n_receipts_without_invoice": len(no_inv), "vat_at_risk_eur": _r(no_inv.amount.sum() / 6),
            "final_invoices_ignoring_deposit": wrong_final.head(10).to_dict("records"),
            "expected_advance_receipts_next_28d": {k: _r(q[lv][0, 0].sum()) for k, lv in
                                                   [("q10", 0.1), ("q50", 0.5), ("q90", 0.9)]},
            "rules": "every receipt containing VAT must be justified by an invoice: deposit invoice = type 386 "
                     "(use case 20), final invoice = use case 21 with BT-113 prepaid amount, deposit credit note = 503"}


USE_CASES = {"cash": uc1_cash, "rejections": uc2_rejections, "fraud": uc3_fraud,
             "vat": uc4_vat, "sig": uc5_sig, "deposits": uc6_deposits}