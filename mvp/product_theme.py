"""Presentation tokens shared by the STT 14 product and its Plotly figures."""
from pathlib import Path

import streamlit as st


DARK = dict(background="#0B1220", surface="#131D2B", elevated="#1A2636", border="#263447",
            text="#E8EEF5", muted="#94A3B8", accent="#60A5FA", button="#2563EB",
            up="#2DD4A3", down="#F87171", mixed="#FBBF24", sideways="#94A3B8", violet="#B9A1FA")
LIGHT = dict(background="#F3F6FA", surface="#FFFFFF", elevated="#EDF2F7", border="#DCE3EC",
             text="#172033", muted="#53657B", accent="#2563EB", button="#2563EB",
             up="#087F5B", down="#C93642", mixed="#986600", sideways="#64748B", violet="#7553BD")
ROOT = Path(__file__).resolve().parent


def palette():
    return LIGHT if st.session_state.get("product_theme") == "Light" else DARK


def render(column):
    mode = column.segmented_control("Giao diện", ("Dark", "Light"), default="Dark", required=True,
                                        format_func={"Dark": "☾ Tối", "Light": "☀ Sáng"}.get,
                                        key="product_theme", label_visibility="collapsed")
    tokens = ";".join(f"--p-{name}:{color}" for name, color in palette().items())
    st.html(f"<style>:root{{{tokens}}}</style>")
    st.html(ROOT / "product.css")
    template = (ROOT / "theme_bridge.html").read_text(encoding="utf-8")
    st.html(template.replace("__MODE__", mode), unsafe_allow_javascript=True)

