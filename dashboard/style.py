"""
Visual charter of the Factur-Ahead dashboard (infographie-storytelling) and small HTML components
=================================================================================================
One place for colours and components, modelled on the HAP Express interface: a colour keeps
the same meaning on every page.
  - blue   = Timestral / forecasts (the lead entity of the product);
  - violet = Mistral agents (orchestrator, critic, drafter);
  - orange = baseline to beat (seasonal-naive), threshold, something to watch;
  - green  = OK / approved;
  - the risk ladder (green, yellow, orange, red) keeps its own semantic colours.

Principles taken from the charter:
  - a page title gives the CONCLUSION ("Cash falls below the threshold in 27 days"), not the topic;
  - the key figure sits in a pill;
  - no jargon on screen when a plain word exists.

Fonts (Poppins and the Font Awesome icons) are declared in .streamlit/config.toml and served
from dashboard/static/: nothing is loaded from the Internet, so the demo works on any Wi-Fi.
Colours are written directly on each element (style="..."): Streamlit strips custom CSS
variables from rendered HTML.
"""

import html

import altair as alt
import streamlit as st

# ─── Colour tokens ──────────────────────────────────────────────────────────
BLUE = "#2a78d6"        # Timestral, forecasts, main action
VIOLET = "#4a3aa7"      # Mistral agents
ORANGE = "#eb6834"      # baseline, threshold, to watch
ORANGE_TEXT = "#b9471b"  # same orange, dark enough for white text and titles
GREEN = "#1baf7a"       # OK / approved (chart marks)
GREEN_TEXT = "#12805a"  # same green, dark enough for text (4.9:1; #1baf7a is 2.7:1)

BG = "#FAF8F5"          # page background
PANEL = "#F1EEE9"       # sidebar
TRACK = "#EFEDEA"       # bar tracks, separators
GHOST = "#E3DFD9"       # discreet borders
INK = "#1C1C1C"         # main text
GREY = "#6E6A66"        # captions
SOURCE = "#9A9591"      # discreet text

# Risk ladder of the orchestrator (stress scenario of UC1): mark colour for charts,
# text colour for titles and pills (white text needs a darker shade).
RISK = {
    "green": {"mark": GREEN, "text": GREEN_TEXT, "label": "Green", "rule": "no breach within 28 days"},
    "yellow": {"mark": "#d4a20b", "text": "#8a6a00", "label": "Yellow", "rule": "breach in more than 21 days"},
    "orange": {"mark": ORANGE, "text": ORANGE_TEXT, "label": "Orange", "rule": "breach in 7 to 21 days"},
    "red": {"mark": "#c62828", "text": "#a32020", "label": "Red", "rule": "breach in less than 7 days"},
}

# Code of each icon in the Font Awesome Solid font (displayed by the .fa class)
ICONS = {"heart": "f21e", "robot": "f544", "chart": "f201", "target": "f140", "check": "f00c",
         "warning": "f071", "user": "f4fc", "coins": "f51e", "clock": "f017", "link": "f0c1",
         "bulb": "f0eb", "info": "f05a", "flask": "f0c3", "database": "f1c0", "calendar": "f133",
         "shield": "f3ed", "invoice": "f570", "arrow": "f061", "cross": "f00d", "scale": "f24e",
         "list": "f03a", "eye": "f06e", "bolt": "f0e7", "wallet": "f555"}


def tint(color: str, t: float) -> str:
    """Mix a colour with the background: t=1 full colour, t=0 background.
    Used to "switch off" what is not the main point without turning it grey."""
    c = [int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    b = [int(BG.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{round(b[i] * (1 - t) + c[i] * t):02x}" for i in range(3))


def text_color(color: str) -> str:
    """Return the text-safe variant of a colour (light green and orange are too pale for text)."""
    return {GREEN: GREEN_TEXT, ORANGE: ORANGE_TEXT}.get(color, color)


def eur(value: float) -> str:
    """Amount in euros, rounded, thousands separated: €18,400 (English UI for the jury)."""
    return f"-€{abs(value):,.0f}" if value < 0 else f"€{value:,.0f}"


def apply_style():
    """CSS shared by all pages (called once by streamlit_app.py, before the page)."""
    st.markdown(f"""<style>
/* Font Awesome icons served locally (family declared in config.toml) */
.fa {{ font-family: 'IconesFA'; font-weight: 900; font-style: normal; }}
.block-container {{ padding: 2.6rem 2.5rem 2rem 2.5rem; max-width: 1240px; }}

/* Page header: kicker, 2-line message title, caption */
.kicker {{ font-weight: 600; font-size: .8rem; letter-spacing: .06em; text-transform: uppercase; }}
.kicker .fa {{ margin-right: 8px; }}
.title {{ font-weight: 800; font-size: 1.9rem; line-height: 1.32; color: {INK}; margin: 6px 0 6px 0; }}
.pill {{ display: inline-block; color: white; border-radius: 12px; padding: 0 12px; margin: 0 4px;
         line-height: 1.45; }}
.caption {{ color: {GREY}; font-size: .95rem; margin: 0 0 18px 0; }}

/* Cards: st.container(border=True) looks like the white cards of the charter */
[data-testid="stVerticalBlockBorderWrapper"] {{ background: white; border-color: {TRACK} !important;
    border-radius: 14px; }}

/* Figure tile. The accent bar is a straight rectangle inside the tile: a border-left
   would follow the rounded corner and get curved ends. */
.tile {{ position: relative; background: white; border: 1px solid {TRACK}; border-radius: 14px;
         padding: 14px 18px 14px 24px; height: 100%; }}
.bar {{ position: absolute; left: 0; top: 12px; bottom: 12px; width: 5px; }}
.tile-label {{ color: {GREY}; font-weight: 600; font-size: .9rem; display: flex; align-items: center; }}
.round {{ display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px;
          border-radius: 50%; color: white; font-size: .75rem; margin-right: 10px; flex-shrink: 0; }}
.tile-value {{ color: {INK}; font-size: 1.8rem; font-weight: 800; line-height: 1.3; margin-top: 6px; }}
.tile-context {{ color: {GREY}; font-size: .85rem; }}

/* Status chip */
.chip {{ display: inline-block; border-radius: 999px; padding: 1px 12px; font-size: .8rem;
         font-weight: 600; margin: 2px 6px 2px 0; white-space: nowrap; }}

/* Step line (agent plan, use cases) */
.step {{ display: flex; align-items: flex-start; padding: 10px 0; border-bottom: 1px solid {TRACK}; }}
.step:last-child {{ border-bottom: none; }}
.step .what {{ font-weight: 600; min-width: 230px; }}
.step .detail {{ color: {GREY}; font-size: .92rem; }}

/* "To remember" / "Honest about the misses" box */
.box {{ border-radius: 14px; padding: 14px 18px; margin: 6px 0; color: {INK}; font-size: .93rem; }}
.box .head {{ font-weight: 700; display: block; margin-bottom: 4px; }}

/* Checked rules (list with ticks) */
.rule {{ padding: 4px 0; }}
.rule .fa {{ margin-right: 10px; font-size: .8rem; }}

/* Sidebar: product identity and current run */
.brand {{ display: flex; align-items: center; margin: 0 0 10px 0; }}
.brand .name {{ font-weight: 800; font-size: 1.15rem; line-height: 1.1; }}
.brand .sub {{ color: {GREY}; font-size: .75rem; }}
.run-card {{ background: white; border-radius: 12px; padding: 12px 14px; margin-top: 8px; }}
.run-card .head {{ color: {GREY}; font-size: .7rem; font-weight: 600; letter-spacing: .05em; }}
.run-card .name {{ font-weight: 700; }}
.run-card .sub {{ color: {GREY}; font-size: .8rem; }}
</style>""", unsafe_allow_html=True)


# ─── Text pieces ────────────────────────────────────────────────────────────
def ico(name: str, color: str | None = None) -> str:
    """Font Awesome icon as HTML (name: key of ICONS)."""
    style = f' style="color:{color}"' if color else ""
    return f'<span class="fa"{style}>&#x{ICONS[name]};</span>'


def word(text: str, color: str) -> str:
    """Title word in the colour of its entity (text-safe variant when needed)."""
    return f'<span style="color:{text_color(color)}">{html.escape(text)}</span>'


def pill(text: str, color: str) -> str:
    """Key figure: white text on a coloured background."""
    return f'<span class="pill" style="background:{text_color(color)}">{html.escape(text)}</span>'


def chip(text: str, color: str, full: bool = False) -> str:
    """Status chip: pale by default, full to catch the eye."""
    bg, ink = (text_color(color), "white") if full else (tint(color, .16), text_color(color))
    return f'<span class="chip" style="background:{bg};color:{ink}">{html.escape(text)}</span>'


# Urgency: the ONLY colours of the main screens (red = now, orange = watch, green = fine),
# derived from the risk level the agents computed. Dark shades: white text stays readable (>= 4.5:1).
RED_TEXT = "#c62828"      # clearly red (5.6:1 with white text)
AMBER_TEXT = "#b45309"    # clearly orange, distinct from the red (5.0:1 with white text)
URGENCY = {"red": ("sev_red", RED_TEXT), "orange": ("sev_orange", AMBER_TEXT),
           "yellow": ("sev_orange", AMBER_TEXT), "green": ("sev_green", GREEN_TEXT)}


def urgency_color(level: str) -> str:
    """Text-safe colour of a risk level on the 3-colour urgency scale."""
    return URGENCY[level][1]


def category_chip(uc: str) -> str:
    """Category (Trésorerie, TVA...): no colour, so it never reads as an urgency."""
    from labels import t
    return f'<span class="chip" style="background:{TRACK};color:{GREY}">{html.escape(t("cat_" + uc))}</span>'


def severity_chip(level: str) -> str:
    """Urgency badge (À faire maintenant / À surveiller / Tout va bien): the only coloured badge."""
    from labels import t
    key, color = URGENCY[level]
    return chip(t(key), color, full=True)


# ─── Components ─────────────────────────────────────────────────────────────
def header(kicker: str, icon: str, color: str, line1: str, line2: str, caption: str):
    """Page header. line1 and line2 are HTML (may contain word() and pill())."""
    st.markdown(f'<div class="kicker" style="color:{text_color(color)}">{ico(icon)}{html.escape(kicker)}</div>'
                f'<div class="title">{line1}<br>{line2}</div>'
                f'<p class="caption">{caption}</p>', unsafe_allow_html=True)


def tile(label: str, icon: str, color: str, value: str, context: str):
    """Figure tile: icon badge + label, big value, context line (HTML) below."""
    st.markdown(f'<div class="tile"><span class="bar" style="background:{color}"></span>'
                f'<div class="tile-label"><span class="round" style="background:{text_color(color)}">'
                f'{ico(icon)}</span>{html.escape(label)}</div><div class="tile-value">{html.escape(value)}</div>'
                f'<div class="tile-context">{context}</div></div>', unsafe_allow_html=True)


def box(title: str, text: str, color: str = BLUE, icon: str = "bulb"):
    """Tinted box: the takeaway ("To remember") or an honesty note ("Honest about the misses")."""
    st.markdown(f'<div class="box" style="background:{tint(color, .13)}">'
                f'<span class="head" style="color:{text_color(color)}">{ico(icon)}&nbsp; {html.escape(title)}</span>'
                f'{text}</div>', unsafe_allow_html=True)


def brand():
    """Product identity, at the top of the sidebar."""
    from labels import t
    st.markdown(f'<div class="brand"><span class="round" style="background:{BLUE};width:42px;height:42px;'
                f'font-size:1.05rem">{ico("invoice")}</span><div><div class="name">Factur-Ahead</div>'
                f'<div class="sub">{html.escape(t("brand_sub"))}</div></div></div>', unsafe_allow_html=True)


def run_card(as_of):
    """Date of the analysis shown, with the "demo data" badge always visible (no technical names)."""
    from labels import day, t
    st.markdown(f'<div class="run-card"><div class="head">{html.escape(t("analysis_of"))}</div>'
                f'<div class="name">{html.escape(day(as_of, year=True))}</div>'
                f'<div style="margin-top:6px">{chip(t("demo_badge"), GREY, full=True)}</div></div>',
                unsafe_allow_html=True)


def source(text: str):
    """Small source line under a chart (charter: regular, discreet grey)."""
    st.markdown(f'<div style="color:{SOURCE};font-size:.78rem;margin-top:-6px">{text}</div>',
                unsafe_allow_html=True)


# ─── Altair ─────────────────────────────────────────────────────────────────
def chart(c: alt.Chart, height: int = 320) -> alt.Chart:
    """Apply the charter to an Altair chart: Poppins, grey axes, light grid, no frame.
    Pages pass theme=None to st.altair_chart, otherwise Streamlit's theme overrides this."""
    return (c.properties(height=height, background="white")
            .configure_view(strokeWidth=0)
            .configure_axis(labelFont="Poppins", titleFont="Poppins", labelColor=GREY, titleColor=GREY,
                            gridColor=TRACK, domainColor=GHOST, tickColor=GHOST, labelFontSize=11,
                            titleFontSize=11, titleFontWeight=500)
            .configure_legend(labelFont="Poppins", titleFont="Poppins", labelColor=INK, titleColor=GREY,
                              orient="top", labelFontSize=11, title=None)
            .configure_text(font="Poppins"))


def y_axis(title: str) -> alt.Axis:
    """Y axis with thousands written the reader's way: 120 000 in French, 120,000 in English."""
    from labels import lang
    expr = "replace(datum.label, /,/g, ' ')" if lang() == "fr" else "datum.label"
    return alt.Axis(title=title, labelExpr=expr)
