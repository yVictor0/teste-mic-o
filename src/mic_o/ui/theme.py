"""Tema moderno que segue o claro/escuro do sistema (cores derivadas da paleta do Qt)."""
from __future__ import annotations

from PySide6.QtGui import QColor, QPalette

ACCENT_MIC = "#22c55e"
ACCENT_PLAY = "#3b82f6"
DANGER = "#ef4444"
WARN_BG = "#7f1d1d"


def is_dark(pal: QPalette) -> bool:
    return pal.color(QPalette.ColorRole.Window).lightness() < 128


def _rgba(c: QColor, a: float) -> str:
    return f"rgba({c.red()},{c.green()},{c.blue()},{a})"


def tokens(pal: QPalette) -> dict:
    win = pal.color(QPalette.ColorRole.Window)
    text = pal.color(QPalette.ColorRole.WindowText)
    dark = is_dark(pal)
    card = win.lighter(118) if dark else QColor("#ffffff")
    return {
        "dark": dark,
        "bg": win.name(),
        "card": card.name(),
        "border": _rgba(text, 0.14),
        "hover": _rgba(text, 0.07),
        "text": text.name(),
        "muted": _rgba(text, 0.62),
        "track": _rgba(text, 0.10),
        "input": win.darker(112).name() if dark else win.darker(103).name(),
    }


def build_stylesheet(pal: QPalette) -> str:
    t = tokens(pal)
    return f"""
QMainWindow, QWidget#root {{ background: {t['bg']}; }}

QFrame#card {{
    background: {t['card']};
    border: 1px solid {t['border']};
    border-radius: 16px;
}}
QLabel {{ background: transparent; }}
QLabel#appTitle {{ font-size: 22px; font-weight: 700; }}
QLabel#cardTitle {{ font-size: 13px; font-weight: 600; color: {t['muted']}; }}
QLabel#status {{ font-size: 20px; font-weight: 700; }}
QLabel#muted {{ color: {t['muted']}; }}
QLabel#big {{ font-size: 22px; font-weight: 700; }}

QPushButton {{
    border: 1px solid {t['border']};
    background: {t['card']};
    border-radius: 11px;
    padding: 10px 16px;
    font-weight: 600;
}}
QPushButton:hover {{ background: {t['hover']}; }}
QPushButton:pressed {{ background: {t['border']}; }}
QPushButton:disabled {{ color: {t['muted']}; background: transparent; }}
QPushButton[kind="mic"] {{ background: {ACCENT_MIC}; border-color: {ACCENT_MIC}; color: white; }}
QPushButton[kind="mic"]:hover {{ background: #16a34a; }}
QPushButton[kind="play"] {{ background: {ACCENT_PLAY}; border-color: {ACCENT_PLAY}; color: white; }}
QPushButton[kind="play"]:hover {{ background: #2563eb; }}
QPushButton[kind="mic"]:disabled, QPushButton[kind="play"]:disabled {{
    background: {t['track']}; border-color: {t['border']}; color: {t['muted']}; }}
QPushButton[kind="danger"] {{ color: {DANGER}; }}
QPushButton[kind="danger"]:disabled {{ color: {t['muted']}; }}
QPushButton[kind="flat"] {{ border: none; background: transparent; color: {t['muted']}; padding: 6px 8px; }}
QPushButton[kind="flat"]:hover {{ color: {t['text']}; }}

QComboBox, QLineEdit {{
    background: {t['input']};
    border: 1px solid {t['border']};
    border-radius: 10px;
    padding: 9px 12px;
    selection-background-color: {ACCENT_MIC};
}}
QComboBox:focus, QLineEdit:focus {{ border-color: {ACCENT_MIC}; }}
QComboBox::drop-down {{ border: none; width: 28px; }}

QTabWidget::pane {{ border: none; top: 8px; }}
QTabBar {{ qproperty-drawBase: 0; background: transparent; }}
QTabBar::tab {{
    background: transparent; color: {t['muted']};
    padding: 8px 18px; margin-right: 6px; border-radius: 17px; font-weight: 600;
    border: 1px solid transparent;
}}
QTabBar::tab:hover {{ color: {t['text']}; }}
QTabBar::tab:selected {{ background: {t['card']}; color: {t['text']}; border: 1px solid {t['border']}; }}

QPlainTextEdit, QTextBrowser {{
    background: {t['card']};
    border: 1px solid {t['border']};
    border-radius: 12px;
    padding: 8px;
}}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t['border']}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}

QLabel#banner {{
    background: {WARN_BG}; color: white; padding: 10px 14px; border-radius: 12px;
}}
"""
