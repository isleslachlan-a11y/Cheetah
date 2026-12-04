"""
Global CSS injection and shared UI helpers for the Cheetah brand.
"""

from __future__ import annotations

import streamlit as st

_GLOBAL_CSS = """
<style>
/* ================================================================
   CHEETAH  ·  GLOBAL STYLES
   ================================================================ */

/* ── Typography ───────────────────────────────────────────────── */
.stApp {
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
    font-weight: 300;
    background-color: #FFFFFF;
    color: #1A1A1A;
}
h1, h2, h3, h4, h5, h6 {
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
    font-weight: 300;
    color: #1A1A1A;
}
p, label, .stMarkdown, div[data-testid="stText"] {
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
    font-weight: 300;
}

/* ── Buttons: base ────────────────────────────────────────────── */
.stButton > button {
    border-radius: 4px !important;
    padding: 0.45rem 1.15rem !important;
    font-size: 0.845rem !important;
    font-weight: 400 !important;
    letter-spacing: 0.04em !important;
    line-height: 1.5 !important;
    border: none !important;
    transition: background-color 0.12s ease, color 0.12s ease !important;
}

/* Secondary / default: dark */
.stButton > button[kind="secondary"] {
    background-color: #111111 !important;
    color: #FFFFFF !important;
}
.stButton > button[kind="secondary"]:hover {
    background-color: #32CD32 !important;
    color: #000000 !important;
}

/* Primary: lime */
.stButton > button[kind="primary"] {
    background-color: #32CD32 !important;
    color: #000000 !important;
    font-weight: 500 !important;
}
.stButton > button[kind="primary"]:hover {
    background-color: #2AB82A !important;
    color: #000000 !important;
}

/* Disabled */
.stButton > button:disabled {
    opacity: 0.38 !important;
    cursor: not-allowed !important;
}

/* Download button */
.stDownloadButton > button {
    border-radius: 4px !important;
    padding: 0.45rem 1.15rem !important;
    font-size: 0.845rem !important;
    font-weight: 500 !important;
    letter-spacing: 0.04em !important;
    background-color: #32CD32 !important;
    color: #000000 !important;
    border: none !important;
    transition: background-color 0.12s ease !important;
}
.stDownloadButton > button:hover {
    background-color: #2AB82A !important;
}

/* ── Navigator column: button overrides ───────────────────────── */
div[data-testid="column"]:first-child .stButton > button {
    background: transparent !important;
    color: #444444 !important;
    border: none !important;
    border-left: 3px solid #E0E0E0 !important;
    border-radius: 0 !important;
    text-align: left !important;
    justify-content: flex-start !important;
    padding: 0.58rem 0.75rem 0.58rem 0.9rem !important;
    font-size: 0.83rem !important;
    font-weight: 300 !important;
    letter-spacing: 0.01em !important;
    margin: 2px 0 !important;
    width: 100% !important;
    transition: background-color 0.1s ease, border-color 0.1s ease !important;
}
div[data-testid="column"]:first-child .stButton > button:hover {
    background-color: #EDFCED !important;
    color: #000000 !important;
    border-left-color: #32CD32 !important;
}
div[data-testid="column"]:first-child .stButton > button[kind="primary"] {
    background-color: #EDFCED !important;
    color: #000000 !important;
    border-left: 3px solid #32CD32 !important;
    font-weight: 500 !important;
}
div[data-testid="column"]:first-child .stButton > button[kind="primary"]:hover {
    background-color: #E0FAE0 !important;
}
div[data-testid="column"]:first-child .stButton > button:disabled {
    color: #CCCCCC !important;
    border-left-color: #EBEBEB !important;
    background: transparent !important;
    opacity: 1 !important;
}

/* ── Input fields ─────────────────────────────────────────────── */
.stTextInput input,
.stNumberInput input {
    border-radius: 4px !important;
    border: 1px solid #D5D5D5 !important;
    padding: 0.42rem 0.75rem !important;
    font-size: 0.875rem !important;
    background-color: #FDFDFD !important;
    color: #1A1A1A !important;
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif !important;
    transition: border-color 0.12s ease, box-shadow 0.12s ease !important;
}
.stTextInput input:hover,
.stNumberInput input:hover {
    border-color: #BBBBBB !important;
}
.stTextInput input:focus,
.stNumberInput input:focus {
    border-color: #32CD32 !important;
    box-shadow: 0 0 0 2px rgba(50, 205, 50, 0.18) !important;
    background-color: #FFFFFF !important;
    outline: none !important;
}

/* Input & selectbox labels */
.stTextInput label,
.stNumberInput label,
.stSelectbox label,
.stSlider label,
div[data-testid="stFileUploadDropzone"] label {
    font-size: 0.80rem !important;
    font-weight: 400 !important;
    color: #555555 !important;
    letter-spacing: 0.01em !important;
    margin-bottom: 0.15rem !important;
}

/* ── Selectbox ────────────────────────────────────────────────── */
div[data-baseweb="select"] {
    border-radius: 4px !important;
}
div[data-baseweb="select"] > div {
    border-radius: 4px !important;
    border: 1px solid #D5D5D5 !important;
    background-color: #FDFDFD !important;
    font-size: 0.875rem !important;
    min-height: 2.2rem !important;
    transition: border-color 0.12s ease, box-shadow 0.12s ease !important;
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif !important;
}
div[data-baseweb="select"] > div:hover {
    border-color: #BBBBBB !important;
}
div[data-baseweb="select"] > div:focus-within {
    border-color: #32CD32 !important;
    box-shadow: 0 0 0 2px rgba(50, 205, 50, 0.18) !important;
}

/* Number input step buttons */
div[data-testid="stNumberInput"] button {
    border-color: #D5D5D5 !important;
    color: #777777 !important;
    font-size: 0.75rem !important;
}

/* ── Checkboxes ───────────────────────────────────────────────── */
.stCheckbox {
    margin: 0.1rem 0 !important;
}
.stCheckbox label p {
    font-size: 0.875rem !important;
    font-weight: 300 !important;
    color: #333333 !important;
}

/* ── Sliders ──────────────────────────────────────────────────── */
.stSlider div[data-testid="stTickBarMin"],
.stSlider div[data-testid="stTickBarMax"] {
    font-size: 0.72rem !important;
    color: #888888 !important;
}

/* ── Expanders ────────────────────────────────────────────────── */
details[data-testid="stExpander"] {
    border: 1px solid #E6E6E6 !important;
    border-radius: 6px !important;
    margin-bottom: 0.6rem !important;
    overflow: hidden !important;
}
details[data-testid="stExpander"] > summary {
    padding: 0.65rem 1rem !important;
    font-size: 0.86rem !important;
    font-weight: 400 !important;
    color: #333333 !important;
    background-color: #F9F9F9 !important;
    cursor: pointer !important;
    letter-spacing: 0.01em !important;
    user-select: none !important;
    list-style: none !important;
}
details[data-testid="stExpander"] > summary:hover {
    background-color: #F0FFF0 !important;
    color: #000000 !important;
}
details[data-testid="stExpander"][open] > summary {
    border-bottom: 1px solid #E6E6E6 !important;
}
div[data-testid="stExpanderDetails"] {
    padding: 0.9rem 1rem 0.75rem 1rem !important;
}

/* ── Metrics ──────────────────────────────────────────────────── */
div[data-testid="stMetric"] {
    background-color: #F8F8F8 !important;
    border: 1px solid #E8E8E8 !important;
    border-radius: 5px !important;
    padding: 0.6rem 0.85rem !important;
}
div[data-testid="stMetric"] label {
    font-size: 0.68rem !important;
    font-weight: 400 !important;
    color: #777777 !important;
    text-transform: uppercase !important;
    letter-spacing: 0.08em !important;
    line-height: 1.3 !important;
}
div[data-testid="stMetric"] div[data-testid="stMetricValue"] {
    font-size: 1.05rem !important;
    font-weight: 500 !important;
    color: #1A1A1A !important;
    line-height: 1.4 !important;
}

/* ── Alerts ───────────────────────────────────────────────────── */
div[data-testid="stAlert"] {
    border-radius: 5px !important;
    padding: 0.65rem 1rem !important;
    font-size: 0.875rem !important;
    line-height: 1.5 !important;
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif !important;
}

/* ── Captions ─────────────────────────────────────────────────── */
.stCaption,
div[data-testid="stCaptionContainer"] p {
    font-size: 0.75rem !important;
    color: #888888 !important;
    line-height: 1.5 !important;
}

/* ── DataFrames ───────────────────────────────────────────────── */
.stDataFrame {
    font-size: 0.84rem !important;
    border-radius: 5px !important;
    overflow: hidden !important;
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif !important;
}

/* ── Dividers ─────────────────────────────────────────────────── */
hr {
    border: none !important;
    border-top: 1px solid #EEEEEE !important;
    opacity: 1 !important;
    margin: 0.75rem 0 !important;
}

/* ── Containers with border (st.container(border=True)) ────────── */
div[data-testid="stVerticalBlockBorderWrapper"] {
    border-radius: 6px !important;
    border-color: #E6E6E6 !important;
    padding: 0.85rem 1rem !important;
    background-color: #FAFAFA !important;
}

/* ── Popover ──────────────────────────────────────────────────── */
div[data-testid="stPopover"] > div > button {
    padding: 0.2rem 0.55rem !important;
    font-size: 0.8rem !important;
}

/* ── Layout: navigator column ─────────────────────────────────── */
div[data-testid="column"]:first-child {
    padding-left: 0 !important;
    padding-right: 0 !important;
    background-color: #F5F5F5 !important;
    border-right: 1px solid #E2E2E2 !important;
    min-height: 100vh !important;
}
div[data-testid="column"]:first-child .stCaption {
    text-align: left !important;
    padding-left: 0.5rem !important;
}
div[data-testid="column"]:first-child p {
    text-align: left !important;
}

/* ── Layout: content column ───────────────────────────────────── */
div[data-testid="column"]:nth-child(2) {
    padding-left: 2rem !important;
    padding-right: 1.5rem !important;
    padding-top: 0.5rem !important;
}

/* ── Layout: block container ──────────────────────────────────── */
.block-container {
    padding-top: 0rem !important;
    padding-bottom: 1.5rem !important;
    max-width: 100% !important;
    padding-left: 1.25rem !important;
    padding-right: 1.25rem !important;
    margin-top: 0rem !important;
}
.stApp {
    margin-top: 0rem !important;
}

/* ── Hide Streamlit chrome ────────────────────────────────────── */
header[data-testid="stHeader"],
div[data-testid="stToolbar"],
div[data-testid="stDecoration"],
#MainMenu,
footer,
button[title="View fullscreen"],
section[data-testid="stSidebar"] {
    display: none !important;
}
</style>
"""

_NAV_GROUP_CSS = """
<style>
.nav-group-header {
    font-size: 0.63rem !important;
    font-weight: 600 !important;
    letter-spacing: 0.14em !important;
    color: #999999 !important;
    text-transform: uppercase !important;
    margin: 1.1rem 0 3px 0.9rem !important;
    padding: 0 !important;
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif !important;
}
</style>
"""


def inject_global_styles() -> None:
    """Inject global Cheetah brand CSS. Call once at the top of app.py before any rendering."""
    st.markdown(_GLOBAL_CSS, unsafe_allow_html=True)


def section_header(title: str) -> None:
    """Render a styled section subheader with lime accent underline."""
    st.markdown(
        f'<h3 style="font-size:0.80rem; font-weight:600; color:#333333; '
        f'letter-spacing:0.10em; text-transform:uppercase; '
        f'margin: 1.1rem 0 0.5rem 0; '
        f'padding-bottom:0.3rem; border-bottom: 2px solid #32CD32;">'
        f'{title}</h3>',
        unsafe_allow_html=True,
    )


def content_divider() -> None:
    """Light gray horizontal rule for separating content sections."""
    st.markdown(
        '<hr style="border:none; border-top:1px solid #EEEEEE; '
        'margin: 1.25rem 0 1rem 0;"/>',
        unsafe_allow_html=True,
    )


def _read_field(label: str, value, unit: str = "") -> None:
    """
    Render a single read-only field — small uppercase label above the value.

    value may be a raw float/int/str read directly from session state.
    Floats are formatted with up to 6 significant figures (no trailing zeros).
    Pass unit="" to omit the unit suffix.
    """
    if value is None or value == "":
        display = "—"
    elif isinstance(value, float):
        display = f"{value:.6g}"
    else:
        display = str(value)

    if unit and display != "—":
        display = f"{display} {unit}"

    st.markdown(
        f'<div style="margin-bottom:0.9rem;">'
        f'<div style="font-size:0.68rem; color:#888; text-transform:uppercase; '
        f'letter-spacing:0.08em; font-weight:500; margin-bottom:0.2rem;">'
        f'{label}</div>'
        f'<div style="font-size:0.925rem; color:#1A1A1A; font-weight:300;">'
        f'{display}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def render_edit_save_bar(section: str, on_save) -> None:
    """
    Render the Edit / Save / Cancel button bar for a data tab.

    READ mode: shows Edit button only.
    EDIT mode: shows amber banner + Save and Cancel buttons.
    on_save is called when Save is clicked (before reverting to READ mode).
    """
    from components.state_helpers import is_edit_mode, set_edit_mode

    in_edit = is_edit_mode(section)

    if in_edit:
        st.markdown(
            '<div style="background:#FFFBF0; border-left:3px solid #F5A623; '
            'border-radius:0 4px 4px 0; '
            'padding:0.5rem 0.9rem; margin-bottom:1rem; '
            'font-size:0.80rem; color:#7A5200; line-height:1.4;">'
            '<strong style="font-weight:600;">Edit mode</strong>'
            ' — changes are not saved until you click Save'
            '</div>',
            unsafe_allow_html=True,
        )
        col_save, col_cancel, _ = st.columns([1, 1, 5])
        with col_save:
            if st.button("💾  Save", key=f"save_{section}", type="primary",
                         use_container_width=True):
                on_save()
                set_edit_mode(section, False)
                st.rerun()
        with col_cancel:
            if st.button("✕  Cancel", key=f"cancel_{section}",
                         use_container_width=True):
                from components.state_helpers import load_section_into_state
                load_section_into_state(section)
                set_edit_mode(section, False)
                st.rerun()
        st.markdown('<div style="height:0.5rem;"></div>', unsafe_allow_html=True)
    else:
        col_edit, _ = st.columns([1, 6])
        with col_edit:
            if st.button("✏  Edit", key=f"edit_{section}"):
                # Reload from file so widgets show last-saved values, not
                # stale or zero-corrupted session state.
                from components.state_helpers import load_section_into_state
                load_section_into_state(section)
                set_edit_mode(section, True)
                st.rerun()
        st.markdown('<div style="height:0.5rem;"></div>', unsafe_allow_html=True)
