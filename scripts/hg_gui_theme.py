"""Windows-oriented Qt Widgets theme and the small set of interface glyphs."""

from dataclasses import dataclass
from html import escape
import sys

if __package__:
    from . import hg_motion as motion
else:
    import hg_motion as motion

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QSize
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPen, QPixmap, QTextLayout, QTextOption,
)
from PySide6.QtWidgets import QComboBox, QLabel, QSizePolicy, QStyle, QStyleOptionComboBox, QWidget


@dataclass(frozen=True)
class Theme:
    dark: bool
    window: str
    panel: str
    field: str
    text: str
    muted: str
    disabled: str
    outline: str
    frame: str
    hover: str
    pressed: str
    accent: str
    accent_hover: str
    accent_pressed: str
    on_accent: str
    tint: str
    on_tint: str
    focus: str
    error: str
    error_bg: str
    success: str
    success_bg: str
    track: str


    @property
    def aqua(self):
        if self not in (LIGHT, DARK):
            return self.accent
        return "#00DFE1" if self.dark else "#00C5C7"


LIGHT = Theme(
    False, "#FCFCFC", "#F5F5F5", "#FFFFFF", "#0B0B0B", "#636363", "#858585",
    "#DEDEDE", "#EDEDED", "#EEEEEE", "#E5E5E5", "#171717", "#303030", "#0B0B0B",
    "#FAFAFA", "#E7E7E7", "#171717", "#007778", "#B22229", "#FDE9E9",
    "#007843", "#DFF7EC", "#E4E4E4",
)
DARK = Theme(
    True, "#151515", "#1C1C1C", "#212121", "#F2F2F2", "#A1A1A1", "#868686",
    "#333333", "#272727", "#292929", "#353535", "#F5F5F5", "#E1E1E1", "#CCCCCC",
    "#151515", "#343434", "#F5F5F5", "#00DFE1", "#FF8185", "#381E20",
    "#47DA96", "#143226", "#343434",
)


def ui_font():
    font = QFont()
    if sys.platform == "win32":
        installed = set(QFontDatabase.families())
        font.setFamilies([
            name for name in ("Segoe UI Variable", "Segoe UI Variable Text", "Segoe UI",
                              "Microsoft YaHei UI", "Microsoft YaHei")
            if name in installed
        ])
    font.setPixelSize(14)
    return font


def _windows_contrast_theme():
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class HighContrast(ctypes.Structure):
        _fields_ = [("size", wintypes.UINT), ("flags", wintypes.DWORD), ("scheme", wintypes.LPWSTR)]

    settings = HighContrast(ctypes.sizeof(HighContrast), 0, None)
    user32 = ctypes.windll.user32
    if not user32.SystemParametersInfoW(0x0042, settings.size, ctypes.byref(settings), 0):
        return None
    if not settings.flags & 1:
        return None

    def system_color(role):
        color = user32.GetSysColor(role)
        return QColor(color & 255, (color >> 8) & 255, (color >> 16) & 255)

    background = system_color(5)
    field = background.name()
    text = system_color(8).name()
    selection, selected_text = system_color(13).name(), system_color(14).name()
    return Theme(
        dark=background.lightness() < 128, window=field, panel=field, field=field, text=text,
        muted=text, disabled=system_color(17).name(), outline=text, frame=text,
        hover=field, pressed=field, accent=selection, accent_hover=selection,
        accent_pressed=selection, on_accent=selected_text, tint=field, on_tint=text,
        focus=text, error=text, error_bg=field, success=text, success_bg=field, track=field,
    )


def theme_for(preference, style_hints, system_palette):
    contrast = _windows_contrast_theme()
    if contrast:
        return contrast
    if preference == "light":
        return LIGHT
    if preference == "dark":
        return DARK
    if hasattr(style_hints, "colorScheme"):
        scheme = style_hints.colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return DARK
        if scheme == Qt.ColorScheme.Light:
            return LIGHT
    return DARK if system_palette.color(QPalette.ColorRole.Window).lightness() < 128 else LIGHT


def set_caption_theme(window, dark):
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        value = wintypes.BOOL(dark)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(int(window.winId())), 20, ctypes.byref(value), ctypes.sizeof(value)
        )


def apply_theme(window, theme):
    palette = QPalette()
    colors = {
        "Window": theme.window, "WindowText": theme.text, "Base": theme.field,
        "AlternateBase": theme.panel, "Text": theme.text, "Button": theme.field,
        "ButtonText": theme.text, "Mid": theme.outline, "Highlight": theme.accent,
        "HighlightedText": theme.on_accent, "PlaceholderText": theme.muted,
        "ToolTipBase": theme.field, "ToolTipText": theme.text, "Link": theme.on_tint,
    }
    for role, color in colors.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    for role in ("WindowText", "Text", "ButtonText", "PlaceholderText"):
        palette.setColor(QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, role), QColor(theme.disabled))
    window.setPalette(palette)

    t = theme
    window.setStyleSheet(f"""
        QWidget#shell, QWidget#workspace, QWidget#stage {{ background: {t.window}; }}
        QWidget#rail {{ background: {t.panel}; border-right: 1px solid {t.frame}; }}
        QScrollArea {{ border: none; background: transparent; }}
        QScrollArea#scroll {{ background: {t.window}; }}
        QWidget#composer {{ background: {t.field}; border: 1px solid {t.outline}; border-radius: 16px; }}
        QWidget#composer[focused="true"] {{ border-color: {t.focus}; }}
        QWidget#composer[invalid="true"] {{ border-color: {t.error}; }}
        QWidget#toast {{ background: {t.accent}; border-radius: 18px; }}
        QWidget#toast QLabel {{ color: {t.on_accent}; }}
        QWidget#dialogPanel {{ background: {t.window}; border-radius: 16px; }}
        QFrame[rule="true"] {{ background: {t.frame}; border: 0; }}
        QLabel {{ color: {t.text}; background: transparent; }}
        QLabel[muted="true"] {{ color: {t.muted}; }}
        QLabel[phaseTone="error"], QLabel[inlineError="true"] {{ color: {t.error}; }}
        QLabel[phaseTone="success"] {{ color: {t.success}; }}
        QLabel[notice="true"] {{ background: {t.error_bg}; color: {t.error}; border-radius: 10px; padding: 10px; }}
        QLineEdit, QPlainTextEdit {{
            background: {t.field}; color: {t.text}; border: 1px solid {t.outline};
            border-radius: 16px; padding: 6px 15px;
            placeholder-text-color: {t.muted};
            selection-background-color: {t.accent}; selection-color: {t.on_accent};
        }}
        QLineEdit {{ border-radius: 22px; }}
        QLineEdit:hover:enabled {{ border-color: {t.muted}; }}
        QLineEdit:focus, QPlainTextEdit:focus {{ border: 2px solid {t.focus}; padding: 5px 14px; }}
        QLineEdit[invalid="true"] {{ border-color: {t.error}; }}
        QLineEdit:disabled {{ background: {t.panel}; color: {t.disabled}; border-color: {t.frame}; }}
        QPlainTextEdit#shareInput {{ border: none; background: transparent; padding: 2px; }}
        QPlainTextEdit#logs {{ background: {t.panel}; }}
        QComboBox QAbstractItemView {{
            background: {t.field}; color: {t.text}; border: 1px solid {t.outline}; padding: 4px;
            selection-background-color: {t.tint}; selection-color: {t.text}; outline: 0;
        }}
        QComboBox QAbstractItemView::item {{ min-height: 36px; padding: 0 8px; }}
        QToolButton {{ color: {t.muted}; border: 1px solid transparent; border-radius: 16px; padding: 6px 10px; }}
        QToolButton:hover {{ background: {t.hover}; }}
        QToolButton:focus {{ border-color: {t.focus}; }}
        QProgressBar {{ background: {t.track}; border: none; border-radius: 4px; }}
        QProgressBar::chunk {{ background: {t.accent}; border-radius: 4px; }}
        QScrollBar:vertical {{ background: transparent; border: 0; width: 12px; margin: 0; }}
        QScrollBar::handle:vertical {{ background: {t.outline}; min-height: 28px; margin: 2px; border-radius: 4px; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        QToolTip {{ background: {t.field}; color: {t.text}; border: 1px solid {t.outline}; padding: 4px; }}
    """)


def _glyph(painter, name, x, y, size, color):
    painter.save()
    painter.translate(x, y)
    painter.scale(size / 24, size / 24)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(color), 1.65, Qt.PenStyle.SolidLine,
                       Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))

    def lines(*points):
        for start, end in zip(points, points[1:]):
            painter.drawLine(QPointF(*start), QPointF(*end))

    if name == "plus":
        lines((5,12),(19,12))
        lines((12,5),(12,19))
    elif name == "close":
        lines((6,6),(18,18))
        lines((18,6),(6,18))
    elif name == "rank":
        lines((4,19),(4,11),(9,11),(9,5),(15,5),(15,14),(20,14),(20,19),(4,19))
        lines((9,11),(9,19))
        lines((15,14),(15,19))
    elif name == "refresh":
        painter.drawArc(QRectF(4,4,16,16), 50*16, 290*16)
        lines((13,6),(18,6),(18,1))
    elif name == "menu":
        painter.drawRoundedRect(QRectF(3,4,18,16),3,3)
        lines((9,4),(9,20))
    elif name == "paste":
        painter.drawRoundedRect(QRectF(5,5,14,16),2,2)
        painter.drawRoundedRect(QRectF(9,3,6,4),1,1)
        lines((9,12),(15,12))
        lines((9,16),(13,16))
    elif name == "copy":
        painter.drawRoundedRect(QRectF(8,8,13,13),3,3)
        lines((5,16),(3,16),(3,3),(16,3),(16,5))
    elif name == "folder":
        lines((3,6),(3,19),(21,19),(21,8),(12,8),(10,5),(3,5),(3,6))
    elif name == "play":
        lines((7,4),(19,12),(7,20),(7,4))
    elif name in ("clock", "system", "dark", "light"):
        painter.drawEllipse(QRectF(4,4,16,16))
        if name == "clock":
            lines((12,7),(12,12),(16,14))
        elif name in ("system","dark"):
            painter.setBrush(QColor(color))
            painter.drawPie(QRectF(4,4,16,16),90*16,180*16)
        else:
            for _ in range(8):
                lines((12,0),(12,1))
                painter.translate(12,12)
                painter.rotate(45)
                painter.translate(-12,-12)
    elif name == "arrow":
        lines((4,12),(20,12))
        lines((14,6),(20,12),(14,18))
    elif name == "download":
        lines((12, 3), (12, 14))
        lines((8, 10), (12, 14), (16, 10))
        lines((4, 15), (4, 20), (20, 20), (20, 15))
    elif name == "link":
        lines((10, 8), (13, 5), (17, 5), (19, 7), (19, 11), (16, 14))
        lines((8, 10), (5, 13), (5, 17), (7, 19), (11, 19), (14, 16))
        lines((9, 15), (15, 9))
    elif name == "pause":
        lines((9, 5), (9, 19))
        lines((15, 5), (15, 19))
    elif name == "merge":
        lines((4, 6), (8, 6), (13, 12), (20, 12))
        lines((4, 18), (8, 18), (13, 12))
        lines((17, 9), (20, 12), (17, 15))
    elif name in ("check", "verify"):
        if name == "verify":
            lines((12, 3), (19, 6), (19, 12), (17, 17), (12, 21),
                  (7, 17), (5, 12), (5, 6), (12, 3))
            lines((9, 12), (11, 14), (15, 10))
        else:
            lines((5, 12), (10, 17), (19, 7))
    elif name in ("alert", "stop"):
        painter.drawEllipse(QRectF(3.5, 3.5, 17, 17))
        if name == "alert":
            lines((12, 8), (12, 12.5))
            painter.drawPoint(QPointF(12, 16))
        else:
            lines((9, 9), (15, 9), (15, 15), (9, 15), (9, 9))
    elif name == "up":
        lines((6, 15), (12, 9), (18, 15))
    elif name == "down":
        lines((6, 9), (12, 15), (18, 9))
    painter.restore()


def disclosure_icon(expanded, theme):
    icon = QIcon()
    for scale in (1, 2, 3):
        pixmap = QPixmap(16 * scale, 16 * scale)
        pixmap.setDevicePixelRatio(scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        _glyph(painter, "up" if expanded else "down", 0, 0, 16, theme.text)
        painter.end()
        icon.addPixmap(pixmap)
    return icon


class ElidedLabel(QLabel):
    """Keep long status text from displacing controls; expose the unabridged text."""

    def __init__(self, lines):
        super().__init__()
        self._lines = lines
        self._full_text = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def set_full_text(self, text):
        if text != self._full_text:
            self._full_text = text
            self.setAccessibleName(text)
            self._refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._refresh()

    def _refresh(self):
        text = " ".join(self._full_text.split())
        width = self.contentsRect().width()
        if not text or width <= 0:
            self.clear()
            self.setToolTip("")
            return
        metrics = self.fontMetrics()
        visible = []
        truncated = False
        if self._lines > 1:
            layout = QTextLayout(text, self.font())
            option = QTextOption()
            option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
            layout.setTextOption(option)
            # QTextLine offsets are UTF-16 code units, not Python code points.
            units = text.encode("utf-16-le", errors="replace")
            end = 0
            layout.beginLayout()
            for _ in range(self._lines - 1):
                line = layout.createLine()
                if not line.isValid():
                    break
                line.setLineWidth(width)
                start = line.textStart() * 2
                end = start + line.textLength() * 2
                visible.append(units[start:end].decode("utf-16-le").strip())
            layout.endLayout()
            text = units[end:].decode("utf-16-le").lstrip()
        if text:
            last = metrics.elidedText(text, Qt.TextElideMode.ElideRight, width)
            visible.append(last)
            truncated = last != text
        rendered = "\n".join(visible)
        if rendered != self.text():
            self.setText(rendered)
        tooltip = self._full_text if truncated else ""
        if "<" in tooltip:
            tooltip = "<p>" + escape(tooltip).replace("\n", "<br>") + "</p>"
        self.setToolTip(tooltip)


class GlyphTile(QWidget):
    """Decorative glyph with an adjacent textual label for its meaning."""

    def __init__(self, size, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._appearance = ("download", LIGHT.accent, LIGHT.on_accent)

    def set_appearance(self, name, background, foreground):
        appearance = (name, background, foreground)
        if appearance != self._appearance:
            self._appearance = appearance
            self.update()

    def paintEvent(self, event):
        name, background, foreground = self._appearance
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(background))
        painter.drawRoundedRect(QRectF(self.rect()), 10, 10)
        size = 24 if self.width() >= 48 else 22
        inset = (self.width() - size) / 2
        _glyph(painter, name, inset, inset, size, foreground)


class ComboBox(QComboBox):
    """Standard combo interaction and popup with a themed field and disclosure glyph."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.theme = LIGHT
        self.swap = 1.
        self.currentIndexChanged.connect(self._swap)
        self.setFixedHeight(44)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def _swap(self):
        self.swap = 0.
        motion.animate(self,"swap",1.,motion.SWAP)

    def showPopup(self):
        super().showPopup()
        pop = self.view().window()
        if pop is not self.window() and pop.isVisible():
            self._popup = pop
            pop.setWindowOpacity(0.)
            pop.reveal = 0.
            pop.motion_changed = lambda k, v: pop.setWindowOpacity(min(1., max(0., v)))
            motion.animate(pop, "reveal", 1., motion.MORPH)

    def sizeHint(self):
        width = max((self.fontMetrics().horizontalAdvance(self.itemText(i))
                     for i in range(self.count())), default=0)
        return QSize(width + 58, 44)

    def minimumSizeHint(self):
        hint = self.sizeHint()
        hint.setWidth(min(hint.width(), 94))
        return hint

    def paintEvent(self, event):
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        t = self.theme
        flags = QStyle.StateFlag
        enabled, focused = self.isEnabled(), self.hasFocus()
        fill = t.panel
        stroke = t.frame
        if enabled:
            fill, stroke = t.field, t.outline
            if option.state & flags.State_Sunken:
                fill = t.pressed
            elif option.state & flags.State_MouseOver:
                fill, stroke = t.hover, t.muted
            if focused:
                stroke = t.focus
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        thickness = 2 if focused else 1
        inset = thickness / 2
        painter.setPen(QPen(QColor(stroke), thickness))
        painter.setBrush(QColor(fill))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(inset, inset, -inset, -inset), 22, 22)
        color = t.text if enabled else t.disabled
        painter.translate(0,5*(1-self.swap))
        painter.setPen(QColor(color))
        left = 16
        if self.objectName() == "themeChoice":
            _glyph(painter, self.currentData() or "system", 14, 13, 18, color)
            left = 42
        text_rect = QRect(left, 0, max(0, self.width() - left - 30), self.height())
        text = self.fontMetrics().elidedText(self.currentText(), Qt.TextElideMode.ElideRight, text_rect.width())
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        _glyph(painter, "down", self.width() - 27, (self.height() - 16) / 2, 16, color)
