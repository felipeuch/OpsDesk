from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette


COLORS = {
    "background": "#F4F6F8",
    "surface": "#FFFFFF",
    "surface_alt": "#F8FAFB",
    "border": "#D6DCE2",
    "border_strong": "#BBC4CE",
    "text": "#17212B",
    "muted": "#5D6975",
    "sidebar": "#22272E",
    "sidebar_hover": "#30363D",
    "accent": "#0F766E",
    "accent_hover": "#115E59",
    "accent_soft": "#E7F4F2",
    "success": "#15803D",
    "warning": "#B45309",
    "error": "#B42318",
    "error_soft": "#FEF2F2",
}


APPLICATION_STYLE = f"""
QWidget {{
    color: {COLORS['text']};
    font-family: "Segoe UI";
    font-size: 10pt;
}}
QMainWindow, QWidget#appRoot, QStackedWidget#pageStack {{
    background: {COLORS['background']};
}}
QLabel[muted="true"] {{ color: {COLORS['muted']}; }}
QLabel[role="pageTitle"] {{ font-size: 22pt; font-weight: 700; }}
QLabel[role="sectionTitle"] {{ font-size: 14pt; font-weight: 650; }}

QFrame#sidebar {{ background: {COLORS['sidebar']}; border: none; }}
QFrame#sidebar QLabel {{ color: #FFFFFF; }}
QLabel#brandName {{ font-size: 21pt; font-weight: 700; }}
QLabel#sidebarVersion {{ color: #C9D1D9; font-size: 9pt; }}
QLabel#sidebarAuthor {{ color: #8F9AA6; font-size: 8.5pt; }}
QWidget#appRoot QPushButton[role="navigation"] {{
    color: #E7ECF1;
    background: transparent;
    border: none;
    border-left: 3px solid transparent;
    border-radius: 0;
    padding: 10px 14px;
    text-align: left;
    font-weight: 500;
}}
QWidget#appRoot QPushButton[role="navigation"]:hover {{ background: {COLORS['sidebar_hover']}; }}
QWidget#appRoot QPushButton[role="navigation"]:checked {{
    background: #2C3C3B;
    border-left-color: #5EEAD4;
    color: #FFFFFF;
    font-weight: 650;
}}

QFrame#card, QFrame#automationCard, QFrame#statusCard,
QFrame#statCard, QFrame#historyCard, QFrame#dialogPanel {{
    background: {COLORS['surface']};
    border: 1px solid {COLORS['border']};
    border-radius: 7px;
}}
QFrame#automationCard:hover {{ border-color: {COLORS['border_strong']}; }}
QLabel[role="cardTitle"] {{ font-size: 14pt; font-weight: 650; }}
QLabel[role="statValue"] {{ font-size: 25pt; font-weight: 700; color: {COLORS['accent']}; }}

QWidget#appRoot QPushButton,
QDialog[themed="true"] QPushButton {{
    min-height: 20px;
    padding: 6px 13px;
    background: {COLORS['surface']};
    border: 1px solid {COLORS['border_strong']};
    border-radius: 5px;
    font-weight: 500;
}}
QWidget#appRoot QPushButton:hover,
QDialog[themed="true"] QPushButton:hover {{
    background: #EEF2F4; border-color: #8C99A6;
}}
QWidget#appRoot QPushButton:pressed,
QDialog[themed="true"] QPushButton:pressed {{ background: #E3E8EC; }}
QWidget#appRoot QPushButton:disabled,
QDialog[themed="true"] QPushButton:disabled {{
    color: #98A2AD;
    background: #E9EDF0;
    border-color: #D8DEE4;
}}
QWidget#appRoot QPushButton[role="navigation"]:disabled {{
    color: #697581;
    background: transparent;
    border: none;
    border-left: 3px solid transparent;
}}
QWidget#appRoot QPushButton[role="primary"],
QDialog[themed="true"] QPushButton[role="primary"] {{
    color: #FFFFFF;
    background: {COLORS['accent']};
    border-color: {COLORS['accent']};
    font-weight: 650;
}}
QWidget#appRoot QPushButton[role="primary"]:hover,
QDialog[themed="true"] QPushButton[role="primary"]:hover {{
    background: {COLORS['accent_hover']};
    border-color: {COLORS['accent_hover']};
}}
QWidget#appRoot QPushButton[role="primary"]:disabled,
QDialog[themed="true"] QPushButton[role="primary"]:disabled {{
    color: #EFF3F4;
    background: #AAB8B8;
    border-color: #AAB8B8;
}}
QWidget#appRoot QPushButton[role="destructive"],
QDialog[themed="true"] QPushButton[role="destructive"] {{
    color: {COLORS['error']};
    background: {COLORS['surface']};
    border-color: #E2A9A4;
}}
QWidget#appRoot QPushButton[role="destructive"]:hover,
QDialog[themed="true"] QPushButton[role="destructive"]:hover {{ background: {COLORS['error_soft']}; }}
QWidget#appRoot QPushButton[role="destructive"]:disabled,
QDialog[themed="true"] QPushButton[role="destructive"]:disabled {{
    color: #A8AFB7; background: #EEF1F3; border-color: #D8DEE4;
}}

QLineEdit, QComboBox, QListWidget, QTextEdit {{
    background: {COLORS['surface']};
    border: 1px solid {COLORS['border_strong']};
    border-radius: 5px;
    padding: 6px 8px;
    selection-background-color: {COLORS['accent']};
}}
QLineEdit:focus, QComboBox:focus, QListWidget:focus, QTextEdit:focus {{
    border: 1px solid {COLORS['accent']};
}}
QComboBox::drop-down {{ border: none; width: 24px; }}
QCheckBox {{ spacing: 8px; }}

QTabWidget::pane {{
    background: {COLORS['surface']};
    border: 1px solid {COLORS['border']};
    top: -1px;
}}
QTabBar::tab {{
    background: transparent;
    color: {COLORS['muted']};
    border: none;
    border-bottom: 2px solid transparent;
    padding: 9px 15px;
    font-weight: 550;
}}
QTabBar::tab:hover {{ color: {COLORS['text']}; background: #EDF1F3; }}
QTabBar::tab:selected {{ color: {COLORS['accent']}; border-bottom-color: {COLORS['accent']}; }}

QTableWidget {{
    background: {COLORS['surface']};
    alternate-background-color: {COLORS['surface_alt']};
    border: 1px solid {COLORS['border']};
    border-radius: 4px;
    gridline-color: #E9EDF0;
    selection-background-color: #D8EEEA;
    selection-color: {COLORS['text']};
}}
QHeaderView::section {{
    background: #EDF1F3;
    color: #34404C;
    border: none;
    border-right: 1px solid #DCE2E7;
    border-bottom: 1px solid {COLORS['border']};
    padding: 8px;
    font-weight: 650;
}}
QTableCornerButton::section {{ background: #EDF1F3; border: none; }}

QScrollBar:vertical {{ background: transparent; width: 11px; margin: 1px; }}
QScrollBar::handle:vertical {{ background: #B8C1C9; min-height: 30px; border-radius: 5px; }}
QScrollBar::handle:vertical:hover {{ background: #909CA7; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 1px; }}
QScrollBar::handle:horizontal {{ background: #B8C1C9; min-width: 30px; border-radius: 5px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

QFrame#excelDropZone {{
    background: {COLORS['surface_alt']};
    border: 2px dashed {COLORS['border_strong']};
    border-radius: 6px;
}}
QFrame#excelDropZone[dragActive="true"] {{
    background: {COLORS['accent_soft']};
    border-color: {COLORS['accent']};
}}
QFrame#excelDropZone QLabel {{ border: none; background: transparent; }}
QFrame#excelDropZone QLabel#dropTitle {{ font-size: 11pt; font-weight: 650; }}
QFrame#excelDropZone QLabel#dropDetail {{ color: {COLORS['muted']}; }}

QDialog[themed="true"] {{ background: {COLORS['background']}; }}
QDialog QLabel[role="dialogTitle"] {{ font-size: 17pt; font-weight: 700; }}
QDialog QLabel[role="privacy"] {{ color: {COLORS['muted']}; }}
QDialog[themed="true"] QDialogButtonBox QPushButton {{ min-width: 86px; }}
QProgressBar {{
    border: 1px solid {COLORS['border']}; border-radius: 5px;
    background: #E6EAED; text-align: center;
}}
QProgressBar::chunk {{ background: {COLORS['accent']}; border-radius: 4px; }}
QToolTip {{
    color: #FFFFFF; background: #2C333A;
    border: 1px solid #48515A; padding: 5px;
}}
"""


def build_light_palette():
    """Paleta clara explícita para que Windows no imponga la oscura."""
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: COLORS["background"],
        QPalette.ColorRole.WindowText: COLORS["text"],
        QPalette.ColorRole.Base: COLORS["surface"],
        QPalette.ColorRole.AlternateBase: COLORS["surface_alt"],
        QPalette.ColorRole.Text: COLORS["text"],
        QPalette.ColorRole.Button: COLORS["surface"],
        QPalette.ColorRole.ButtonText: COLORS["text"],
        QPalette.ColorRole.BrightText: "#FFFFFF",
        QPalette.ColorRole.PlaceholderText: COLORS["muted"],
        QPalette.ColorRole.Highlight: COLORS["accent"],
        QPalette.ColorRole.HighlightedText: "#FFFFFF",
        QPalette.ColorRole.ToolTipBase: "#2C333A",
        QPalette.ColorRole.ToolTipText: "#FFFFFF",
        QPalette.ColorRole.Link: COLORS["accent"],
        QPalette.ColorRole.LinkVisited: COLORS["accent_hover"],
        QPalette.ColorRole.Light: "#FFFFFF",
        QPalette.ColorRole.Midlight: "#EEF2F4",
        QPalette.ColorRole.Mid: COLORS["border_strong"],
        QPalette.ColorRole.Dark: "#8C99A6",
        QPalette.ColorRole.Shadow: "#5D6975",
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))

    disabled = QColor("#98A2AD")
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, disabled)
    return palette


def apply_theme(app):
    # OpsDesk solo tiene tema claro. En Windows 11 con modo oscuro, Qt
    # adopta la paleta oscura del sistema y los textos oscuros del QSS
    # quedan sobre fondos oscuros (QMessageBox, áreas con scroll, etc.).
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):  # Qt >= 6.8
        hints.setColorScheme(Qt.ColorScheme.Light)
    app.setPalette(build_light_palette())
    app.setStyleSheet(APPLICATION_STYLE)


def set_button_role(button, role):
    button.setProperty("role", role)
    button.style().unpolish(button)
    button.style().polish(button)
