"""Series details and season selection. Transfers remain owned by the task workspace."""
import json
import queue
from html import escape

from PySide6.QtCore import QDir, QRect, QRectF, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

if __package__:
    from . import hg_rank as rank, hg_widgets as widgets, hg_gui_theme as ui
else:
    import hg_rank as rank
    import hg_widgets as widgets
    import hg_gui_theme as ui


def label(text="", size=14, *, bold=False, muted=False):
    item = QLabel(text)
    item.setTextFormat(Qt.PlainText)
    item.setProperty("muted", muted)
    item.setFont(widgets.font(size, QFont.DemiBold if bold else QFont.Normal))
    item.setWordWrap(True)
    item.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return item


class SeasonCheck(QCheckBox):
    """Keep native keyboard and accessibility behaviour across the whole row."""
    def __init__(self, item, current, busy):
        super().__init__()
        self.item = item
        self.current = current
        self.number = f"第 {item['index']} 季" if item["index"] else ("关联" if item.get("manual") else "本剧")
        self.note = "任务中" if busy else (f"{item['count']} 集" if item["count"] else "暂无分集")
        self.setEnabled(bool(item["count"]) and not busy)
        self.setAccessibleName(" · ".join([self.number, item["title"], self.note]) + (" · 当前季" if current else ""))
        self.setToolTip("<p>" + escape(self.accessibleName()) + "</p>")
        self.setFixedHeight(52)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        if self.isEnabled():
            self.setCursor(Qt.PointingHandCursor)

    def hitButton(self, point):
        return self.rect().contains(point)

    def paintEvent(self, event):
        t = widgets.theme(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        checked = self.isChecked()
        ink = t.text if self.isEnabled() else t.disabled
        bg = t.tint if checked else (t.hover if self.underMouse() and self.isEnabled() else t.field)
        p.setPen(QPen(QColor(t.focus if self.hasFocus() else t.frame), 2 if self.hasFocus() else 1))
        p.setBrush(QColor(bg))
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 12, 12)
        box = QRectF(14, 17, 18, 18)
        p.setPen(QPen(QColor(t.accent if checked else t.outline), 1.5))
        p.setBrush(QColor(t.accent if checked else t.field))
        p.drawRoundedRect(box, 5, 5)
        if checked:
            widgets.tick(p, box, t.on_accent, 1.)
        p.setFont(widgets.font(14, QFont.DemiBold))
        p.setPen(QColor(ink))
        p.drawText(QRect(44, 0, 80, 52), Qt.AlignVCenter, self.number)
        p.setFont(widgets.font(14))
        p.setPen(QColor(t.muted if self.isEnabled() else t.disabled))
        p.drawText(self.rect().adjusted(0, 0, -14, 0), Qt.AlignVCenter | Qt.AlignRight, self.note)
        left = 122 if self.width() >= 460 else 104
        width = self.width() - left - 76
        if self.current and width > 140:
            width -= 54
            p.setPen(QColor(t.focus))
            p.drawText(QRect(left + 2 + width, 0, 48, 52), Qt.AlignVCenter, "当前")
        p.setPen(QColor(ink))
        p.drawText(QRect(left, 0, width, 52), Qt.AlignVCenter,
                   p.fontMetrics().elidedText(self.item["title"], Qt.ElideRight, width))
        p.end()


class DetailPage(QWidget):
    back = Signal()
    submitted = Signal(list, str, str)

    def __init__(self, cover_root, quality_options):
        super().__init__()
        self.settings = QSettings("hongguo-export", "hongguo-export")
        self.request = self.page = None
        self.checks = []
        self.covers = rank.Covers(cover_root)
        self.tick = QTimer(self, interval=60)
        self.tick.timeout.connect(self.poll)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 0, 20, 16)
        layout.setSpacing(10)
        nav = QHBoxLayout()
        self.return_button = widgets.Button("返回", small=True)
        self.return_button.clicked.connect(self.back.emit)
        nav.addWidget(self.return_button)
        nav.addStretch()
        self.reload = widgets.Button("刷新", icon="refresh", small=True)
        self.reload.clicked.connect(self.refresh)
        nav.addWidget(self.reload)
        layout.addLayout(nav)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        self.scroll.setWidget(body)
        body.setAutoFillBackground(False)
        content = QVBoxLayout(body)
        content.setContentsMargins(0, 6, 6, 8)
        content.setSpacing(12)
        layout.addWidget(self.scroll, 1)
        hero = QHBoxLayout()
        hero.setSpacing(18)
        self.poster = QLabel()
        self.poster.setFixedSize(114, 152)
        self.poster.setScaledContents(True)
        hero.addWidget(self.poster, 0, Qt.AlignTop)
        copy = QVBoxLayout()
        copy.setSpacing(8)
        self.title = label(size=22, bold=True)
        self.stats = label(muted=True)
        self.description = label()
        self.description.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.expand = widgets.Button("展开简介", small=True)
        self.expand.setProperty("quiet", True)
        self.expand.setCheckable(True)
        self.expand.toggled.connect(self.fit_description)
        for item in (self.title, self.stats, self.description):
            copy.addWidget(item)
        copy.addWidget(self.expand, 0, Qt.AlignLeft)
        copy.addStretch()
        hero.addLayout(copy, 1)
        content.addLayout(hero)
        self.notice = label(muted=True)
        content.addWidget(self.notice)
        self.listing = QWidget()
        box = QVBoxLayout(self.listing)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        head = QHBoxLayout()
        head.addWidget(label("系列剧集", 17, bold=True), 1)
        self.link = widgets.Button("关联剧集", icon="plus", small=True)
        self.link.clicked.connect(self.toggle_link)
        head.addWidget(self.link)
        self.all = widgets.Button("全选", small=True)
        self.all.clicked.connect(self.toggle_all)
        head.addWidget(self.all)
        box.addLayout(head)
        self.editor = QWidget()
        edit = QHBoxLayout(self.editor)
        edit.setContentsMargins(0, 0, 0, 0)
        self.url = QLineEdit()
        self.url.setPlaceholderText("粘贴同系列的分享链接或文案")
        self.url.setAccessibleName("关联剧集分享链接")
        self.url.setFixedHeight(42)
        self.url.returnPressed.connect(self.associate)
        edit.addWidget(self.url, 1)
        self.attach = widgets.Button("确认关联", small=True)
        self.attach.clicked.connect(self.associate)
        edit.addWidget(self.attach)
        box.addWidget(self.editor)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(4)
        box.addLayout(self.rows)
        content.addWidget(self.listing)
        content.addStretch()

        rule = QFrame()
        rule.setProperty("rule", True)
        rule.setFixedHeight(1)
        layout.addWidget(rule)
        self.error = label()
        self.error.setProperty("inlineError", True)
        layout.addWidget(self.error)
        options = QHBoxLayout()
        self.quality = ui.ComboBox()
        self.quality.setAccessibleName("多季下载画质")
        for i in range(quality_options.count()):
            self.quality.addItem(quality_options.itemText(i), quality_options.itemData(i))
        options.addWidget(self.quality)
        self.directory = QLineEdit()
        self.directory.setAccessibleName("多季保存目录")
        self.directory.setPlaceholderText("保存目录")
        self.directory.setFixedHeight(44)
        options.addWidget(self.directory, 1)
        browse = widgets.Button(icon="folder")
        browse.setAccessibleName("浏览保存文件夹")
        browse.clicked.connect(self.browse)
        options.addWidget(browse)
        layout.addLayout(options)
        actions = QHBoxLayout()
        self.summary = label(muted=True)
        actions.addWidget(self.summary, 1)
        self.start = widgets.Button("下载所选", primary=True, icon="download")
        self.start.clicked.connect(self.submit)
        actions.addWidget(self.start)
        layout.addLayout(actions)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.width() < 520
        self.poster.setFixedSize(78 if compact else 114, 104 if compact else 152)
        self.title.setFont(widgets.font(18 if compact else 22, QFont.DemiBold))
        self.fit_description()

    def fit_description(self):
        text = self.page["description"] if self.page else ""
        limit = 52 if self.width() < 520 else 180
        self.expand.setVisible(len(text) > limit)
        self.expand.setText("收起简介" if self.expand.isChecked() else "展开简介")
        if len(text) > limit and not self.expand.isChecked():
            text = text[:limit] + "…"
        self.description.setText(text or ("暂无简介" if self.page else ""))

    def browse(self):
        directory = QFileDialog.getExistingDirectory(self, "选择保存文件夹", self.directory.text())
        if directory:
            self.directory.setText(QDir.toNativeSeparators(directory))

    def open_series(self, series, busy, source, from_rank):
        self.series = series
        self.busy = busy
        self.from_rank = from_rank
        self.return_button.setText("返回排行榜" if from_rank else "返回任务")
        self.directory.setText(source._directory.text())
        self.directory.setCursorPosition(0)
        self.quality.setCurrentIndex(source._quality.currentIndex())
        self.refresh()

    def stop(self):
        if self.request:
            self.request.cancel.set()
            self.request = None
        self.tick.stop()

    def refresh(self):
        self.stop()
        self.page = None
        self.show_error("")
        self.poster.hide()
        self.listing.hide()
        self.editor.hide()
        self.editor.setEnabled(True)
        self.attach.setText("确认关联")
        self.url.clear()
        self.title.setText(self.series["title"])
        self.stats.setText("正在读取剧集信息…")
        self.expand.setChecked(False)
        self.expand.hide()
        self.description.clear()
        self.notice.hide()
        self.summary.clear()
        self.start.setEnabled(False)
        self.scroll.verticalScrollBar().setValue(0)
        self.request = rank.RankRequest({"operation": "details", "id": self.series["id"]})
        self.tick.start()

    def poll(self):
        if self.request:
            try:
                event = self.request.results.get_nowait()
            except queue.Empty:
                return
            self.request = None
            if self.page:
                self.finish_link(event)
            elif event["type"] == "details" and event["page"]["current"]["id"] == self.series["id"]:
                self.display(event["page"])
            else:
                self.stats.setText("无法读取剧集详情，请刷新重试。")
        while self.covers.pending:
            try:
                key, data = self.covers.results.get_nowait()
            except queue.Empty:
                break
            self.covers.pending.discard(key)
            if self.page and key == rank.cover_key(self.page["cover"]):
                pixmap = QPixmap()
                if data and pixmap.loadFromData(data, "PNG"):
                    self.poster.setPixmap(pixmap)
                    self.poster.show()
        if not self.request and not self.covers.pending:
            self.tick.stop()

    def display(self, page):
        self.page = page
        current = page["current"]
        self.title.setText(current["title"])
        self.fit_description()
        self.notice.setText(page["warning"])
        self.notice.setVisible(bool(page["warning"]))
        if page["cover"]:
            self.covers.request(page["cover"])
        self.key = "linkedSeasons/" + (page["album"] or current["id"])
        self.manual = {}
        known = {item["id"] for item in page["seasons"]}
        try:
            saved = json.loads(self.settings.value(self.key, "[]"))
        except (TypeError, ValueError):
            saved = []
        if isinstance(saved, list):
            for row in saved:
                entry = rank.season(row)
                if entry and entry["count"] and entry["id"] not in known:
                    self.manual[entry["id"]] = entry
        self.listing.show()
        self.rebuild({current["id"]})

    def update_busy(self, busy):
        if self.busy != busy:
            self.busy = busy
            if self.page:
                self.rebuild({c.item["id"] for c in self.checks if c.isChecked()})

    def rebuild(self, selected):
        while self.rows.count():
            row = self.rows.takeAt(0).widget()
            row.hide()
            row.deleteLater()
        self.checks.clear()
        current = self.page["current"]
        items = self.page["seasons"] + [{**s, "manual": True} for s in self.manual.values()]
        available = sum(bool(s["count"]) for s in items)
        index = current["index"]
        position = f"第 {index} 季" if index else "本剧"
        stats = f"{position} · {current['count']} 集"
        if len(items) > 1:
            stats += f"   /   系列共 {len(items)} 季，已出 {available} 季"
        self.stats.setText(stats)
        for item in items:
            sid = item["id"]
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            check = SeasonCheck(item, sid == current["id"], sid in self.busy)
            check.setChecked(sid in selected and check.isEnabled())
            check.toggled.connect(self.update_selection)
            line.addWidget(check, 1)
            if item.get("manual"):
                remove = widgets.Button(icon="close", small=True)
                remove.setToolTip("解除关联")
                remove.setAccessibleName("解除关联 " + item["title"])
                remove.clicked.connect(lambda _, key=sid: self.unlink(key))
                line.addWidget(remove)
            self.checks.append(check)
            self.rows.addWidget(row)
        self.update_selection()

    def toggle_link(self):
        self.editor.setVisible(self.editor.isHidden())
        if self.editor.isVisible():
            self.url.setFocus()

    def associate(self):
        if self.request or not self.page:
            return
        text = self.url.text().strip()
        if not text:
            self.show_error("请先粘贴要关联的分享链接。")
            return
        self.show_error("")
        self.editor.setEnabled(False)
        self.attach.setText("核验中…")
        self.request = rank.RankRequest({"operation": "resolve", "text": text})
        self.tick.start()
        self.update_selection()

    def finish_link(self, event):
        self.editor.setEnabled(True)
        self.attach.setText("确认关联")
        self.update_selection()
        item = rank.season(event.get("series")) if event["type"] == "resolved" else None
        if not item or not item["count"]:
            self.show_error("无法核验分享链接或该季暂无分集，请检查后重试。")
        elif any(c.item["id"] == item["id"] for c in self.checks):
            self.show_error("该剧集已在系列中。")
        else:
            self.manual[item["id"]] = item
            self.editor.hide()
            self.url.clear()
            self.save_links()
            self.scroll.ensureWidgetVisible(self.checks[-1])

    def unlink(self, sid):
        self.manual.pop(sid, None)
        self.save_links()

    def save_links(self):
        self.settings.setValue(self.key, json.dumps(list(self.manual.values()), ensure_ascii=False))
        self.rebuild({c.item["id"] for c in self.checks if c.isChecked()})

    def show_error(self, message):
        self.error.setText(message)
        self.error.setVisible(bool(message))

    def toggle_all(self):
        select = any(c.isEnabled() and not c.isChecked() for c in self.checks)
        for check in self.checks:
            if check.isEnabled():
                check.blockSignals(True)
                check.setChecked(select)
                check.blockSignals(False)
        self.update_selection()

    def update_selection(self):
        selected = [c.item for c in self.checks if c.isChecked()]
        count = sum(s["count"] for s in selected)
        self.summary.setText(f"已选 {len(selected)} 季 · 共 {count} 集")
        available = sum(c.isEnabled() for c in self.checks)
        self.all.setEnabled(bool(available))
        self.all.setText("取消全选" if selected and len(selected) == available else "全选")
        self.start.setEnabled(bool(selected) and not self.request)

    def submit(self):
        selected = [c.item for c in self.checks if c.isChecked() and c.isEnabled()]
        if self.page and selected and not self.request:
            self.submitted.emit(selected, self.quality.currentData(), self.directory.text().strip())
