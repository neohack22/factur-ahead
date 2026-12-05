"""
Every on-screen label of the dashboard, in one dictionary per language
======================================================================
Why one place: the app speaks to two audiences (the CFO of an SME, the jury / engineers) and
will get a French version. Pages call t("key") instead of writing the text, so adding French
means adding a "fr" block below, without touching any page.

Rules for the CFO screens (Today, Cash forecast, To approve):
  - no q10 / q50 / q90 on screen: "low case", "likely", "high case" (technical names stay in
    tooltips and in the "How it works" pages);
  - severity words (Act now / Watch / OK) are separate from the category words (Cash forecast,
    Rejections...), so a colour always means a severity, never a category.
"""

LANG = "en"  # default language; a "fr" block can be added to TEXT later

TEXT = {
    "en": {
        # Navigation: two sections, CFO first (the user of the product), then the jury view
        "nav_cfo": "For the CFO",
        "nav_how": "How it works",
        "page_today": "Today",
        "page_forecast": "Cash forecast",
        "page_approve": "To approve",
        "page_agents": "Agents at work",
        "page_accuracy": "Accuracy test",
        # Categories (one per specialist agent), neutral style
        "cat_UC1": "Cash forecast",
        "cat_UC2": "Rejections",
        "cat_UC3": "Supplier fraud",
        "cat_UC4": "VAT",
        "cat_UC5": "Margin",
        "cat_UC6": "Deposits",
        # Severity, derived from the risk level already computed by the agents
        "sev_act": "Act now",
        "sev_watch": "Watch",
        "sev_ok": "OK",
        "fraud_first": "Possible fraud, act today",
        # Scenarios in plain words (CFO screens)
        "low": "Low case",
        "likely": "Likely",
        "high": "High case",
        "low_explained": "customers pay late, costs run high",
        # Today page
        "hook_breach": "Cash could fall below your {threshold} safety line on {date}",
        "hook_safe": "Cash stays above your {threshold} safety line for the next {days} days",
        "decision_title": "Decision proposed to you",
        "go_approve": "Review the {n} actions to approve",
        # To approve page
        "approve": "Approve",
        "reject": "Reject",
        "approved": "Approved, ready to send",
        "rejected": "Rejected",
        "toast_approved": "Approved: {action}. Nothing is sent in this demo.",
        "toast_rejected": "Rejected: {action}.",
        "actions_protect": "{n} actions protect {amount}",
        "all_decided": "All actions decided",
        "nothing_sent": "nothing is sent until you approve",
        "preview_remind": "Preview reminder email",
        "preview_hold": "Preview message to supplier",
        "preview_reissue": "Preview corrected invoices",
        "preview_deposit": "Preview deposit invoices",
        "preview_default": "Preview draft",
        "audit_trail": "Audit trail: every agent of this run is traced in Langfuse",
        "open_langfuse": "Open the latest real run in Langfuse",
        "langfuse_missing": "Langfuse trace: no real run reachable. Check the ClickHouse and Langfuse "
                            "settings (.env locally, Secrets on Streamlit Cloud).",
        # Cash forecast page
        "series": "Series",
        "weekly": "Weekly totals",
        "how_made": "How this forecast is made",
        "sql_title": "SQL run by the agent on ClickHouse",
        "timestral_title": "Timestral call on that history",
        # How it works
        "pipeline": "Orchestrator → 6 specialists → critic → drafter → you",
        "wape_plain": "WAPE = average forecast error, lower is better",
        "scores_title": "Evaluation scores of this run (sent to Langfuse)",
        "cost": "Cost",
        "duration": "Duration",
    },
}

# Display-only rewording of technical words found in the agents' texts (data left unchanged)
PLAIN = {
    "en": {
        "(cash-in at q10)": "(if customers pay late)",
        "above Timestral's q99 for this supplier": "far above what this supplier usually bills",
        "the stress-scenario gap": "the low-case gap",
        "the stress scenario": "the low case",
        "at the median,": "in the likely case,",
    },
}


def t(key: str, **values) -> str:
    """Label in the current language, with {placeholders} filled from values."""
    return TEXT[LANG][key].format(**values)


def plain(text: str) -> str:
    """Rewrite technical words of an agent's text for the CFO screens (display only)."""
    for tech, simple in PLAIN[LANG].items():
        text = text.replace(tech, simple)
    return text
