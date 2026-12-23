"""PharmaIntel enterprise UI theme system (Light & Dark modes) and UI components."""

from __future__ import annotations

import plotly.io as pio
import streamlit as st

COLORS = {
    "primary": "#0F172A",
    "secondary": "#334155",
    "accent": "#0D9488",
    "bg_light": "#F8FAFC",
    "card_light": "#FFFFFF",
    "bg_dark": "#0B1120",
    "card_dark": "#151F32",
    "border_light": "#E2E8F0",
    "border_dark": "#263449",
    "text_light": "#0F172A",
    "text_muted_light": "#475569",
    "text_dark": "#F1F5F9",
    "text_muted_dark": "#94A3B8",
    "success": "#16A34A",
    "warning": "#F59E0B",
    "danger": "#DC2626",
}

EXPIRY_BUCKET_COLORS = {
    "Already Expired": "#991B1B",
    "0–30 days": "#DC2626",
    "31–60 days": "#EA580C",
    "61–90 days": "#F59E0B",
    "91–180 days": "#0284C7",
    "Safe (>180 days)": "#16A34A",
}

CATEGORY_SEQUENCE = [
    "#0D9488",
    "#0F172A",
    "#2563EB",
    "#7C3AED",
    "#EA580C",
    "#16A34A",
    "#D97706",
    "#0891B2",
    "#475569",
    "#DC2626",
]


def get_theme_palette(dark_mode: bool = False) -> dict[str, str]:
    """Return active surface/text/border color tokens."""
    if dark_mode:
        return {
            "bg": COLORS["bg_dark"],
            "card": COLORS["card_dark"],
            "border": COLORS["border_dark"],
            "text": COLORS["text_dark"],
            "muted": COLORS["text_muted_dark"],
            "primary": "#38BDF8",
            "accent": "#14B8A6",
            "plotly_template": "plotly_dark",
        }
    return {
        "bg": COLORS["bg_light"],
        "card": COLORS["card_light"],
        "border": COLORS["border_light"],
        "text": COLORS["text_light"],
        "muted": COLORS["text_muted_light"],
        "primary": COLORS["primary"],
        "accent": COLORS["accent"],
        "plotly_template": "plotly_white",
    }


def apply_custom_css(dark_mode: bool = False) -> None:
    """Inject clean, minimal enterprise BI stylesheet for Light/Dark mode."""
    p = get_theme_palette(dark_mode)
    sidebar_bg = "#0F172A" if dark_mode else "#FFFFFF"
    st.markdown(
        f"""
        <style>
        .stApp {{
            background-color: {p['bg']};
            color: {p['text']};
        }}
        section[data-testid="stSidebar"] {{
            background-color: {sidebar_bg};
            border-right: 1px solid {p['border']};
        }}
        .pi-header {{
            padding: 0.4rem 0 0.8rem 0;
            border-bottom: 1px solid {p['border']};
            margin-bottom: 1rem;
        }}
        .pi-header h1 {{
            font-size: 1.65rem;
            font-weight: 700;
            color: {p['text']};
            margin: 0;
            letter-spacing: -0.02em;
        }}
        .pi-header p {{
            font-size: 0.9rem;
            color: {p['muted']};
            margin: 0.25rem 0 0 0;
        }}
        .pi-kpi-card {{
            background-color: {p['card']};
            border: 1px solid {p['border']};
            border-left: 3px solid {p['accent']};
            border-radius: 10px;
            padding: 0.85rem 1rem;
            margin-bottom: 0.7rem;
            min-height: 92px;
        }}
        .pi-kpi-card.danger {{ border-left-color: {COLORS['danger']}; }}
        .pi-kpi-card.warning {{ border-left-color: {COLORS['warning']}; }}
        .pi-kpi-card.success {{ border-left-color: {COLORS['success']}; }}
        .pi-kpi-card.neutral {{ border-left-color: {p['primary']}; }}
        .pi-kpi-label {{
            font-size: 0.73rem;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: {p['muted']};
            font-weight: 600;
            margin-bottom: 0.25rem;
        }}
        .pi-kpi-value {{
            font-size: 1.38rem;
            font-weight: 700;
            color: {p['text']};
            line-height: 1.2;
        }}
        .pi-kpi-delta {{
            font-size: 0.76rem;
            margin-top: 0.22rem;
            font-weight: 600;
        }}
        .pi-delta-pos {{ color: {COLORS['success']}; }}
        .pi-delta-neg {{ color: {COLORS['danger']}; }}
        .pi-delta-muted {{ color: {p['muted']}; font-weight: 400; }}
        .pi-badge {{
            display: inline-block;
            font-size: 0.72rem;
            font-weight: 600;
            padding: 0.18rem 0.55rem;
            border-radius: 999px;
            background: rgba(13, 148, 136, 0.14);
            color: {p['accent']};
            border: 1px solid rgba(13, 148, 136, 0.35);
        }}
        .pi-badge-synth {{
            display: inline-block;
            font-size: 0.71rem;
            font-weight: 600;
            padding: 0.2rem 0.6rem;
            border-radius: 6px;
            background: rgba(245, 158, 11, 0.14);
            color: #B45309;
            border: 1px solid rgba(245, 158, 11, 0.4);
        }}
        .block-container {{
            padding-top: 1.4rem;
            padding-bottom: 2.2rem;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )
    pio.templates.default = p["plotly_template"]


def render_page_header(title: str, subtitle: str, badge: str | None = None) -> None:
    """Render a consistent minimal page header."""
    badge_html = f'<span class="pi-badge" style="margin-left:0.6rem;">{badge}</span>' if badge else ""
    st.markdown(
        f"""
        <div class="pi-header">
            <h1>{title}{badge_html}</h1>
            <p>{subtitle}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(
    label: str,
    value: str,
    delta: str | None = None,
    delta_positive: bool = True,
    tone: str = "accent",
    help_text: str | None = None,
) -> None:
    """Render a crisp enterprise KPI card with optional delta & tone border."""
    tone_class = tone if tone in ("accent", "danger", "warning", "success", "neutral") else "accent"
    if delta:
        d_cls = "pi-delta-pos" if delta_positive else "pi-delta-neg"
        delta_html = f'<div class="pi-kpi-delta {d_cls}">{delta}</div>'
    elif help_text:
        delta_html = f'<div class="pi-kpi-delta pi-delta-muted">{help_text}</div>'
    else:
        delta_html = '<div class="pi-kpi-delta pi-delta-muted">&nbsp;</div>'

    title_attr = f' title="{help_text}"' if help_text else ""
    st.markdown(
        f"""
        <div class="pi-kpi-card {tone_class}"{title_attr}>
            <div class="pi-kpi-label">{label}</div>
            <div class="pi-kpi-value">{value}</div>
            {delta_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def style_plotly_fig(fig, dark_mode: bool = False, height: int = 340):
    """Apply consistent spacing, legend placement, and transparent background."""
    p = get_theme_palette(dark_mode)
    fig.update_layout(
        template=p["plotly_template"],
        height=height,
        margin=dict(l=12, r=12, t=42, b=16),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=p["text"], size=12),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        title_font=dict(size=14, color=p["text"]),
    )
    fig.update_xaxes(showgrid=False, linecolor=p["border"])
    fig.update_yaxes(gridcolor=p["border"], linecolor=p["border"])
    return fig
