"""Windows-first desktop entry point. Run with python scripts/hg_gui.py."""

from dataclasses import dataclass
import math
import re
import sys
import time
from pathlib import Path

try:
    from PySide6 import QtGui, QtWidgets
    from PySide6.QtCore import (
        QDir, QEvent, QObject, QSettings, QSize, QStandardPaths, Qt, QTimer, QUrl, Signal, Slot,
    )
    from PySide6.QtGui import QDesktopServices, QFont, QShortcut, QTextOption
    from PySide6.QtWidgets import (
        QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
        QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
        QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
    )
except ImportError as exc:
    if __name__ != "__main__":
        raise ImportError("红果视频下载器需要 PySide6。请运行 python -m pip install PySide6。") from exc
    message = "无法加载 PySide6。请在启动此程序的 Python 环境中运行 python -m pip install PySide6。"
    if sys.stderr is not None:
        try:
            print(message, file=sys.stderr)
        except UnicodeEncodeError:
            print("PySide6 is required. Run python -m pip install PySide6.", file=sys.stderr)
    elif sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "红果视频下载器", 0x10)
    raise SystemExit(1) from None

if __package__:
    from .hg_rank_ui import RankPage
    from .hg_details import DetailPage
    from . import hg_gui_theme as appearance, hg_widgets as widgets, hg_motion as motion
else:
    import hg_gui_theme as appearance
    from hg_rank_ui import RankPage
    from hg_details import DetailPage
    import hg_widgets as widgets
    import hg_motion as motion


APP_NAME = "红果视频下载器"
APP_ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
APP_ICON = APP_ROOT / "assets" / "app-icon.ico"
PHASES = {
    "idle": ("等待解析", "link", ""),
    "resolving": ("正在解析", "link", ""),
    "ready": ("可以开始下载", "check", ""),
    "queued": ("等待下载", "download", ""),
    "downloading": ("正在下载", "download", ""),
    "pausing": ("正在暂停", "pause", ""),
    "paused": ("已暂停", "pause", ""),
    "merging": ("正在合并", "merge", ""),
    "verifying": ("正在体检", "verify", ""),
    "cancelling": ("正在取消", "stop", ""),
    "succeeded": ("下载完成", "check", "success"),
    "resolve_failed": ("解析失败", "alert", "error"),
    "download_failed": ("下载失败", "alert", "error"),
    "resolve_cancelled": ("已取消解析", "stop", ""),
    "download_cancelled": ("已取消下载", "stop", ""),
}
PHASE_DETAILS = {
    "idle": "解析链接后，下载进度和结果会显示在这里。",
    "resolving": "正在确认剧集信息。",
    "downloading": "正在准备分集。",
    "ready": "确认集数和保存位置后，即可开始下载。",
    "pausing": "当前小批分集完成后暂停，不再分发新批次。",
    "paused": "继续时会跳过已确认的分集。",
    "merging": "所选分集已下完，正在合并为带章节的 MP4。",
    "verifying": "正在检查成片，核验通过后才会写入保存目录。",
    "succeeded": "成片已通过体检，可以播放。",
    "resolve_cancelled": "可重新解析当前链接。",
    "download_cancelled": "重试时可使用已保存的分集。",
}
STEPS = {
    "downloading": "1 / 3 · 下载分集",
    "pausing": "1 / 3 · 下载分集",
    "paused": "1 / 3 · 下载分集",
    "merging": "2 / 3 · 合并视频",
    "verifying": "3 / 3 · 体检成片",
}
SHARE_HELP = "粘贴一条红果链接或分享文案，按 Ctrl+Enter 解析。"
CONTROLS = {
    "resolving", "queued", "downloading", "pausing", "paused", "merging", "verifying", "cancelling",
}
PROGRESS_PHASES = {"downloading", "pausing", "paused", "cancelling"}
RETRIES = {
    "resolve_failed": ("重试解析", "resolve"),
    "resolve_cancelled": ("重新解析", "resolve"),
    "download_failed": ("重试下载", "download"),
    "download_cancelled": ("重新下载", "download"),
}

# Redact before any event text reaches an error label, log, tooltip, or clipboard.
_ANSI = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\|$)|\x1b\[[0-?]*[ -/]*[@-~]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f؜‎‏‪-‮⁦-⁩]")
_URL = re.compile(
    r"(?i)(?:(?<![a-z0-9+.-])[a-z][a-z0-9+.-]*:(?://|\\/\\/)|www\."
    r"|//(?:[\w-]+\.)+[a-z]{2,}(?::\d+)?[/#?])"
    r"[^\s<>\"'，。；）】》]*"
)
_HEADERS = re.compile(
    r"(?im)((?<![a-z0-9_])(?:authorization|proxy-authorization|cookie|set-cookie)[\"']?[ \t]*:)"
    r"[^\n]*(?:\n[ \t]+[^\n]*)*"
)
_SECRET = re.compile(
    r"(?ix)(?<![a-z0-9_])(spade_a|encrypt[_-]?(?:did|uid)|device[_-]?id|install[_-]?id|user[_-]?id|"
    r"session[_-]?id|did|uid|sid|iid|drm[_-]?key|decryption[_-]?key|content[_-]?key|"
    r"api[_-]?key|access[_-]?token|refresh[_-]?token|token|password|secret|key|kid|sig|signature|"
    r"x[_-](?:bogus|gorgon|argus|ladon)|mstoken|a[_-]?bogus)"
    r"(?:[\"']?\s*[=:]\s*|[\"']?\s+(?=[\"']|[\w+/=-]{8,}))(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s,;，；}\]]+)"
)
_RAW_SECRET = re.compile(r"(?i)[0-9a-f]{32,}|(?<![a-z0-9_])eyJ[\w-]+\.[\w-]+\.[\w-]+")


def sanitize_message(value):
    text = _CONTROL.sub("", _ANSI.sub("", str(value or ""))).replace("\r\n", "\n").replace("\r", "\n")
    text = _URL.sub("[链接已隐藏]", text)
    text = _HEADERS.sub(r"\1 [已隐藏]", text)
    text = _SECRET.sub(r"\1=[已隐藏]", text)
    text = _RAW_SECRET.sub("[已隐藏]", text).strip()
    return text[:2000] + ("…" if len(text) > 2000 else "")


def _size(value):
    if value is None:
        return "—"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024


def _duration(seconds):
    if seconds is None or not math.isfinite(seconds) or seconds < 0:
        return "—"
    minutes, remainder = divmod(math.ceil(seconds), 60)
    if minutes >= 60:
        hours, minutes = divmod(minutes, 60)
        return f"{hours} 小时 {minutes} 分"
    if minutes:
        return f"{minutes} 分 {remainder:02} 秒"
    return f"{remainder} 秒"


def _label(text="", *, muted=False, wrap=False, lines=None, size=None, weight=None):
    label = QLabel(text) if lines is None else appearance.ElidedLabel(lines)
    label.setTextFormat(Qt.TextFormat.PlainText)
    if muted:
        label.setProperty("muted", True)
    if wrap:
        label.setWordWrap(True)
        policy = label.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
        label.setSizePolicy(policy)
    if size is not None or weight is not None:
        font = appearance.ui_font()
        if size is not None:
            font.setPixelSize(round(size * 4 / 3))
        if weight is not None:
            font.setWeight(weight)
        label.setFont(font)
    return label


def _button(text, *, primary=False, icon=""):
    return widgets.Button(text, primary=primary, icon=icon)


def _property(widget, name, value):
    if widget.property(name) != value:
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()


def _rule():
    rule = QFrame()
    rule.setProperty("rule", True)
    rule.setFixedHeight(1)
    return rule


def _label_field(name, widget):
    label = _label(name, weight=QFont.Weight.DemiBold)
    label.setProperty("optionLabel", True)
    label.setBuddy(widget)
    widget.setAccessibleName(name)
    return label


def _download_api():
    # The CLI and its workers use sibling imports and also run as standalone scripts.
    scripts = str(Path(__file__).resolve().parent)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import hg_download

    return hg_download


def _default_service(emit):
    return _download_api().DownloadService(emit)


class _EventBridge(QObject):
    event_received = Signal(dict)


class MainWindow(QMainWindow):
    status_changed = Signal()
    theme_changed = Signal()
    closed = Signal()

    def __init__(self, service_factory=None, *, embedded=False):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QtGui.QIcon(str(APP_ICON)))
        self.setFont(appearance.ui_font())
        self.embedded = embedded
        if not embedded:
            self.setMinimumSize(390, 370)
        self.resize(1000, 680)

        self._phase = "idle"
        self._detail = PHASE_DETAILS["idle"]
        self._operation = None
        self._series = None
        self._progress = None
        self._short_episodes = set()
        self._output = None
        self._control_pending = False
        self._retry_in_settings = False
        self._close_after_task = False
        self._folder_dialog = None
        self._wide = None
        self._task_first = None
        self._theme = None
        self._cancel_prompt = None
        self._settings = QSettings("hongguo-export", "hongguo-export")
        self._bridge = _EventBridge(self)
        self._bridge.event_received.connect(self._receive, Qt.ConnectionType.QueuedConnection)
        factory = service_factory if service_factory is not None else _default_service
        self._service = factory(self._bridge.event_received.emit)

        self._build()
        self._theme_choice.setCurrentIndex(max(0, self._theme_choice.findData(self._settings.value("theme", "system"))))
        self._theme_choice.currentIndexChanged.connect(self._choose_theme)
        app = QApplication.instance()
        if hasattr(app.styleHints(), "colorSchemeChanged"):
            app.styleHints().colorSchemeChanged.connect(self._color_scheme_changed)
        app.installEventFilter(self)
        self._apply_theme()
        self._render()
        self._source.setFocus()

    def _build(self):
        shell = QWidget()
        shell.setObjectName("shell")
        self.setCentralWidget(shell)
        shell_layout = QVBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        self._header = QHBoxLayout()
        self._header.setContentsMargins(20,10,20,10)
        self._brand = QLabel()
        self._brand.setPixmap(self.windowIcon().pixmap(QSize(32,32),self.devicePixelRatioF()))
        self._header.addWidget(self._brand)
        self._header.addWidget(_label(APP_NAME, size=13, weight=QFont.DemiBold))
        self._header.addStretch()
        self._theme_choice = appearance.ComboBox()
        self._theme_choice.setObjectName("themeChoice")
        self._theme_choice.setAccessibleName("界面主题")
        for label, mode in (("随系统", "system"), ("浅色", "light"), ("深色", "dark")):
            self._theme_choice.addItem(label, mode)
        self._header.addWidget(self._theme_choice)
        head = QWidget()
        head.setLayout(self._header)
        head.setVisible(not self.embedded)
        shell_layout.addWidget(head)

        self._scroll = QScrollArea()
        self._scroll.setObjectName("scroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        shell_layout.addWidget(self._scroll, 1)
        workspace = QWidget()
        workspace.setObjectName("workspace")
        self._scroll.setWidget(workspace)
        frame = QHBoxLayout(workspace)
        frame.setContentsMargins(0,0,0,0)
        frame.setAlignment(Qt.AlignHCenter)
        self._column = QWidget()
        self._column.setMaximumWidth(824)
        self._column.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
        frame.addWidget(self._column,1)
        self._panes = QVBoxLayout(self._column)
        self._panes.setSpacing(0)
        self._setup = self._build_setup()
        self._task = self._build_task()
        self._panes.addStretch(1)
        self._panes.addWidget(self._setup)
        self._panes.addWidget(self._task)
        self._panes.addStretch(2)
        self._reflow()

        for key in ("Ctrl+Return", "Ctrl+Enter"):
            shortcut = QShortcut(key, self._source)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(self._resolve_link)
        source_shortcut = QShortcut("Ctrl+L", self)
        source_shortcut.activated.connect(lambda: self._focus_field(self._episodes if self._composer.isHidden() else self._source))

    def _build_setup(self):
        setup = QWidget()
        layout = QVBoxLayout(setup)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(0)
        self._intro = QWidget()
        intro = QVBoxLayout(self._intro)
        intro.setContentsMargins(0,0,0,24)
        intro.setSpacing(8)
        intro.addWidget(widgets.FilmMark(),0,Qt.AlignHCenter)
        intro.addWidget(_label("新建下载",size=21,weight=QFont.DemiBold),0,Qt.AlignHCenter)
        help_text = _label("粘贴红果分享链接或完整文案，解析后选择集数与画质。",muted=True,wrap=True)
        help_text.setAlignment(Qt.AlignCenter)
        intro.addWidget(help_text)
        layout.addWidget(self._intro)
        self._composer = QWidget()
        self._composer.setObjectName("composer")
        box = QVBoxLayout(self._composer)
        box.setContentsMargins(16,14,16,12)
        box.setSpacing(8)
        self._source = QPlainTextEdit()
        self._source.setObjectName("shareInput")
        self._source.setTabChangesFocus(True)
        self._source.setPlaceholderText("在这里粘贴分享链接或文案")
        self._source.setToolTip(SHARE_HELP)
        self._source.setAccessibleName("分享链接")
        self._source.setAccessibleDescription(SHARE_HELP)
        self._source.textChanged.connect(self._source_changed)
        box.addWidget(self._source)
        self._source_error = self._field_error_label()
        box.addWidget(self._source_error)
        source_actions = QHBoxLayout()
        source_actions.setSpacing(8)
        self._paste = _button("粘贴",icon="paste")
        self._paste.setProperty("quiet",True)
        self._paste.setAccessibleName("粘贴分享链接或文案")
        self._paste.clicked.connect(self._paste_source)
        self._resolve = _button("解析链接", primary=True,icon="arrow")
        self._resolve.setToolTip("Ctrl+Enter 解析链接")
        self._resolve.clicked.connect(self._resolve_link)
        self._hint = _label("Ctrl + Enter", muted=True, size=9)
        source_actions.addWidget(self._paste)
        source_actions.addStretch()
        source_actions.addWidget(self._hint)
        source_actions.addWidget(self._resolve)
        box.addLayout(source_actions)
        layout.addWidget(self._composer)
        self._download_settings = self._build_download_settings()
        self._settings_fx = QtWidgets.QGraphicsOpacityEffect(self._download_settings)
        self._settings_fx.setOpacity(1.)
        self._download_settings.setGraphicsEffect(self._settings_fx)
        self._download_settings.alpha = 1.
        self._download_settings.motion_changed = lambda key,v: self._settings_fx.setOpacity(min(1.,max(0.,v)))
        layout.addWidget(self._download_settings)
        return setup

    def _build_download_settings(self):
        settings = QWidget()
        layout = QVBoxLayout(settings)
        layout.setContentsMargins(0, 18, 0, 0)
        layout.setSpacing(0)
        layout.addSpacing(6)
        self._confirmation = QWidget()
        confirmation = QVBoxLayout(self._confirmation)
        confirmation.setContentsMargins(0, 0, 0, 14)
        confirmation.setSpacing(3)
        self._confirmed_title = _label(lines=1, size=15, weight=QFont.Weight.DemiBold)
        self._confirmed_count = _label(muted=True)
        title_row = QHBoxLayout()
        title_row.addWidget(self._confirmed_title, 1)
        self._details = widgets.Button("详情与选季", small=True)
        self._details.setVisible(self.embedded)
        title_row.addWidget(self._details)
        confirmation.addLayout(title_row)
        confirmation.addWidget(self._confirmed_count)
        layout.addWidget(self._confirmation)

        self._episodes = QLineEdit()
        self._episodes.setObjectName("episodeInput")
        self._episodes.setFixedHeight(44)
        self._episodes.setPlaceholderText("全集（留空）")
        self._episodes.setToolTip("留空下载全集。指定集数时可填 3 或 1-5,8。")
        self._episodes.setAccessibleDescription(self._episodes.toolTip())
        self._episode_error = self._field_error_label()
        self._episodes.textChanged.connect(lambda: self._clear_field_error(self._episodes, self._episode_error))
        self._quality = appearance.ComboBox()
        self._quality.setObjectName("qualityChoice")
        for label, value in (("最高可用", "best"), ("1080p", "1080p"), ("720p", "720p"),
                             ("540p", "540p"), ("480p", "480p"), ("360p", "360p"), ("最低可用", "worst")):
            self._quality.addItem(label, value)
        self._episode_label = _label_field("集数", self._episodes)
        self._quality_label = _label_field("画质", self._quality)
        options = QGridLayout()
        options.setHorizontalSpacing(12)
        options.setVerticalSpacing(6)
        options.addWidget(self._episode_label, 0, 0)
        options.addWidget(self._quality_label, 0, 1)
        options.addWidget(self._episodes, 1, 0)
        options.addWidget(self._quality, 1, 1)
        options.setColumnStretch(0, 1)
        options.setColumnStretch(1, 1)
        layout.addLayout(options)
        layout.addWidget(self._episode_error)
        layout.addSpacing(14)

        self._directory = QLineEdit()
        self._directory.setObjectName("directoryInput")
        self._directory.setFixedHeight(44)
        default_directory = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        self._directory.setText(QDir.toNativeSeparators(default_directory or str(Path.home())))
        self._directory.setCursorPosition(0)
        self._directory_error = self._field_error_label()
        self._directory.textChanged.connect(lambda: self._clear_field_error(self._directory, self._directory_error))
        self._directory_label = _label_field("保存到", self._directory)
        layout.addWidget(self._directory_label)
        layout.addSpacing(6)
        directory_row = QHBoxLayout()
        directory_row.setSpacing(8)
        directory_row.addWidget(self._directory, 1)
        self._browse = _button("浏览",icon="folder")
        self._browse.setAccessibleName("浏览保存文件夹")
        self._browse.clicked.connect(self._choose_directory)
        directory_row.addWidget(self._browse)
        layout.addLayout(directory_row)
        layout.addWidget(self._directory_error)
        self._start_row = QWidget()
        start_row = QHBoxLayout(self._start_row)
        start_row.setContentsMargins(0, 16, 0, 0)
        self._start = _button("开始下载", primary=True,icon="download")
        self._start.setFixedWidth(192)
        self._start.setObjectName("downloadButton")
        self._start.clicked.connect(self._download_series)
        start_row.addStretch()
        start_row.addWidget(self._start)
        layout.addWidget(self._start_row)
        return settings

    @staticmethod
    def _field_error_label():
        error = _label(wrap=True)
        error.setContentsMargins(0, 5, 0, 0)
        error.setProperty("inlineError", True)
        error.hide()
        return error

    def _build_task(self):
        task = QWidget()
        task.setObjectName("taskPanel")
        task.setAccessibleName("当前任务")
        layout = QVBoxLayout(task)
        self._task_layout = layout
        layout.setSpacing(8)
        self._pill = widgets.ProgressPill()
        self._pill.hide()
        state_row = QHBoxLayout()
        state_row.setSpacing(12)
        self._phase_glyph = appearance.GlyphTile(48)
        state_row.addWidget(self._phase_glyph, 0, Qt.AlignmentFlag.AlignTop)
        state_text = QVBoxLayout()
        state_text.setSpacing(3)
        self._phase_label = _label(size=18, weight=QFont.Weight.DemiBold)
        self._phase_label.setObjectName("taskStatus")
        self._series_title = _label(lines=1, size=12, weight=QFont.Weight.DemiBold)
        self._series_count = _label(muted=True)
        state_text.addWidget(self._phase_label)
        state_text.addWidget(self._series_title)
        state_text.addWidget(self._series_count)
        state_row.addLayout(state_text, 1)
        state_row.addWidget(self._pill,0,Qt.AlignVCenter)
        layout.addLayout(state_row)
        layout.addSpacing(10)
        self._detail_label = _label(muted=True, lines=2)
        self._detail_label.setObjectName("taskDetail")
        layout.addWidget(self._detail_label)

        self._task_error = _label(wrap=True)
        self._task_error.setProperty("notice", True)
        self._task_error.hide()
        layout.addWidget(self._task_error)
        self._build_progress(layout)
        self._actions = QWidget()
        action_row = QHBoxLayout(self._actions)
        action_row.setContentsMargins(0, 12, 0, 0)
        action_row.setSpacing(8)
        self._pause = _button("继续下载")
        self._pause.setObjectName("pauseButton")
        self._pause.clicked.connect(self._pause_or_resume)
        self._cancel = _button("正在取消…")
        self._cancel.setObjectName("cancelButton")
        self._cancel.clicked.connect(self._confirm_cancel)
        self._retry = _button("重试", primary=True)
        self._retry.clicked.connect(self._retry_task)
        self._edit = _button("修改设置")
        self._edit.setProperty("quiet", True)
        self._edit.clicked.connect(self._edit_task)
        self._open_file = _button("打开视频", primary=True)
        self._open_file.clicked.connect(lambda: self._open_output(folder=False))
        self._open_folder = _button("打开文件夹")
        self._open_folder.clicked.connect(lambda: self._open_output(folder=True))
        self._new = _button("新建下载")
        self._new.setProperty("quiet", True)
        self._new.clicked.connect(self._new_download)
        for button in (self._pause, self._cancel, self._retry, self._edit,
                       self._open_file, self._open_folder, self._new):
            action_row.addWidget(button)
        action_row.addStretch()
        layout.addWidget(self._actions)

        self._result = QWidget()
        result = QHBoxLayout(self._result)
        result.setContentsMargins(0, 10, 0, 0)
        self._result_path = QLineEdit()
        self._result_path.setReadOnly(True)
        self._result_path.setAccessibleName("成片路径")
        self._result_path.setFixedHeight(44)
        result.addWidget(self._result_path,1)
        self._copy_path = widgets.Button(icon="copy",small=True)
        self._copy_path.setAccessibleName("复制成片路径")
        self._copy_path.setToolTip("复制成片路径")
        self._copy_path.clicked.connect(self._copy_output)
        result.addWidget(self._copy_path)
        layout.addWidget(self._result)

        self._log_section = QWidget()
        log_layout = QVBoxLayout(self._log_section)
        log_layout.setContentsMargins(0, 19, 0, 0)
        log_layout.setSpacing(6)
        log_layout.addWidget(_rule())
        self._log_toggle = QToolButton()
        self._log_toggle.setObjectName("logToggle")
        self._log_toggle.setCheckable(True)
        self._log_toggle.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._log_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._log_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._log_toggle.toggled.connect(self._toggle_logs)
        log_layout.addWidget(self._log_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self._log_content = widgets.Disclosure()
        log_content_layout = QVBoxLayout(self._log_content)
        log_content_layout.setContentsMargins(0, 0, 0, 0)
        log_content_layout.setSpacing(7)
        self._logs = QPlainTextEdit()
        self._logs.setObjectName("logs")
        self._logs.setReadOnly(True)
        self._logs.setTabChangesFocus(True)
        self._logs.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
        # Keep the initial catalogue diagnostics through long seasons and retries.
        self._logs.setMaximumBlockCount(5000)
        self._logs.setAccessibleName("任务日志")
        self._logs.setFixedHeight(self.fontMetrics().lineSpacing() * 9 + 20)
        log_content_layout.addWidget(self._logs)
        self._copy_logs = widgets.Button("复制日志", icon="copy", small=True)
        self._copy_logs.clicked.connect(self._copy_log_text)
        log_content_layout.addWidget(self._copy_logs, 0, Qt.AlignmentFlag.AlignLeft)
        log_layout.addWidget(self._log_content)
        self._log_content.hide()
        self._log_section.hide()
        layout.addWidget(self._log_section)
        return task

    def _build_progress(self, layout):
        self._progress_block = QWidget()
        progress_layout = QVBoxLayout(self._progress_block)
        progress_layout.setContentsMargins(0, 17, 0, 0)
        progress_layout.setSpacing(7)
        progress_row = QHBoxLayout()
        self._percentage = widgets.Number()
        self._percentage.setMinimumWidth(self._percentage.fontMetrics().horizontalAdvance("100%") + 5)
        self._completed = _label(muted=True)
        self._completed.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        progress_row.addWidget(self._percentage)
        progress_row.addWidget(self._completed, 1)
        progress_layout.addLayout(progress_row)
        self._bar = widgets.Meter()
        self._bar.setFixedHeight(8)
        self._bar.setRange(0, 1000)
        self._bar.setTextVisible(False)
        self._bar.setAccessibleName("所选分集的完成进度")
        progress_layout.addWidget(self._bar)
        progress_layout.addSpacing(8)

        metrics = QGridLayout()
        metrics.setHorizontalSpacing(12)
        metrics.setVerticalSpacing(3)
        self._metric_values = {}
        for index, (key, name) in enumerate((("downloaded", "已下载"), ("estimated_total", "预计总大小"),
                                             ("speed", "近期下载速度"), ("eta", "预计剩余"))):
            row, column = divmod(index, 2)
            label = _label(name, muted=True)
            value = _label(size=11, weight=QFont.Weight.DemiBold)
            value.setAccessibleName(name)
            if key == "speed":
                tooltip = "按近期完成分集的体积和用时计算，不是网卡实时流量。"
                label.setToolTip(tooltip)
                value.setToolTip(tooltip)
                value.setAccessibleDescription(tooltip)
            metrics.addWidget(label, row * 3, column)
            metrics.addWidget(value, row * 3 + 1, column)
            metrics.setColumnStretch(column, 1)
            self._metric_values[key] = value
        metrics.setRowMinimumHeight(2, 7)
        progress_layout.addLayout(metrics)
        layout.addWidget(self._progress_block)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "_task"):
            was_wide = self._wide
            self._reflow()
            if was_wide and not self._wide and self._task_first:
                self._reveal_task()

    def showEvent(self, event):
        super().showEvent(event)
        appearance.set_caption_theme(self.window(), self._theme.dark)

    def _reflow(self):
        self._wide = self.width() >= 790
        self._task_first = self._phase not in ("idle", "ready")
        retry = RETRIES.get(self._phase)
        show_setup = (not self._task_first or self._operation == "resolve"
                      or (retry and (retry[1] == "resolve" or self._retry_in_settings)))
        self._setup.setVisible(bool(show_setup))
        self._task.setVisible(self._task_first)
        self._intro.setVisible(self._phase == "idle")
        self._source.setFixedHeight(80 if self._phase == "idle" else 44)
        self._hint.setVisible(self.width() >= 520 and self._phase == "idle")
        self._render_submit_actions(self._wide)
        pad = 32 if self.width() >= 640 else 16
        self._panes.setContentsMargins(pad,pad,pad,pad)
        self._task_layout.setContentsMargins(0,16 if show_setup else 0,0,0)
        self._task_layout.removeWidget(self._actions)
        self._task_layout.insertWidget(self._task_layout.indexOf(self._progress_block) +
                                       int(self._wide),self._actions)
        self._pill.setVisible(self._phase in ("downloading","pausing","paused","merging","verifying","succeeded")
                              and self.width() >= 620)

    def _reveal_task(self):
        phase = self._phase

        def reveal():
            focus = QApplication.focusWidget()
            if self._task_first and self._phase == phase and focus not in (
                self._theme_choice, self._log_toggle, self._logs, self._copy_logs,
            ):
                self._scroll.verticalScrollBar().setValue(0)

        QTimer.singleShot(0, self, reveal)

    def _focus_field(self, widget, *, trailing=None):
        if widget.isHidden() or not widget.isVisibleTo(self) or not widget.isEnabled():
            return
        widget.setFocus()

        def reveal():
            if widget.hasFocus() and widget.isVisible():
                self._scroll.ensureWidgetVisible(widget, 0, 10)
                if trailing is not None and trailing.isVisible():
                    self._scroll.ensureWidgetVisible(trailing, 0, 10)

        QTimer.singleShot(0, self, reveal)

    def eventFilter(self, watched, event):
        if watched is self._source and event.type() in (QEvent.FocusIn,QEvent.FocusOut):
            _property(self._composer, "focused", event.type() == QEvent.FocusIn)
        if watched is self and event.type() in (QEvent.Type.ThemeChange, QEvent.Type.ApplicationPaletteChange):
            QTimer.singleShot(0, self._apply_theme)
        return super().eventFilter(watched, event)

    def _choose_theme(self):
        self._settings.setValue("theme", self._theme_choice.currentData())
        self._apply_theme()

    def _color_scheme_changed(self, _scheme):
        self._apply_theme()

    def _apply_theme(self):
        app = QApplication.instance()
        theme = appearance.theme_for(self._theme_choice.currentData(), app.styleHints(), app.palette())
        if theme == self._theme:
            return
        self._theme = theme
        appearance.apply_theme(self, theme)
        for combo in (self._theme_choice, self._quality):
            combo.theme = theme
            combo.update()
        self._pause.setFixedWidth(max(120, self._pause.fontMetrics().horizontalAdvance("继续下载") + 56))
        self._update_phase_glyph()
        self._update_log_toggle()
        if self.isVisible():
            appearance.set_caption_theme(self.window(), theme.dark)
        self.theme_changed.emit()

    def _choose_directory(self):
        if self._operation or self._folder_dialog is not None:
            return
        dialog = QFileDialog(self, "选择保存文件夹", self._directory.text().strip())
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        dialog.setOption(QFileDialog.Option.ShowDirsOnly)
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptOpen)
        dialog.fileSelected.connect(self._directory_selected)
        dialog.finished.connect(self._directory_closed)
        self._folder_dialog = dialog
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.show()

    def _directory_selected(self, directory):
        self._directory.setText(QDir.toNativeSeparators(directory))
        self._directory.setCursorPosition(0)

    def _directory_closed(self, _result):
        self._folder_dialog.deleteLater()
        self._folder_dialog = None

    def _paste_source(self):
        if self._operation is not None:
            return
        text = QApplication.clipboard().text().strip()
        if not text:
            self._show_field_error(self._source, self._source_error, "剪贴板没有文本，请先复制红果分享链接或文案。")
            return
        if text != self._source.toPlainText():
            self._source.selectAll()
            self._source.insertPlainText(text)
        self._clear_field_error(self._source, self._source_error)
        self._focus_field(self._source)

    def _source_changed(self):
        self._clear_field_error(self._source, self._source_error)
        if self._operation is None and self._phase != "idle":
            self._clear_field_error(self._episodes, self._episode_error)
            self._series = self._progress = self._output = None
            self._reset_logs()
            self._clear_task_error()
            self._set_phase("idle")
        self._render()

    def _new_download(self):
        if self._phase != "succeeded" or self._operation is not None:
            return
        if self.embedded:
            self.window().add_task()
            return
        self._episodes.clear()
        self._clear_field_error(self._directory, self._directory_error)
        self._source.clear()
        self._focus_field(self._source)

    @staticmethod
    def _clear_field_error(field, label):
        label.clear()
        label.hide()
        _property(field, "invalid", False)
        if field.objectName() == "shareInput":
            _property(field.parentWidget(), "invalid", False)
        field.setAccessibleDescription(field.toolTip())

    def _show_field_error(self, field, label, message):
        text = sanitize_message(message) or "请检查输入后重试。"
        label.setText(text)
        label.show()
        _property(field, "invalid", True)
        if field.objectName() == "shareInput":
            _property(self._composer,"invalid",True)
        field.setAccessibleDescription("\n".join(filter(None, (field.toolTip(), text))))
        self._focus_field(field, trailing=label)
        self._announce(label, text)

    def _clear_task_error(self):
        self._task_error.clear()
        self._task_error.hide()

    def _show_error(self, label, message):
        label.setText(sanitize_message(message) or "操作失败，请重试。")
        label.show()
        self._append_log(label.text())
        self._announce(label, label.text())

    def ready_from_rank(self, series):
        self._series = dict(series)
        self._composer.hide()
        self._finish("ready", "已核验榜单剧集，请确认画质、集数和保存目录。")
        self._episodes.setFocus()

    def _resolve_link(self):
        if self._composer.isHidden():
            return
        if self._operation is not None or self._service.busy:
            return
        text = self._source.toPlainText().strip()
        if not text:
            self._show_field_error(self._source, self._source_error, "请先粘贴红果分享链接或文案。")
            return
        self._begin("resolve", "resolving", self._service.resolve, text)

    def _download_series(self):
        if (self._operation is not None or self._service.busy or self._series is None
                or self._phase == "succeeded"):
            return
        episodes = self._episodes.text().strip()
        try:
            _download_api().episode_numbers(episodes, self._series["count"])
        except ValueError as exc:
            self._show_field_error(self._episodes, self._episode_error, exc)
            return
        directory = self._directory.text().strip()
        if not directory:
            self._show_field_error(self._directory, self._directory_error, "请选择保存文件夹。")
            return
        self._begin("download", "downloading", self._service.download, dict(self._series),
                    episodes, self._quality.currentData(), directory)

    def _begin(self, operation, phase, action, *args):
        self._clear_task_error()
        try:
            action(*args)
        except ValueError as exc:
            if operation == "resolve":
                self._show_field_error(self._source, self._source_error, exc)
            else:
                self._show_error(self._task_error, exc)
                QTimer.singleShot(0, lambda: self._scroll.ensureWidgetVisible(self._task_error, 0, 10))
            return

        focused = QApplication.focusWidget()
        self._clear_field_error(self._source, self._source_error)
        self._operation = operation
        self._short_episodes.clear()
        if operation == "resolve":
            self._series = None
        self._progress = self._output = None
        self._control_pending = False
        self._retry_in_settings = False
        self._reset_logs()
        if operation == "download":
            scope = self._episodes.text().strip() or "整季"
            self._append_log(f"【提交】《{self._series['title']}》 · {self._quality.currentText()} · {scope}")
        self._set_phase(phase)
        self._render()
        if (focused in (self._start, self._retry, self._resolve, self._paste)
                or (not self._wide and focused is self._source)):
            target = self._pause if operation == "download" else self._cancel
            target.setFocus()
        self._reveal_task()

    def _edit_task(self):
        retry = RETRIES.get(self._phase)
        if retry is None:
            return
        if retry[1] == "resolve":
            self._focus_field(self._source)
        else:
            self._retry_in_settings = True
            self._reflow()
            self._focus_field(self._directory, trailing=self._start)

    def _render_submit_actions(self, wide):
        retry = RETRIES.get(self._phase)
        form_retry = self._retry_in_settings and retry is not None and retry[1] == "download"
        show_start = self._phase == "ready" or form_retry
        self._start.setText(retry[0] if form_retry else "开始下载")
        self._start.setVisible(show_start)
        self._start_row.setVisible(show_start)
        self._retry.setVisible(retry is not None and not form_retry)

    def _retry_task(self):
        retry = RETRIES.get(self._phase)
        if retry is not None:
            if retry[1] == "resolve":
                self._resolve_link()
            else:
                self._download_series()

    def _pause_or_resume(self):
        if self._control_pending or self._operation != "download":
            return
        action = {"downloading": self._service.pause, "paused": self._service.resume}.get(self._phase)
        if action is None:
            return
        self._clear_task_error()
        try:
            action()
        except ValueError as exc:
            self._show_error(self._task_error, exc)
            return
        self._control_pending = True
        self._render_control_transition()

    def _render_control_transition(self):
        task_focused = QApplication.focusWidget() in (self._pause, self._cancel)
        if task_focused:
            # Disabling a focused button otherwise advances the tab chain to an unrelated control.
            self._phase_label.setFocus()
        self._render()

    def _request_cancel(self):
        if self._operation is None or self._phase == "cancelling":
            return
        self._clear_task_error()
        try:
            self._service.cancel()
        except ValueError as exc:
            if self._service.busy:
                self._close_after_task = False
                self._show_error(self._task_error, exc)
            return
        self._set_phase("cancelling", self._cancelling_detail())
        self._render_control_transition()

    def _cancelling_detail(self):
        if self._operation == "resolve":
            return "正在停止解析，请稍候。"
        return "正在停止任务，已确认的分集会保留。"

    @Slot(dict)
    def _receive(self, event):
        if self._operation is None:
            return
        kind = event.get("type")
        message = sanitize_message(event.get("message"))
        if kind == "state":
            phase = event.get("state")
            if phase in CONTROLS and (self._phase != "cancelling" or phase == "cancelling"):
                focused = QApplication.focusWidget()
                self._control_pending = False
                if phase == "cancelling":
                    message = self._cancelling_detail()
                detail = PHASE_DETAILS[phase] if phase in ("pausing", "paused") else message
                self._set_phase(phase, detail)
                self._append_log(message)
                self._render()
                if focused is self._phase_label and phase in ("paused", "downloading"):
                    self._pause.setFocus()
                elif focused in (self._pause, self._phase_label) and phase in ("merging", "verifying"):
                    self._cancel.setFocus()
        elif kind == "catalog" and self._operation == "download":
            self._series["count"] = event["count"]
            self._series.pop("directory_count", None)
            self._append_log(message)
            self._render()
        elif kind == "progress" and self._operation == "download":
            self._progress = event
            if self._phase in PROGRESS_PHASES:
                self._render_progress()
        elif kind in ("log", "warning", "retry"):
            self._append_log(message)
            if kind == "warning":
                self._short_episodes.add(event["episode"])
            if kind in ("warning", "retry") and self._phase == "downloading":
                self._detail_label.set_full_text(message)
                self._announce(self._detail_label, message)
        elif kind == "resolved" and self._operation == "resolve":
            self._series = dict(event["series"])
            self._finish("ready", "")
            self._append_log(message)
        elif kind == "finished":
            outcome = event.get("outcome")
            if outcome == "success" and self._operation == "download":
                self._output = event.get("path")
                if self._short_episodes:
                    numbers = sorted(self._short_episodes)
                    sample = "、".join(map(str, numbers[:6])) + (" 等" if len(numbers) > 6 else "")
                    message = f"体检通过。第 {sample} 集较短且无参考时长，请留意。"
                self._finish("succeeded", message)
            elif outcome in ("failed", "cancelled"):
                phase = f"{self._operation}_{outcome}"
                if phase == "resolve_cancelled":
                    message = PHASE_DETAILS[phase]
                self._finish(phase, message)

    def _finish(self, phase, message):
        focused = QApplication.focusWidget()
        restore_focus = focused in (None, self._pause, self._cancel, self._phase_label,
                                    self._source, self._resolve, self._paste)
        self._operation = None
        self._control_pending = False
        if self._cancel_prompt is not None:
            self._cancel_prompt.reject()
        self._set_phase(phase, message)
        self._append_log(message)
        self._render()
        if phase.endswith("_failed") and message:
            self._announce(self._detail_label, message)
        if self._close_after_task:
            QTimer.singleShot(0, self.close)
            return
        if restore_focus:
            if phase == "ready":
                self._focus_field(self._episodes if self._episodes.text().strip() else self._start)
            else:
                target = self._retry if phase in RETRIES else self._open_file
                self._focus_field(target)
        self._reveal_task()

    def _set_phase(self, phase, message=""):
        changed = self._phase != phase
        self._phase = phase
        self._detail = message or PHASE_DETAILS.get(phase, "任务未完成，请查看日志后重试。")
        if changed:
            self._announce(self._phase_label, PHASES[phase][0])
            self.status_changed.emit()

    @staticmethod
    def _announce(widget, text):
        announcement = getattr(QtGui, "QAccessibleAnnouncementEvent", None)
        if announcement is not None and QtGui.QAccessible.isActive():
            QtGui.QAccessible.updateAccessibility(announcement(widget, text))

    def _render(self):
        phase = self._phase
        active = self._operation is not None
        has_series = self._series is not None
        retry = RETRIES.get(phase)
        self._source.setReadOnly(active)
        self._paste.setEnabled(not active)
        self._resolve.setVisible(not has_series and retry is None)
        self._resolve.setEnabled(not active)
        self._resolve.set_busy(phase == "resolving")
        self._download_settings.setVisible(has_series and phase != "succeeded")
        if phase == "ready" and self._confirmation.isHidden():
            self._download_settings.alpha = 0.
            motion.animate(self._download_settings,"alpha",1.,motion.LAYOUT)
        self._download_settings.setEnabled(not active)
        self._confirmation.setVisible(phase == "ready")

        text, _, tone = PHASES[phase]
        self._phase_label.setText(text)
        _property(self._phase_label, "phaseTone", tone)
        self._update_phase_glyph()
        title = ""
        count = ""
        if has_series:
            title = _CONTROL.sub("", _ANSI.sub("", self._series["title"])).strip() or "剧集"
            count = f"全剧共 {self._series['count']} 集"
        show_title = has_series and phase != "ready"
        self._confirmed_title.set_full_text(title)
        self._confirmed_count.setText(count)
        self._series_title.set_full_text(title)
        self._series_title.setVisible(show_title)
        stage = STEPS.get(phase, count if show_title else "")
        if self._progress and phase in ("merging", "verifying", "succeeded"):
            stage += f" · 已完成 {self._progress['done']} 集"
        self._series_count.setText(stage)
        self._series_count.setVisible(bool(stage))
        self._detail_label.set_full_text(self._detail)
        _property(self._detail_label, "phaseTone", tone if tone == "error" else "")

        success = phase == "succeeded"
        path = QDir.toNativeSeparators(self._output) if success and self._output else ""
        changed_path = path != self._result_path.text()
        if changed_path:
            self._result_path.setText(path)
            self._result_path.setToolTip(path)
        self._result.setVisible(bool(path))
        if changed_path and path:
            # Reveal the start after the line edit has its final width.
            QTimer.singleShot(0, self._reset_path_cursor)
        self._render_progress()
        pausing = phase == "pausing" or (phase == "downloading" and self._control_pending)
        resuming = phase == "paused" and self._control_pending
        show_pause = phase in ("downloading", "pausing", "paused")
        self._pause.change("暂停中…" if pausing else "继续中…" if resuming else
                           "继续下载" if phase == "paused" else "暂停","play" if phase == "paused" else "pause")
        self._pause.setEnabled(not pausing and not resuming)
        self._pause.setToolTip(PHASE_DETAILS["pausing"] if phase in ("downloading", "pausing") else "")
        _property(self._pause, "primary", phase == "paused")
        self._pause.setVisible(show_pause)
        self._cancel.setText("取消中…" if phase == "cancelling" else
                             "取消解析" if self._operation == "resolve" else "取消任务")
        self._cancel.setEnabled(phase != "cancelling")
        self._cancel.setVisible(active)
        self._edit.setVisible(retry is not None and not self._retry_in_settings)
        if retry is not None:
            self._retry.setText(retry[0])
            self._edit.setText("修改链接" if retry[1] == "resolve" else "修改设置")
        self._open_file.setVisible(bool(path))
        self._open_folder.setVisible(bool(path))
        self._new.setVisible(success)
        self._actions.setVisible(active or retry is not None or success)
        self._reflow()

    def _reset_path_cursor(self):
        if self._result_path.isVisible() and not self._result_path.hasFocus():
            self._result_path.setCursorPosition(0)

    def _update_phase_glyph(self):
        _, icon, tone = PHASES[self._phase]
        theme = self._theme
        background, foreground = {
            "error": (theme.error_bg, theme.error), "success": (theme.success_bg, theme.success),
        }.get(tone, (theme.tint, theme.on_tint))
        self._phase_glyph.set_appearance(icon, background, foreground)

    def _render_progress(self):
        data = self._progress
        if data and self._phase == "downloading":
            self._detail_label.set_full_text(f"{self._quality.currentText()}  ·  {self._directory.text()}")
        ratio = data["done"]/data["total"] if data and data["total"] else 0.
        self._pill.sync(self._phase,1. if self._phase == "succeeded" else ratio)
        self._pill.setAccessibleName(self._pill.caption(ratio))
        show = self._phase in PROGRESS_PHASES and data is not None and data["total"] > 0
        self._progress_block.setVisible(show)
        if not show:
            return
        done, total = data["done"], data["total"]
        ticks = min(1000, max(0, done * 1000 // total))
        self._percentage.display(ticks // 10)
        self._completed.setText(f"已完成 {done} / {total} 集")
        self._bar.setAccessibleDescription(self._completed.text())
        self._bar.display(ticks)
        self.status_changed.emit()
        speed, eta = data["speed"], data["eta"]
        if self._phase in ("paused", "cancelling"):
            speed = eta = None
        values = {
            "downloaded": _size(data["downloaded"]),
            "estimated_total": _size(data["estimated_total"]),
            "speed": f"{_size(speed)}/s" if speed is not None and math.isfinite(speed) and speed > 0 else "—",
            "eta": _duration(eta),
        }
        for key, value in values.items():
            self._metric_values[key].setText(value)

    def _append_log(self, text):
        text = sanitize_message(text)
        if text:
            self._logs.appendPlainText(f"[{time.strftime('%H:%M:%S')}] {text}")
            self._log_section.show()
            self._copy_logs.change("复制日志","copy")

    def _reset_logs(self):
        self._logs.clear()
        self._log_toggle.setChecked(False)
        self._log_section.hide()
        self._copy_logs.setText("复制日志")

    def _update_log_toggle(self):
        expanded = self._log_toggle.isChecked()
        self._log_toggle.setText("收起日志" if expanded else "展开日志")
        self._log_toggle.setIcon(appearance.disclosure_icon(expanded, self._theme))

    def _toggle_logs(self, expanded):
        self._log_content.expand(expanded)
        self._update_log_toggle()
        if expanded:
            QTimer.singleShot(260, self, self._reveal_logs)

    def _reveal_logs(self):
        if self._log_content.isVisible():
            self._scroll.ensureWidgetVisible(self._copy_logs, 0, 10)

    def _copy_log_text(self):
        QApplication.clipboard().setText(self._logs.toPlainText())
        self._copy_logs.copied()
        self._toast("日志已复制")

    def _copy_output(self):
        if self._output:
            QApplication.clipboard().setText(self._result_path.text())
            self._copy_path.copied()
            self._toast("路径已复制")

    def _toast(self, text):
        toast = QWidget(self)
        toast.setObjectName("toast")
        row = QHBoxLayout(toast)
        row.setContentsMargins(18,8,18,8)
        row.addWidget(_label(text))
        toast.adjustSize()
        toast.move((self.width()-toast.width())//2,self.height()-toast.height()-24)
        toast.show()
        fx = QtWidgets.QGraphicsOpacityEffect(toast)
        toast.setGraphicsEffect(fx)
        toast.alpha = 0.
        toast.motion_changed = lambda key,v: fx.setOpacity(max(0.,min(1.,v)))
        motion.animate(toast,"alpha",1.,motion.PANEL)
        QTimer.singleShot(1500,toast,toast.deleteLater)

    def _open_output(self, *, folder):
        if not self._output:
            return
        self._clear_task_error()
        path = str(Path(self._output).parent) if folder else self._output
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            name = "保存文件夹" if folder else "视频"
            self._show_error(self._task_error, f"无法打开{name}。可复制成片路径，在资源管理器中打开。")

    def _confirm_cancel(self, checked=False, *, closing=False):
        if self._cancel_prompt or self._operation is None:
            return
        is_resolve = self._operation == "resolve"
        question = "停止解析" if is_resolve else "移出队列" if self._phase == "queued" else "取消下载"
        dialog = widgets.Confirm(self,question + "？",
            "关闭后可以重新解析链接。" if is_resolve else "已确认的分集将保留，其他任务会继续运行。",
            question)
        self._cancel_prompt = dialog
        def finish(code):
            self._cancel_prompt = None
            dialog.deleteLater()
            if code and self._operation is not None:
                self._close_after_task = closing
                self._request_cancel()
            elif self._cancel.isVisible():
                self._cancel.setFocus()
        dialog.finished.connect(finish)
        dialog.open()

    def closeEvent(self, event):
        if self._operation is None:
            event.accept()
            self.closed.emit()
        else:
            event.ignore()
            if not self._close_after_task:
                self._confirm_cancel(closing=True)


@dataclass(frozen=True)
class TaskSummary:
    title: str
    group: str
    status: str
    icon: str
    ratio: float

    @classmethod
    def read(cls, page, number):
        phase = page._phase
        label, icon, _ = PHASES[phase]
        title = sanitize_message(page._series["title"]) if page._series else f"新建下载 {number}"
        ratio = 0.
        if phase == "queued":
            group, icon = "等待下载", "clock"
        elif phase == "succeeded":
            group, ratio = "已完成", 1.
        elif phase in RETRIES:
            group = "需处理"
        elif page._operation:
            group = "执行中"
            if page._progress and page._progress["total"]:
                ratio = page._progress["done"]/page._progress["total"]
                if phase in PROGRESS_PHASES:
                    label += f"  ·  {int(100*ratio)}%"
        else:
            group = "待提交"
        return cls(title,group,label,icon,ratio)


class DownloaderWindow(QMainWindow):
    GROUPS = ("执行中","等待下载","待提交","需处理","已完成")

    def __init__(self,service_factory=None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QtGui.QIcon(str(APP_ICON)))
        self.setFont(appearance.ui_font())
        self.setMinimumSize(390,370)
        self.resize(1120,760)
        self._closing = False
        self._exit_dialog = None
        api = _download_api()
        scheduler = api.DownloadScheduler()
        self._factory = service_factory or (lambda emit: api.DownloadService(emit,scheduler))
        self.rows = {}
        self.counter = 0
        self.compact = self.drawer = False
        self.sidebar_width = 256.
        self.rail_x = self.selection_y = 0.
        self._theme = None
        self.body = QWidget()
        self.body.setObjectName("shell")
        self.setCentralWidget(self.body)
        self.stage = QWidget(self.body)
        self.stage.setObjectName("stage")
        area = QVBoxLayout(self.stage)
        area.setContentsMargins(0,0,0,0)
        area.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(16,10,16,10)
        bar.setSpacing(8)
        self.toggle = self.icon_button("menu","切换任务列表 (Ctrl+B)",self.toggle_sidebar)
        self.caption = _label(lines=1,weight=QFont.DemiBold)
        self.quick_add = self.icon_button("plus","新建任务 (Ctrl+N)",self.add_task)
        self.close_button = self.icon_button("close","关闭当前任务 (Ctrl+W)",self.close_current)
        bar.addWidget(self.toggle)
        bar.addWidget(self.caption,1)
        bar.addWidget(self.quick_add)
        bar.addWidget(self.close_button)
        area.addLayout(bar)
        self.stack = QStackedWidget()
        self.surfaces = QStackedWidget()
        self.surfaces.addWidget(self.stack)
        self.rank = RankPage()
        self.rank.resolved.connect(self.from_rank)
        self.rank.details.connect(self.show_details)
        self.detail = None
        self.surfaces.addWidget(self.rank)
        area.addWidget(self.surfaces,1)
        self.scrim = QPushButton(self.body)
        self.scrim.setAccessibleName("收起任务列表")
        self.scrim.setStyleSheet("background:rgba(0,0,0,80);border:0")
        self.scrim.clicked.connect(self.toggle_sidebar)
        self.scrim.hide()
        self.rail = QWidget(self.body)
        self.rail.setObjectName("rail")
        side = QVBoxLayout(self.rail)
        side.setContentsMargins(12,16,12,16)
        side.setSpacing(16)
        brand = QHBoxLayout()
        brand.setContentsMargins(4,0,4,0)
        brand.setSpacing(10)
        self.logo = QLabel()
        self.logo.setPixmap(self.windowIcon().pixmap(QSize(34,34),self.devicePixelRatioF()))
        self.brand = _label("红果下载器",size=12,weight=QFont.DemiBold)
        brand.addWidget(self.logo)
        brand.addWidget(self.brand,1)
        self.back = self.icon_button("close","收起任务列表",self.toggle_sidebar)
        brand.addWidget(self.back)
        side.addLayout(brand)
        self.add_button = _button("新建任务",primary=True,icon="plus")
        self.add_button.setAccessibleName("新建任务")
        self.add_button.setToolTip("新建任务 (Ctrl+N)")
        self.add_button.clicked.connect(self.add_task)
        side.addWidget(self.add_button)
        self.rank_button = _button("排行榜",icon="rank")
        self.rank_button.setAccessibleName("排行榜")
        self.rank_button.setToolTip("排行榜 (Ctrl+R)")
        self.rank_button.setCheckable(True)
        self.rank_button.clicked.connect(self.show_rank)
        side.addWidget(self.rank_button)
        self.list_scroll = QScrollArea()
        self.list_scroll.setWidgetResizable(True)
        self.list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list_scroll.setFocusPolicy(Qt.NoFocus)
        self.list_scroll.viewport().setAutoFillBackground(False)
        self.items = QWidget()
        self.list_scroll.setWidget(self.items)
        self.items.setAutoFillBackground(False)
        self.indicator = QWidget(self.items)
        self.indicator.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.list_layout = QVBoxLayout(self.items)
        self.list_layout.setContentsMargins(0,0,0,0)
        self.list_layout.setSpacing(8)
        self.sections = {g:_label(g,muted=True,size=9,weight=QFont.DemiBold) for g in self.GROUPS}
        for label in self.sections.values():
            label.setContentsMargins(12,10,0,2)
        side.addWidget(self.list_scroll,1)
        side.addWidget(_rule())
        self.theme_choice = appearance.ComboBox()
        self.theme_choice.setObjectName("themeChoice")
        self.theme_choice.setAccessibleName("界面主题")
        for name,key in [("跟随系统","system"),("浅色模式","light"),("深色模式","dark")]:
            self.theme_choice.addItem(name,key)
        self.theme_choice.setCurrentIndex(max(0,self.theme_choice.findData(QSettings("hongguo-export","hongguo-export").value("theme","system"))))
        self.theme_choice.currentIndexChanged.connect(self.change_theme)
        side.addWidget(self.theme_choice)
        self.theme_icon = self.icon_button("system","切换主题",self.cycle_theme)
        side.addWidget(self.theme_icon,0,Qt.AlignHCenter)
        for key,callback in (("Ctrl+N",self.add_task),("Ctrl+W",self.close_current),("Ctrl+B",self.toggle_sidebar),
                             ("Ctrl+R",self.show_rank),("F5",self.refresh_catalogue),
                             ("Ctrl+Tab",lambda:self.next_task(1)),("Ctrl+Shift+Tab",lambda:self.next_task(-1))):
            QShortcut(key,self,activated=callback)
        self.add_task()

    @staticmethod
    def icon_button(icon,title,action):
        button = widgets.Button(icon=icon,small=True)
        button.setAccessibleName(title)
        button.setToolTip(title)
        button.setProperty("quiet",True)
        button.clicked.connect(action)
        return button

    def change_theme(self):
        for page in self.rows:
            page._theme_choice.setCurrentIndex(self.theme_choice.currentIndex())
        self.refresh_theme()

    def cycle_theme(self):
        self.theme_choice.setCurrentIndex((self.theme_choice.currentIndex()+1)%3)

    def refresh_theme(self):
        page = self.stack.currentWidget()
        if not page or not page._theme:
            return
        t = page._theme
        self.theme_icon.change("",self.theme_choice.currentData())
        if t == self._theme:
            return
        self._theme = t
        appearance.apply_theme(self,t)
        self.rank.set_theme(t)
        if self.detail:
            self.detail.quality.theme = t
            self.detail.quality.update()
        self.theme_choice.theme = t
        self.indicator.setStyleSheet(f"background:{t.field if not t.dark else t.tint};border-radius:12px")
        appearance.set_caption_theme(self,t.dark)
        self.update()

    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and hasattr(self,"stack") and not self.isMinimized():
            page = self.stack.currentWidget()
            if page:
                page._pill.start_drift()
                page._resolve.set_busy(page._phase == "resolving")

    def add_task(self):
        if self._closing:
            return
        current = self.stack.currentWidget()
        page = MainWindow(self._factory,embedded=True)
        if current:
            page._directory.setText(current._directory.text())
            page._quality.setCurrentIndex(current._quality.currentIndex())
        self.counter += 1
        row = widgets.TaskRow(lambda:self.select(page))
        row.number = self.counter
        self.rows[page] = row
        self.stack.addWidget(page)
        page._details.clicked.connect(lambda: self.show_details(page._series))
        page.status_changed.connect(lambda:self.status(page))
        page.theme_changed.connect(self.refresh_theme)
        page.closed.connect(lambda:self.remove_page(page))
        self.status(page)
        self.select(page)
        return page

    def on_rank(self):
        return self.surfaces.currentWidget() is self.rank

    def on_details(self):
        return self.detail is not None and self.surfaces.currentWidget() is self.detail

    def refresh_catalogue(self):
        if self.on_rank():
            self.rank.refresh()
        elif self.on_details():
            self.detail.refresh()

    def active_series(self):
        return {p._series["id"] for p in self.busy() if p._series}

    def show_details(self, series):
        if self._closing or not series:
            return
        current = self.stack.currentWidget()
        if not self.detail:
            self.detail = DetailPage(self.rank.covers.root, current._quality)
            self.detail.quality.theme = self._theme
            self.detail.back.connect(self.leave_details)
            self.detail.submitted.connect(self.download_seasons)
            self.surfaces.addWidget(self.detail)
        from_rank = self.on_rank()
        if from_rank:
            self.rank.stop()
        self.surfaces.setCurrentWidget(self.detail)
        self.detail.open_series(series, self.active_series(), current, from_rank)
        self.highlight()
        self.detail.return_button.setFocus()

    def leave_details(self):
        if self.detail.from_rank:
            self.show_rank()
        else:
            self.select(self.stack.currentWidget())

    def download_seasons(self, seasons, quality, directory):
        if not self.on_details() or self._closing or not seasons:
            return
        api = _download_api()
        try:
            plan = api.plan_seasons(seasons, quality, directory, self.active_series())
        except ValueError as exc:
            self.detail.show_error(str(exc))
            return
        # Reuse empty full-season drafts, preserving any custom episode selections.
        drafts = {p._series["id"]: p for p in self.rows if p._series and p._phase == "ready"
                  and not p._episodes.text().strip() and not p._operation}
        tasks = []
        for series in plan:
            page = drafts.get(series["id"]) or self.add_task()
            page._quality.setCurrentIndex(page._quality.findData(quality))
            page._directory.setText(directory)
            if page._series is None:
                page.ready_from_rank(series)
            else:
                page._series = series
            page._download_series()
            tasks.append(page)
        self.select(tasks[0])

    def show_rank(self):
        if self.drawer:
            self.toggle_sidebar()
        if not self.on_rank():
            if self.on_details():
                self.detail.stop()
            self.surfaces.setCurrentWidget(self.rank)
            self.rank.enter()
        self.highlight()

    def from_rank(self, series):
        if not self.on_rank() or self._closing:
            return
        for page in self.rows:
            if page._series and page._series["id"] == series["id"] and page._phase != "succeeded":
                dialog = widgets.Confirm(self,"已有同剧任务",
                    "这部剧还有未完成的任务。要切换到已有任务查看进度或调整选集吗？","切换任务")
                dialog.confirm.setProperty("danger",False)
                dialog.accepted.connect(lambda: self.select(page))
                dialog.finished.connect(dialog.deleteLater)
                dialog.open()
                return
        self.add_task().ready_from_rank(series)

    def next_task(self,step):
        self.select(self.stack.widget((self.stack.currentIndex()+step)%self.stack.count()))

    def select(self,page):
        if page not in self.rows:
            return
        if self.drawer:
            self.toggle_sidebar()
        if self.on_rank():
            self.rank.stop()
        if self.on_details():
            self.detail.stop()
        self.surfaces.setCurrentWidget(self.stack)
        self.stack.setCurrentWidget(page)
        self.refresh_theme()
        self.place()
        self.highlight()
        if page._phase == "idle":
            page._source.setFocus()
        elif page._phase == "ready":
            page._start.setFocus()
        else:
            page._phase_label.setFocus()

    def status(self,page):
        row = self.rows.get(page)
        if not row:
            return
        data = TaskSummary.read(page,row.number)
        if self.on_details():
            self.detail.update_busy(self.active_series())
        regroup = not row.data or data.group != row.data.group
        row.bind(data)
        if regroup:
            self.regroup()
        if page is self.stack.currentWidget() and self.surfaces.currentWidget() is self.stack:
            self.caption.set_full_text(data.title)
        if self._closing and not self.busy():
            QTimer.singleShot(0,self,self.close)

    def regroup(self):
        while self.list_layout.count():
            self.list_layout.takeAt(0)
        for group,header in self.sections.items():
            rows = [row for row in self.rows.values() if row.data and row.data.group == group]
            header.setVisible(bool(rows) and not self.is_compact())
            if rows:
                self.list_layout.addWidget(header)
                for row in rows:
                    self.list_layout.addWidget(row)
                    row.show()
        self.list_layout.addStretch()
        self.list_layout.activate()
        QTimer.singleShot(0,self,self.highlight)

    def highlight(self):
        page = self.stack.currentWidget()
        if page not in self.rows:
            return
        details = self.on_details()
        ranking = self.on_rank() or (details and self.detail.from_rank)
        self.rank_button.setChecked(ranking)
        self.rank_button.setProperty("quiet",not ranking)
        self.rank_button.update()
        self.indicator.setVisible(not ranking)
        back = "返回排行榜" if details and ranking else "返回任务"
        self.close_button.setToolTip(f"{back} (Ctrl+W)" if ranking or details else "关闭当前任务 (Ctrl+W)")
        self.close_button.setAccessibleName(self.close_button.toolTip())
        for task,row in self.rows.items():
            row.active = page is task and not ranking
            row.setCheckable(True)
            row.setChecked(row.active)
            row.update()
        if ranking or details:
            self.caption.set_full_text("剧集详情" if details else "排行榜")
            return
        row = self.rows[page]
        self.caption.set_full_text(row.data.title)
        self.indicator.lower()
        self.indicator.resize(row.width(),row.height())
        motion.animate(self,"selection_y",float(row.y()),motion.LAYOUT)
        self.list_scroll.ensureWidgetVisible(row,0,4)

    def is_compact(self):
        return not self.drawer and (720 <= self.width() < 960 or (self.width() >= 960 and self.compact))

    def toggle_sidebar(self):
        if self.width() >= 960:
            self.compact = not self.compact
            motion.animate(self,"sidebar_width",68. if self.compact else 256.,motion.LAYOUT)
        else:
            self.drawer = not self.drawer
            self.stage.setEnabled(not self.drawer)
            self.scrim.setVisible(self.drawer)
            if self.drawer:
                self.rail_x = -288.
                self.back.setFocus()
                motion.animate(self,"rail_x",0.,motion.DRAWER,ms=280)
            else:
                self.rail_x = 0.
                self.toggle.setFocus()
        self.place()
        self.regroup()

    def keyPressEvent(self,event):
        if event.key() == Qt.Key_Escape and self.drawer:
            self.toggle_sidebar()
        else:
            super().keyPressEvent(event)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"rail"):
            if self.width() >= 960 and self.drawer:
                self.drawer = False
                self.stage.setEnabled(True)
                self.scrim.hide()
            self.place()
            self.regroup()

    def motion_changed(self,key,value):
        if key == "selection_y":
            self.indicator.move(0,round(value))
        else:
            self.place()

    def place(self):
        w,h = self.body.width(),self.body.height()
        inset = round(self.sidebar_width) if w >= 960 else 68 if w >= 720 else 0
        width = 288 if self.drawer else inset
        compact = width < 200
        self.stage.setGeometry(inset,0,w-inset,h)
        self.scrim.setGeometry(0,0,w,h)
        self.rail.setVisible(width>0)
        self.rail.setGeometry(round(self.rail_x) if self.drawer else 0,0,width,h)
        self.quick_add.setVisible(inset==0)
        self.brand.setVisible(not compact)
        self.back.setVisible(self.drawer)
        self.theme_choice.setVisible(not compact)
        self.theme_icon.setVisible(compact)
        self.add_button.setText("" if compact else "新建任务")
        self.rank_button.setText("" if compact else "排行榜")
        for group,header in self.sections.items():
            header.setVisible(not compact and any(r.data and r.data.group == group for r in self.rows.values()))
        for row in self.rows.values():
            row.compact = compact
            row.update()
        self.rail.layout().activate()
        self.list_layout.activate()
        self.indicator.resize(self.items.width(),56)

    def close_current(self):
        if self.drawer:
            self.toggle_sidebar()
        if self.on_details():
            self.leave_details()
        elif self.on_rank():
            self.select(self.stack.currentWidget())
        elif self.stack.count() == 1:
            self.close()
        else:
            self.stack.currentWidget().close()

    def remove_page(self,page):
        row = self.rows.pop(page)
        row.hide()
        row.deleteLater()
        self.stack.removeWidget(page)
        page.deleteLater()
        self.regroup()
        if self.stack.currentWidget() and not self.on_rank():
            self.select(self.stack.currentWidget())

    def busy(self):
        return [p for p in self.rows if p._operation is not None]

    def closeEvent(self,event):
        if not self.busy():
            self.rank.stop()
            if self.detail:
                self.detail.stop()
            event.accept()
            return
        event.ignore()
        if self._closing or self._exit_dialog:
            return
        dialog = widgets.Confirm(self,"退出下载器？",
            f"还有 {len(self.busy())} 个任务正在执行或排队。退出会取消全部任务，已确认的分集会保留。","取消全部并退出")
        self._exit_dialog = dialog
        def answer(code):
            self._exit_dialog = None
            dialog.deleteLater()
            if code:
                self._closing = True
                self.body.setEnabled(False)
                for page in sorted(self.busy(),key=lambda p:p._phase!="queued"):
                    page._request_cancel()
                if not self.busy():
                    QTimer.singleShot(0,self,self.close)
        dialog.finished.connect(answer)
        dialog.open()

def main():
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p("HongguoExport.Downloader"))
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QtGui.QIcon(str(APP_ICON)))
    try:
        window = DownloaderWindow()
    except ImportError as exc:
        message = sanitize_message(exc)
        QMessageBox.critical(None, APP_NAME, f"无法加载下载服务。请从完整的项目文件夹启动。\n\n{message}")
        return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
