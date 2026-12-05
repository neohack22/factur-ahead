"""Factur-Ahead UI (Gradio): one screen for the 5-step demo, zero local install.

  python -m src.ui                 # http://127.0.0.1:7860
  SHARE=1 python -m src.ui         # public link (Colab, no install needed)
Tabs follow the demo: live multi-agent run -> Timestral forecast bands -> human approval gate
-> measured backtest -> alerts. All data comes from ClickHouse output tables (rule 2);
every future number shown was produced by Timestral (rule 1)."""
import os
import re
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pandas as pd
import gradio as gr

from . import db, agents, config
from .evaluation import summarize

RISK = {"green": ("#16a34a", "VERT"), "yellow": ("#ca8a04", "JAUNE"),
        "orange": ("#ea580c", "ORANGE"), "red": ("#dc2626", "ROUGE")}
LADDER = "vert: aucune rupture à 28 j · jaune: >21 j · orange: 7-21 j · rouge: <7 j"


def _euro(v) -> str:
    try:
        return f"{float(v):,.0f} €".replace(",", " ")
    except (TypeError, ValueError):
        return "—"


def langfuse_url(trace_id: str) -> str:
    host = os.getenv("LANGFUSE_HOST", "").rstrip("/")
    return f"{host}/trace/{trace_id}" if host and trace_id else ""


def default_as_of() -> str:
    try:
        d = db.query_df("SELECT max(date) AS d FROM bank_movements").d.iloc[0]
        return str((pd.Timestamp(d) - pd.Timedelta(days=45)).date())
    except Exception:
        return str(pd.Timestamp.now().date())


# ------------------------------------------------------------------ header (step 5: cost + Langfuse)
def refresh_kpi() -> str:
    try:
        df = db.query_df("SELECT * FROM agent_runs ORDER BY created_at DESC LIMIT 1")
        tot = db.query_df("SELECT count() AS n, sum(cost_usd) AS c, avg(latency_s) AS l FROM agent_runs")
    except Exception as e:
        return f"<p style='color:#b91c1c'>ClickHouse non disponible: <code>{e}</code></p>"
    if df.empty:
        return f"<p>Aucun run pour l'instant. {LADDER}.</p>"
    r = df.iloc[0]
    color, label = RISK.get(str(r.risk_level), ("#64748b", str(r.risk_level)))
    match = "✅" if str(r.risk_level) == str(r.rule_level) else "⚠️"
    url = langfuse_url(str(r.trace_id))
    link = f" <a href='{url}' target='_blank'>trace Langfuse ↗</a>" if url else ""
    n = int(tot.n.iloc[0]) if len(tot) else 0
    return f"""<div style="display:flex;gap:18px;align-items:center;flex-wrap:wrap;border:1px solid #e5e7eb;
        border-radius:10px;padding:10px 16px">
      <div style="background:{color};color:#fff;font-weight:700;border-radius:8px;padding:8px 14px;font-size:18px">
        Risque {label}</div>
      <div>Rupture (stress): <b>{r.breach_date_stress if 'breach_date_stress' in df.columns else '—'}</b></div>
      <div>Coût du run: <b>{_euro(r.cost_usd)}</b></div>
      <div>Latence: <b>{float(r.latency_s):.0f} s</b></div>
      <div>Appels LLM: <b>{int(r.n_llm_calls)}</b></div>
      <div>{match} niveau agent vs règle: <b>{r.risk_level}</b> / <b>{r.rule_level}</b></div>
      <div>Runs: <b>{n}</b> · coût cumulé: <b>{_euro(tot.c.iloc[0] if len(tot) else 0)}</b>{link}</div>
    </div><p style="color:#64748b;margin:4px 0 0">{LADDER}</p>"""


# ------------------------------------------------------------------ step 1-2-4: live run -> decision with range
def _decision_md(d: dict, out: dict) -> str:
    color, label = RISK.get(str(d.get("risk_level")), ("#64748b", str(d.get("risk_level"))))
    lines = [f"### Décision — risque **<span style='color:{color}'>{label}</span>**"
             f" · rupture (stress): **{d.get('breach_date_stress') or 'aucune à 28 j'}**",
             d.get("summary", ""), "",
             f"**Incertitude:** {d.get('uncertainty', '—')}", ""]
    acts = d.get("actions_proposed") or []
    if acts:
        lines.append("**Actions proposées (aucune n'est envoyée sans approbation humaine):**")
        lines += [f"{i}. {a}" for i, a in enumerate(acts, 1)]
    return "\n".join(lines)


def _uc_md(d: dict) -> str:
    by = d.get("by_use_case") or {}
    if not by:
        return "_Aucun détail par cas d'usage dans la réponse._"
    return "\n".join(f"**{k.upper()}** — {v}" for k, v in by.items())


def run_copilot(question: str, as_of: str):
    question, as_of = (question or "").strip(), (as_of or default_as_of()).strip()
    if not question:
        return refresh_kpi(), "<p style='color:#b91c1c'>Pose une question.</p>", "", "", *refresh_all()
    try:
        from langfuse import get_client
        out = agents.run(question, as_of)
        getattr(get_client(), "flush", lambda: None)()
    except Exception as e:
        return (refresh_kpi(), f"<p style='color:#b91c1c'>Run échoué: <code>{type(e).__name__}: {e}</code>"
                "<br>Vérifie MISTRAL_API_KEY, ClickHouse et les données (load_test_data.py).</p>", "", "", *refresh_all())
    d = out.get("decision", {})
    url = langfuse_url(str(out.get("trace_id", "")))
    link = f" · <a href='{url}' target='_blank'>trace Langfuse de ce run ↗</a>" if url else ""
    meta = (f"<p>run <code>{out.get('run_id')}</code> · coût <b>{_euro(out.get('cost_usd'))}</b> · "
            f"latence <b>{out.get('latency_s')} s</b>{link}</p>")
    return (refresh_kpi(), meta, _decision_md(d, out), _uc_md(d), *refresh_all())


# ------------------------------------------------------------------ step 3: the forecast that produced the numbers
def forecast_fig(variable: str):
    try:
        df = db.query_df("""SELECT use_case, model, target_date AS d, q10, q50, q90 FROM forecasts
                            WHERE variable = {v:String}
                              AND run_id = (SELECT run_id FROM forecasts WHERE variable = {v:String}
                                            ORDER BY created_at DESC LIMIT 1)
                            ORDER BY target_date""", {"v": variable or ""})
    except Exception as e:
        fig, ax = plt.subplots(figsize=(9, 2.6))
        ax.text(.5, .5, f"ClickHouse non disponible: {e}", ha="center")
        ax.axis("off")
        return fig
    fig, ax = plt.subplots(figsize=(9.5, 3.4))
    if df.empty:
        ax.text(.5, .5, "Pas de prévision stockée pour cette variable — lance un run d'abord.", ha="center")
        ax.axis("off")
        return fig
    d = pd.to_datetime(df.d)
    ax.fill_between(d, df.q10, df.q90, alpha=.25, color="#2563eb", label="q10–q90")
    ax.plot(d, df.q50, color="#2563eb", lw=2, label="q50 (médiane)")
    ax.set_title(f"{variable} — {df.use_case.iloc[0]} · {df.model.iloc[0]} · horizon {len(df)} j "
                 "(chaque chiffre vient de Timestral)", fontsize=10)
    ax.set_ylabel("EUR / jour")
    ax.yaxis.set_major_formatter(lambda x, _: f"{x:,.0f}".replace(",", " "))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax.legend(loc="upper left", fontsize=8)
    fig.autofmt_xdate()
    fig.tight_layout()
    return fig


def refresh_forecast(variable: str):
    try:
        vars_ = db.query_df("SELECT DISTINCT variable FROM forecasts ORDER BY variable").variable.tolist()
    except Exception:
        vars_ = []
    if vars_ and variable not in vars_:
        variable = vars_[0]
    return gr.update(choices=vars_, value=variable), forecast_fig(variable)


# ------------------------------------------------------------------ human approval gate (step 4 continued)
LEVELS = {"green": "vert", "yellow": "jaune", "orange": "orange", "red": "rouge"}


def refresh_pending():
    try:
        df = db.query_df("""SELECT action_id, use_case, level, action_type, target, draft, status
                            FROM pending_actions FINAL ORDER BY created_at DESC LIMIT 50""")
    except Exception:
        return pd.DataFrame()
    if not df.empty:
        df["level"] = df.level.map(lambda x: LEVELS.get(str(x), str(x)))
    return df


def decide(ids: str, approve: bool):
    clean = [re.sub(r"[^A-Za-z0-9_-]", "", s) for s in re.split(r"[\s,]+", ids or "") if s.strip()]
    clean = [s for s in clean if s]
    pend = refresh_pending()
    if not clean:
        return "Donne un ou plusieurs `action_id` (voir la table), ou laisse vide pour ne rien faire.", pend
    open_ = pend[pend.status == "awaiting_approval"]
    todo = open_[open_.action_id.isin(clean)]
    if todo.empty:
        return "Aucune action en attente avec ces identifiants (déjà traitées ?).", pend
    rows = todo.copy()
    rows["status"] = "approved_sandbox" if approve else "rejected_by_human"
    rows["created_at"] = pd.Timestamp.now()
    db.insert_df("pending_actions", rows)
    verb = "APPROUVÉES (bac à sable, rien n'est envoyé)" if approve else "REJETÉES"
    return f"{len(rows)} action(s) {verb}: " + ", ".join(f"`{a}`" for a in rows.action_id), refresh_pending()


# ------------------------------------------------------------------ measured backtest (rule 4) and alerts
def refresh_backtest():
    try:
        bt = db.query_df("SELECT cutoff, variable, wape_timestral, wape_naive, coverage_q10_q90 FROM backtests")
    except Exception:
        return pd.DataFrame(), pd.DataFrame()
    if bt.empty:
        return pd.DataFrame(), bt
    try:
        return summarize(bt), bt
    except Exception:
        g = bt.groupby("variable").agg(wape_timestral_mean=("wape_timestral", "mean"),
                                       wape_naive_mean=("wape_naive", "mean"),
                                       coverage_q10_q90_mean=("coverage_q10_q90", "mean")).round(3).reset_index()
        return g, bt


def refresh_alerts():
    try:
        return db.query_df("""SELECT created_at, use_case, alert_type, target, invoice_id, amount_eur, score, evidence
                              FROM alerts ORDER BY created_at DESC LIMIT 100""")
    except Exception:
        return pd.DataFrame()


def refresh_all():
    var_u, fig = refresh_forecast(None)
    bt_sum, bt_raw = refresh_backtest()
    return var_u, fig, refresh_pending(), bt_sum, bt_raw, refresh_alerts()


def build() -> gr.Blocks:
    with gr.Blocks(title="Factur-Ahead") as demo:
        gr.Markdown("# Factur-Ahead — copilote de trésorerie préventive (e-invoicing obligatoire)\n"
                    "Facture d'abord avec le **backtest mesuré**, puis le run multi-agents: Timestral produit "
                    "les chiffres, Mistral Large 4 décide, rien n'est envoyé sans approbation humaine.")
        kpi = gr.HTML(refresh_kpi())
        with gr.Tab("1 · Run multi-agents en direct"):
            with gr.Row():
                as_of = gr.Textbox(label="Date d'analyse (as_of)", value=default_as_of(), scale=1)
                question = gr.Textbox(label="Question", scale=4,
                                      value="Full health check: cash, rejections, fraud, VAT, margin, deposits")
            btn = gr.Button("Lancer le run (orchestrateur → 6 agents → critique → rédacteur)", variant="primary")
            out_meta = gr.HTML()
            out_dec = gr.Markdown()
            with gr.Accordion("Détail par cas d'usage (UC1 trésorerie · UC2 rejets · UC3 fraude · UC4 TVA · "
                              "UC5 SIG · UC6 acomptes)", open=True):
                out_uc = gr.Markdown()
        with gr.Tab("2 · Prévisions Timestral (q10 / q50 / q90)"):
            with gr.Row():
                var = gr.Dropdown(label="Variable", choices=[], interactive=True, scale=2)
                btn_f = gr.Button("Rafraîchir", scale=0)
            plot = gr.Plot()
            gr.Markdown("Prévisions stockées dans ClickHouse (`factur.forecasts`) lors du dernier run — "
                        "relisibles après coup, comme exigé.")
        with gr.Tab("3 · Prescriptions — gate humain"):
            gr.Markdown("Aucune action n'est envoyée automatiquement. Approuve ou rejette par `action_id` "
                        "(bac à sable).")
            pend = gr.Dataframe(label="pending_actions", interactive=False, wrap=True)
            with gr.Row():
                ids = gr.Textbox(label="action_id à traiter (séparés par un espace)", scale=3)
                b_ok = gr.Button("✅ Approuver", variant="primary", scale=0)
                b_no = gr.Button("🚫 Rejeter", scale=0)
            act_log = gr.Markdown()
        with gr.Tab("4 · Backtest mesuré (Timestral vs naïf saisonnier)"):
            bt_sum_df = gr.Dataframe(label="Synthèse par variable", interactive=False)
            bt_raw_df = gr.Dataframe(label="Détail par fenêtre", interactive=False)
        with gr.Tab("5 · Alertes (fraude, rejets, anomalies)"):
            al_df = gr.Dataframe(label="alerts", interactive=False, wrap=True)
        demo.load(refresh_kpi, None, kpi)
        demo.load(refresh_all, None, [var, plot, pend, bt_sum_df, bt_raw_df, al_df])
        btn.click(run_copilot, [question, as_of],
                  [kpi, out_meta, out_dec, out_uc, var, plot, pend, bt_sum_df, bt_raw_df, al_df])
        btn_f.click(refresh_forecast, [var], [var, plot])
        var.change(forecast_fig, [var], plot)
        b_ok.click(decide, [ids, gr.State(True)], [act_log, pend])
        b_no.click(decide, [ids, gr.State(False)], [act_log, pend])
    return demo


if __name__ == "__main__":
    build().queue().launch(server_name=os.getenv("GRADIO_SERVER_NAME", "127.0.0.1"),
                           share=os.getenv("SHARE", "0") == "1")
