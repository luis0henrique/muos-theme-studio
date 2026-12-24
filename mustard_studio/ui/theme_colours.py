"""Colour tokens for the editor's own interface (never used for the MustardOS preview).

One accent per theme plus a few semantic colours. Widgets ask for a token by
name instead of hard-coding colours, and the stylesheet in ``style.py`` is
generated from the same table, so the interface themes stay consistent.
"""
from __future__ import annotations

from PySide6.QtGui import QColor

DARK_BLUE = {
    "window": "#2b2d31", "base": "#1e1f22", "alt_base": "#25272b", "button": "#33363b", "border": "#3d4046",
    "border_strong": "#4a4e55", "text": "#dcdfe4", "text_dim": "#a3a8b0", "muted": "#7d828b",
    "disabled": "#62666e", "hover": "#383b41", "pressed": "#2e3135", "header_bg": "#26282c",
    "accent": "#6b8fb5", "accent_hover": "#7fa0c2", "accent_sel": "#34495f", "accent_sel_hover": "#3c536b",
    "accent_text": "#9db8d6", "on_accent": "#ffffff",
    "success": "#7bae7f", "warning": "#d7a75a", "error": "#d46a6a", "readonly": "#c8a24a",
    "info": "#8fb3d9", "highlight_row": "#6b8fb53c", "object_row": "#7bae7f30", "tooltip": "#3a3d42",
}
# The start screen's colours: near-black, its card grey, and mustard. Warnings are orange and read-only is violet
# here, because their usual amber would look like the accent.
DARK_MUOS = DARK_BLUE | {
    "window": "#26282c", "alt_base": "#222327", "header_bg": "#1e1f22",
    "accent": "#e0a53a", "accent_hover": "#ecb550", "accent_sel": "#4d3e22", "accent_sel_hover": "#5a4928",
    "accent_text": "#e6b45a", "on_accent": "#1e1f22",
    "warning": "#ee8a50", "error": "#e06a70", "readonly": "#b3a1d6", "highlight_row": "#e0a53a30",
}
LIGHT = {
    "window": "#eef0f3", "base": "#ffffff", "alt_base": "#f5f6f8", "button": "#e4e7eb", "border": "#c9cdd3",
    "border_strong": "#aeb3ba", "text": "#1f2328", "text_dim": "#4d535b", "muted": "#6e747c",
    "disabled": "#a2a7ae", "hover": "#e0e5ec", "pressed": "#d3d9e1", "header_bg": "#e3e6ea",
    "accent": "#3f6e9c", "accent_hover": "#4d7dab", "accent_sel": "#cfdced", "accent_sel_hover": "#c1d2e8",
    "accent_text": "#2f5a85", "on_accent": "#ffffff",
    "success": "#3d7f45", "warning": "#9a6a12", "error": "#b03a3a", "readonly": "#8a6a10",
    "info": "#2f6aa8", "highlight_row": "#3f6e9c33", "object_row": "#3d7f4526", "tooltip": "#ffffff",
}

TABLES = {"dark_muos": DARK_MUOS, "dark_blue": DARK_BLUE, "light": LIGHT}
_theme = "dark_muos"


def set_theme(name: str) -> None:
    """``name`` is a key of TABLES."""
    global _theme
    _theme = name


def mode() -> str:
    """"light" or "dark", whichever theme is in use."""
    return "light" if _theme == "light" else "dark"


def table() -> dict[str, str]:
    return TABLES[_theme]


def hex(name: str) -> str:  # noqa: A001 - short, reads well at call sites
    v = table()[name]
    return v[:7]


def colour(name: str) -> QColor:
    v = table()[name]
    c = QColor(v[:7])
    if len(v) == 9:
        c.setAlpha(int(v[7:9], 16))
    return c


def set_tone(widget, tone: str) -> None:
    """Semantic text colour through the stylesheet (follows a switch of the interface theme)."""
    if widget.property("tone") == tone:
        return
    widget.setProperty("tone", tone)
    st = widget.style()
    st.unpolish(widget)
    st.polish(widget)
