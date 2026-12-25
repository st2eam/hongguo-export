"""Rank browser. Network operations stay off the GUI thread."""
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
import queue
import time

from PySide6.QtCore import (Qt, QAbstractListModel, QModelIndex, QRect, QSize, Signal,
                            QStandardPaths, QTimer)
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QListView, QSizePolicy, QStyle,
                               QStyledItemDelegate, QTabBar, QVBoxLayout, QWidget)

if __package__:
    from . import hg_rank as rank, hg_widgets as widgets, hg_gui_theme as ui
else:
    import hg_rank as rank
    import hg_widgets as widgets
    import hg_gui_theme as ui


@lru_cache(maxsize=16)
def row_font(size, bold=False):
    return widgets.font(size, QFont.DemiBold if bold else QFont.Normal)


class Rows(QAbstractListModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.items = []

    def replace(self, items, append=False):
        if append:
            if len(items) > len(self.items):
                self.beginInsertRows(QModelIndex(), len(self.items), len(items)-1)
                self.items = items
                self.endInsertRows()
        else:
            self.beginResetModel()
            self.items = items
            self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self.items):
            return None
        row = self.items[index.row()]
        if role in (Qt.DisplayRole, Qt.AccessibleTextRole, Qt.ToolTipRole):
            pos = "推广" if row["promoted"] else f"第 {row['number']} 位" if row["number"] else ""
            count = f"{row['count']} 集，右方向键查看详情，回车选集下载" if row["count"] else "暂无可选分集"
            return " · ".join(filter(None, [pos, row["title"], row["score"], row["movement"], count]))


def action_rect(rect):
    width = 88 if rect.width() < 520 else 106
    return QRect(rect.right()-width-6, rect.center().y()-18, width, 38)


class PosterRow(QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def sizeHint(self, option, index):
        return QSize(1, self.view.step)

    def paint(self, p, opt, index):
        page = self.view.page
        t = widgets.theme(page)
        row = index.model().items[index.row()]
        r = opt.rect
        small = r.width() < 520
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if opt.state & QStyle.State_MouseOver:
            p.fillRect(r, QColor(t.panel))
        p.setPen(QColor(t.frame))
        p.drawLine(r.bottomLeft(), r.bottomRight())
        if opt.state & QStyle.State_HasFocus:
            p.setPen(QPen(QColor(t.focus), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 10, 10)

        def label(box, value, size, color, bold=False, alignment=Qt.AlignLeft):
            p.setFont(row_font(size, bold))
            p.setPen(QColor(color))
            p.drawText(box, alignment | Qt.AlignVCenter, p.fontMetrics().elidedText(value, Qt.ElideRight, box.width()))

        pos = row["number"]
        color = t.muted
        if t in (ui.LIGHT, ui.DARK) and 1 <= pos <= 3 and not row["promoted"]:
            color = (("#E8BF68", "#B4C0CD", "#E9AA81") if t.dark else
                     ("#94640B", "#586B80", "#A65328"))[pos-1]
        gutter = 36 if small else 58
        number = "推广" if row["promoted"] else str(pos or "–")
        label(QRect(r.left(), r.top(), gutter, r.height()), number,
              12 if row["promoted"] else (16 if small or pos >= 100 else 22), color, True, Qt.AlignCenter)
        w = 63 if small else 84
        poster = QRect(r.left()+gutter, r.top()+12, w, w*4//3)
        path = QPainterPath()
        path.addRoundedRect(poster.toRectF(), 8, 8)
        p.fillPath(path, QColor(t.tint))
        pix = page.images.get(rank.cover_key(row["cover"]))
        if pix:
            p.save()
            p.setClipPath(path)
            p.drawPixmap(poster, pix)
            p.restore()
        else:
            label(poster, "暂无海报" if not row["cover"] or pix is False else "…", 12, t.muted, False, Qt.AlignCenter)

        action = action_rect(r)
        left = poster.right() + (11 if small else 20)
        width = action.left()-left-8
        y = r.center().y()
        label(QRect(left, y-40, width, 24), row["title"], 15 if small else 18, t.text, True)
        count = f"{row['count']} 集  ·  剧集详情 ›" if row["count"] else "集数待定"
        label(QRect(left, y-10, width, 20), count, 13, t.muted)
        move = row["movement"]
        score = row["score"]
        p.setFont(row_font(13))
        delta_width = p.fontMetrics().horizontalAdvance(move)+12 if move else 0
        score_width = min(width-delta_width, p.fontMetrics().horizontalAdvance(score)+2)
        label(QRect(left, y+17, score_width, 22), score, 13, t.text)
        trend = t.success if move.startswith("↑") else t.error if move.startswith("↓") else t.muted
        label(QRect(left+score_width+8, y+17, delta_width, 22), move, 13, trend)
        if row["count"]:
            hovered = self.view.over == index.row()
            p.setBrush(QColor(t.hover if hovered else t.field))
            p.setPen(QPen(QColor(t.focus if hovered else t.outline)))
            p.drawRoundedRect(action, 19, 19)
            label(action, "核验中…" if page.checking == row["id"] else "选集下载",
                  13 if small else 14, t.text, True, Qt.AlignCenter)
        else:
            label(action, "暂无分集", 13, t.muted, False, Qt.AlignCenter)
        p.restore()


class RankList(QListView):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.step = 136
        self.over = -1
        self.setAccessibleName("排行榜，上下键浏览，回车选集下载")
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setItemDelegate(PosterRow(self))
        self.setSelectionMode(QAbstractItemView.SingleSelection)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        step = 108 if self.viewport().width() < 520 else 136
        if self.step != step:
            self.step = step
            self.doItemsLayout()
        self.page.schedule()

    def hit(self, event):
        point = event.position().toPoint()
        idx = self.indexAt(point)
        if idx.isValid() and action_rect(self.visualRect(idx)).contains(point) and self.model().items[idx.row()]["count"]:
            return idx.row()
        return -1

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        self.over = self.hit(event)
        index = self.indexAt(event.position().toPoint())
        available = index.isValid() and self.model().items[index.row()]["count"]
        self.viewport().setCursor(Qt.PointingHandCursor if available else Qt.ArrowCursor)
        self.viewport().update()

    def leaveEvent(self, event):
        self.over = -1
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        i = self.hit(event)
        index = self.indexAt(event.position().toPoint())
        self.pressed_id = self.model().items[index.row()]["id"] if index.isValid() else None
        self.pressed_action = i >= 0
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        index = self.indexAt(event.position().toPoint())
        action = self.hit(event) >= 0
        super().mouseReleaseEvent(event)
        if event.button() != Qt.LeftButton or not index.isValid():
            return
        item = self.model().items[index.row()]
        if item["id"] == getattr(self, "pressed_id", None) and action == self.pressed_action:
            if action:
                self.page.choose(index.row())
            elif item["count"]:
                self.page.details.emit(item)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Right and self.currentIndex().isValid():
            item = self.model().items[self.currentIndex().row()]
            if item["count"] and not event.isAutoRepeat():
                self.page.details.emit(item)
        elif event.key() in (Qt.Key_Enter, Qt.Key_Return, Qt.Key_Space):
            if not event.isAutoRepeat():
                self.page.choose(self.currentIndex().row())
        else:
            super().keyPressEvent(event)


def tabs(name, callback):
    bar = QTabBar()
    bar.setAccessibleName(name)
    bar.setExpanding(False)
    bar.setDrawBase(False)
    bar.setUsesScrollButtons(True)
    bar.setElideMode(Qt.ElideNone)
    bar.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    bar.setFixedHeight(38)
    bar.currentChanged.connect(callback)
    return bar


def populate(bar, entries, selected):
    bar.blockSignals(True)
    if [(bar.tabData(i), bar.tabText(i)) for i in range(bar.count())] != [(e["id"], e["name"]) for e in entries]:
        while bar.count():
            bar.removeTab(0)
        for entry in entries:
            bar.setTabData(bar.addTab(entry["name"]), entry["id"])
    for i in range(bar.count()):
        if bar.tabData(i) == selected:
            bar.setCurrentIndex(i)
    bar.blockSignals(False)


class RankPage(QWidget):
    resolved = Signal(dict)
    details = Signal(dict)

    def __init__(self, root=None):
        super().__init__()
        root = Path(root or QStandardPaths.writableLocation(QStandardPaths.CacheLocation)) / "rank-v1"
        self.cache = rank.RankCache(root)
        self.covers = rank.Covers(root / "covers")
        self.images = OrderedDict()
        self.key = self.page = self.request = None
        self.checking = self.error = self.mode = ""
        self.positions = {}
        self.contents = []
        self.tick = QTimer(self, interval=55)
        self.tick.timeout.connect(self.poll)
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setSpacing(8)
        header = QHBoxLayout()
        self.groups = tabs("作品分类", self.group_changed)
        header.addWidget(self.groups, 1)
        self.reload = widgets.Button("刷新", icon="refresh", small=True)
        self.reload.setToolTip("刷新当前榜单 (F5)")
        self.reload.clicked.connect(self.refresh)
        header.addWidget(self.reload)
        self.layout_box.addLayout(header)
        self.boards = tabs("榜单", self.board_changed)
        self.layout_box.addWidget(self.boards)
        self.board_choice = ui.ComboBox()
        self.board_choice.setAccessibleName("切换榜单")
        self.board_choice.activated.connect(self.boards.setCurrentIndex)
        self.layout_box.addWidget(self.board_choice)
        self.board_choice.hide()
        self.status = ui.ElidedLabel(1)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setFont(widgets.font(13))
        self.status.setFixedHeight(24)
        self.layout_box.addWidget(self.status)
        self.view = RankList(self)
        self.rows = Rows(self.view)
        self.view.setModel(self.rows)
        self.scroll = self.view.verticalScrollBar()
        self.scroll.valueChanged.connect(self.schedule)
        self.layout_box.addWidget(self.view, 1)

    def set_theme(self, t):
        base = f"""
            QTabBar::tab {{ background: transparent; padding: 0 12px; height: 32px; color: {t.muted}; }}
            QTabBar::tab:hover {{ background: {t.hover}; }}
            QTabBar::tab:focus:selected {{ border: 2px solid {t.focus}; }}
            QToolButton {{ background: {t.field}; color: {t.text}; border: 1px solid {t.outline}; }}
        """
        self.board_choice.theme = t
        self.board_choice.update()
        self.groups.setFont(widgets.font(15, QFont.DemiBold))
        self.groups.setStyleSheet(base + f"""
            QTabBar::tab {{ border-bottom: 2px solid transparent; }}
            QTabBar::tab:selected {{ color: {t.text}; border-bottom: 2px solid {t.accent}; }}
        """)
        self.boards.setFont(widgets.font(14))
        self.boards.setStyleSheet(base + f"""
            QTabBar::tab {{ border-radius: 16px; margin-right: 3px; }}
            QTabBar::tab:selected {{ background: {t.accent}; color: {t.on_accent}; }}
        """)
        self.view.setStyleSheet(f"QListView {{ border: none; background: {t.window}; outline: 0; }}")
        self.describe()

    def resizeEvent(self, event):
        narrow = self.width() < 540
        pad = 10 if narrow else 28
        self.layout_box.setContentsMargins(pad, 2, pad, 8)
        self.reload.setText("" if narrow else "刷新")
        self.reload.setAccessibleName("刷新排行榜")
        self.fit_boards()
        super().resizeEvent(event)

    def fit_boards(self):
        available = self.width() - self.layout_box.contentsMargins().left() * 2
        select = self.boards.sizeHint().width() > available
        self.boards.setVisible(not select)
        self.board_choice.setVisible(select)

    def group_changed(self, index):
        group = self.contents[index]
        self.navigate((group["id"], rank.preferred(group)))

    def board_changed(self, index):
        self.navigate((self.key[0], self.boards.tabData(index)))

    def show_tabs(self):
        populate(self.groups, self.contents, self.key[0])
        group = self.contents[self.groups.currentIndex()]
        populate(self.boards, group["boards"], self.key[1])
        self.board_choice.blockSignals(True)
        self.board_choice.clear()
        for board in group["boards"]:
            self.board_choice.addItem(board["name"], board["id"])
        self.board_choice.setCurrentIndex(self.boards.currentIndex())
        self.board_choice.blockSignals(False)
        self.fit_boards()

    def enter(self):
        if not self.page:
            self.navigate(self.key)
        elif time.time() - self.page["time"] >= rank.TTL:
            self.refresh()
        self.view.setFocus()
        if self.rows.items and not self.view.currentIndex().isValid():
            self.view.setCurrentIndex(self.rows.index(0))
        self.schedule()

    def stop(self):
        if self.request:
            self.request.cancel.set()
            self.request = None
        self.mode = self.checking = ""
        self.tick.stop()
        self.describe()

    def navigate(self, key):
        self.stop()
        if self.key:
            self.positions[self.key] = self.scroll.value()
        self.error = ""
        self.page = self.cache.get(key)
        self.key = key
        if self.page:
            self.display(self.page, restore=True)
        else:
            self.rows.replace([])
            if key:
                self.show_tabs()
        if not self.page or time.time() - self.page["time"] >= rank.TTL:
            self.refresh()

    def refresh(self):
        for key in [k for k, v in self.images.items() if v is False]:
            del self.images[key]
        self.start("refresh")

    def start(self, mode, sid=""):
        self.stop()
        self.error = ""
        self.mode = mode
        self.checking = sid
        if sid:
            config = {"operation": "rank_info", "id": sid}
        else:
            config = {"operation": "ranking"}
            if self.key:
                config.update(content=self.key[0], board=self.key[1])
            if mode == "more":
                config["cursor"] = self.page["cursor"]
        self.request = rank.RankRequest(config)
        self.describe()
        self.schedule()

    def choose(self, index):
        if not self.isVisible() or self.checking or not 0 <= index < len(self.rows.items):
            return
        row = self.rows.items[index]
        if row["count"]:
            self.start("info", row["id"])

    def describe(self):
        t = widgets.theme(self)
        info = []
        if self.error:
            info.append(self.error)
        elif self.mode:
            info.append({"info": "正在核验剧集…", "more": "正在加载更多…", "refresh": "正在更新榜单…"}[self.mode])
        if self.page:
            stamp = time.strftime("%m-%d %H:%M", time.localtime(self.page["time"]))
            info.append(f"{stamp} 更新")
            if not self.page["items"]:
                info.append("暂无上榜作品")
            if "推荐" in self.boards.tabText(self.boards.currentIndex()):
                info.append("推荐结果可能因人而异")
        self.status.setStyleSheet(f"color: {t.error if self.error else t.muted}")
        self.status.set_full_text("  ·  ".join(info))
        self.view.viewport().update()

    def display(self, page, append=False, restore=False):
        self.page = page
        self.key = page["content"], page["board"]
        self.contents = page["contents"]
        self.show_tabs()
        self.rows.replace(page["items"], append)
        if not append:
            self.view.doItemsLayout()
            value = self.positions.get(self.key, 0) if restore else 0
            if self.rows.items:
                self.view.setCurrentIndex(self.rows.index(min(value // self.view.step, len(self.rows.items)-1)))
            self.scroll.setValue(value)
        self.describe()
        self.schedule()

    def receive(self, event):
        mode, sid = self.mode, self.checking
        self.request = None
        self.mode = self.checking = ""
        if event["type"] == "ranking":
            page = event["page"]
            if mode == "more":
                page = rank.append_page(self.page, page)
            self.cache.save(page)
            self.display(page, append=mode == "more")
            return
        if event["type"] == "resolved" and event["series"]["id"] == sid:
            self.describe()
            self.resolved.emit(event["series"])
            return
        if mode == "info":
            self.error = "剧集核验失败，请重新选集"
        elif mode == "more":
            self.error = "加载更多失败，请刷新"
        elif self.page:
            self.error = "更新失败，显示缓存"
        else:
            self.error = "暂时无法获取榜单，请检查网络后刷新"
        self.describe()

    def schedule(self):
        if self.isVisible() and not self.tick.isActive():
            self.tick.start()

    def poll(self):
        if self.request:
            try:
                event = self.request.results.get_nowait()
            except queue.Empty:
                pass
            else:
                self.receive(event)
        if not self.isVisible():
            self.tick.stop()
            return
        while self.covers.pending:
            try:
                key, data = self.covers.results.get_nowait()
            except queue.Empty:
                break
            self.covers.pending.discard(key)
            pix = QPixmap()
            self.images[key] = pix if data and pix.loadFromData(data, "PNG") else False
            if len(self.images) > 48:
                self.images.popitem(last=False)
            self.view.viewport().update()
        start = self.scroll.value() // self.view.step
        end = (self.scroll.value() + self.view.viewport().height()) // self.view.step + 2
        for row in self.rows.items[start:end]:
            url = row["cover"]
            if url:
                key = rank.cover_key(url)
                if key in self.images:
                    self.images.move_to_end(key)
                else:
                    self.covers.request(url)
        if (not self.request and not self.error and self.page and self.page["cursor"]
                and self.rows.items and end >= len(self.rows.items)):
            self.start("more")
        if not self.request and not self.covers.pending:
            self.tick.stop()
