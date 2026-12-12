"""Paint-only motion: Qt still owns hit testing, focus, keyboard and accessibility."""
from PySide6.QtCore import Qt, QRectF, QPointF, QSize, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QFont, QPalette, QLinearGradient
from PySide6.QtWidgets import (QPushButton, QWidget, QDialog, QVBoxLayout, QHBoxLayout,
                               QLabel, QFrame, QProgressBar, QGraphicsOpacityEffect, QGraphicsDropShadowEffect)
if __package__:
    from . import hg_motion as m, hg_gui_theme as ui
else:
    import hg_motion as m
    import hg_gui_theme as ui


def theme(widget):
    parent = widget
    while parent:
        t = getattr(parent, "_theme", None)
        if t:
            return t
        parent = parent.parentWidget()
    return ui.DARK if widget.palette().color(QPalette.Window).lightness() < 128 else ui.LIGHT


def font(size, weight=QFont.Normal):
    f = ui.ui_font()
    f.setPixelSize(size)
    f.setWeight(weight)
    return f


def shadow(widget, blur=24, y=6):
    fx = QGraphicsDropShadowEffect(widget)
    fx.setOffset(0, y)
    fx.setBlurRadius(blur)
    fx.setColor(QColor(0, 0, 0, 32))
    widget.setGraphicsEffect(fx)


def tick(p, rect, color, fraction):
    path = QPainterPath()
    path.moveTo(rect.left()+rect.width()*.19, rect.top()+rect.height()*.52)
    path.lineTo(rect.left()+rect.width()*.40, rect.top()+rect.height()*.73)
    path.lineTo(rect.left()+rect.width()*.81, rect.top()+rect.height()*.29)
    pen = QPen(QColor(color), 2., Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    pen.setDashPattern([max(.001, path.length()*fraction/2), 100])
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    if fraction > 0:
        p.drawPath(path)


class Button(QPushButton):
    def __init__(self, text="", *, primary=False, icon="", small=False):
        super().__init__(text)
        self.glyph = icon
        self.small = small
        self.scale_value = self.swap = 1.
        self.hover = self.draw = self.spin = 0.
        self.busy = False
        self.setProperty("primary", primary)
        self.setCursor(Qt.PointingHandCursor)
        self.setFont(font(14, QFont.DemiBold))
        self.setFixedHeight(36 if small else 44)
        self.pressed.connect(self.press)
        self.released.connect(lambda: m.animate(self, "scale_value", 1., m.PRESS))

    def press(self):
        ratio = .95 if self.glyph == "copy" else .96 if self.objectName() == "downloadButton" else .97
        m.animate(self, "scale_value", ratio, m.PRESS)

    def sizeHint(self):
        w = self.fontMetrics().horizontalAdvance(self.text())
        return QSize(w+32+(24 if self.glyph else 0) if w else self.height(), self.height())

    def minimumSizeHint(self):
        return self.sizeHint()

    def enterEvent(self, event):
        super().enterEvent(event)
        m.animate(self, "hover", 1., m.OUT, ms=200)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        m.animate(self, "hover", 0., m.OUT, ms=200)

    def set_busy(self, busy):
        self.busy = busy
        m.animate(self, "spin", 1. if busy else 0., m.OUT, ms=900 if busy else 0, loop=busy)
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        if self.busy:
            self.set_busy(True)

    def change(self, text, glyph):
        if (text, glyph) != (self.text(), self.glyph):
            self.glyph = glyph
            self.setText(text)
            self.updateGeometry()
            self.swap = 0.
            m.animate(self, "swap", 1., m.SWAP)

    def copied(self):
        self.draw = 0.
        self.change("已复制" if self.text() else "", "checked")
        m.animate(self, "draw", 1., m.OUT, ms=280, delay=60)
        QTimer.singleShot(1500, self, lambda: self.change("复制日志" if self.text() else "", "copy"))

    def paintEvent(self, event):
        t = theme(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        primary, quiet = self.property("primary"), self.property("quiet")
        ink = t.on_accent if primary else t.text
        fill = t.accent if primary else t.field
        if self.property("danger"):
            fill, ink = ("#BB2029", "#FFFFFF") if not t.dark else (t.error, "#151515")
        p.translate(self.width()/2, self.height()/2)
        p.scale(self.scale_value, self.scale_value)
        p.translate(-self.width()/2, -self.height()/2)
        rect = QRectF(self.rect()).adjusted(1,2,-1,-2)
        if not self.isEnabled() and not self.busy:
            p.setOpacity(.5)
        if not quiet or primary:
            p.setBrush(QColor(fill))
            p.setPen(Qt.NoPen if primary else QPen(QColor(t.outline)))
            p.drawRoundedRect(rect, rect.height()/2, rect.height()/2)
        if self.hover and self.isEnabled():
            p.save()
            p.setOpacity(min(1.,max(0.,self.hover)))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t.accent_hover if primary else t.hover))
            if not self.property("danger"):
                p.drawRoundedRect(rect, rect.height()/2, rect.height()/2)
            p.restore()
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(t.focus), 2))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1),22,22)
        p.translate(0, 6*(1-self.swap))
        w = self.fontMetrics().horizontalAdvance(self.text())
        x = (self.width()-w-(24 if w else 16))/2
        if self.glyph or self.busy:
            y = self.height()/2-8
            if self.busy:
                p.setPen(QPen(QColor(ink), 1.8, Qt.SolidLine, Qt.RoundCap))
                p.drawArc(QRectF(x+1,y+1,14,14),int(-5760*self.spin),4160)
            elif self.glyph == "checked":
                tick(p, QRectF(x,y,16,16), ink, self.draw)
            else:
                ui._glyph(p,self.glyph,x,y,16,ink)
        p.setPen(QColor(ink))
        p.drawText(rect.adjusted(24 if self.glyph or self.busy else 0,0,0,0),Qt.AlignCenter,self.text())


class ProgressPill(QWidget):
    """A 192 × 40 fill driven by verified bytes/episodes. Only publication triggers the fold."""
    def __init__(self):
        super().__init__()
        self.setFixedSize(192,40)
        self.fill = self.fold = self.draw = self.drift = 0.
        self.phase = ""
        self.setFont(font(14, QFont.DemiBold))

    def sync(self, phase, value):
        changed = phase != self.phase
        self.phase = phase
        m.animate(self,"fill",value,m.GLIDE)
        if changed:
            self.draw = 0.
            m.animate(self,"fold",float(phase == "succeeded"),m.SWAP)
            if phase == "succeeded":
                m.animate(self,"draw",1.,m.OUT,ms=320,delay=220)
                QTimer.singleShot(1300, self, self.finish)
        self.start_drift()
        self.update()

    def finish(self):
        if self.phase == "succeeded":
            m.animate(self,"fold",0.,m.SWAP)

    def showEvent(self,event):
        super().showEvent(event)
        self.start_drift()

    def start_drift(self):
        moving = self.phase == "downloading" and self.isVisible()
        m.animate(self,"drift",1. if moving else 0.,m.OUT,ms=700 if moving else 0, loop=moving)

    def caption(self,value):
        fixed = {"merging":"正在合并","verifying":"正在体检","succeeded":"已通过体检"}
        if self.phase in fixed:
            return fixed[self.phase]
        action = {"paused":"已暂停","cancelling":"正在取消","pausing":"正在暂停"}.get(self.phase,"下载分集")
        return f"{action}   {int(value*100)}%"

    def paintEvent(self,event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = theme(self)
        r = QRectF(76*self.fold,.5,192-152*self.fold,39)
        path = QPainterPath()
        path.addRoundedRect(r,19.5,19.5)
        p.setPen(QPen(QColor(t.outline)))
        p.setBrush(QColor(t.field))
        p.drawPath(path)
        p.setClipPath(path)
        done = self.phase == "succeeded"
        value = min(1.,max(0.,self.fill))
        label = self.caption(value)
        edge = 0 if self.phase in ("merging","verifying") else 192 if done else 192*value
        for layer, ink in enumerate((t.text, t.on_accent)):
            if layer:
                p.setClipRect(QRectF(0,0,edge,40),Qt.IntersectClip)
                p.fillRect(r,QColor(t.accent))
                if self.phase == "downloading":
                    p.save()
                    p.setOpacity(.12)
                    p.setPen(QPen(QColor(ink),2))
                    for i in range(-32,250,16):
                        x = i-16*self.drift
                        p.drawLine(QPointF(x,0),QPointF(x-40,40))
                    p.restore()
                    g = QLinearGradient(edge-40,0,edge,0)
                    g.setColorAt(0,QColor(255,255,255,0))
                    g.setColorAt(1,QColor(255,255,255,76))
                    p.fillRect(QRectF(edge-40,0,40,40),g)
            if done and self.fold > .5:
                tick(p,QRectF(84,8,24,24),ink,self.draw)
            elif self.fold < .12:
                p.setPen(QColor(ink))
                p.drawText(r,Qt.AlignCenter,label)


class Disclosure(QWidget):
    def __init__(self):
        super().__init__()
        self.amount = self.alpha = 0.
        self.fx = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.fx)
        self.setMaximumHeight(0)
        self.setMinimumHeight(0)

    def expand(self, opened):
        if opened:
            self.show()
        m.animate(self,"amount",float(opened),m.LAYOUT)
        m.animate(self,"alpha",float(opened),m.OUT,ms=180 if opened else 120)

    def motion_changed(self,key,value):
        if key == "alpha":
            self.fx.setOpacity(max(0.,min(1.,value)))
        else:
            self.setMaximumHeight(round(self.layout().sizeHint().height()*max(0.,value)))
            if value == 0:
                self.hide()


class Confirm(QDialog):
    def __init__(self, parent, heading, body, action):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self._theme = theme(parent)
        ui.apply_theme(self,self._theme)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle(heading)
        self.setWindowModality(Qt.WindowModal)
        self.setFixedSize(min(parent.window().width(),440),260)
        self.panel = QFrame(self)
        self.panel.setObjectName("dialogPanel")
        box = QVBoxLayout(self.panel)
        box.setContentsMargins(24,24,24,24)
        box.setSpacing(12)
        title = QLabel(heading)
        title.setFont(font(18,QFont.DemiBold))
        box.addWidget(title)
        info = QLabel(body)
        info.setWordWrap(True)
        info.setFont(font(14))
        info.setProperty("muted",True)
        box.addWidget(info)
        row = QHBoxLayout()
        row.addStretch()
        self.keep = Button("返回")
        self.confirm = Button(action,primary=True)
        self.confirm.setProperty("danger",True)
        self.keep.setDefault(True)
        self.keep.clicked.connect(self.reject)
        self.confirm.clicked.connect(self.accept)
        row.addWidget(self.keep)
        row.addWidget(self.confirm)
        box.addLayout(row)
        shadow(self.panel)
        self.amount = 0.
        self.result_code = None

    def showEvent(self,event):
        super().showEvent(event)
        self.keep.setFocus()
        m.animate(self,"amount",1.,(.2,0,.2,1),ms=430)

    def motion_changed(self,key,value):
        inset = 20+round(22*(1-value))
        self.panel.setGeometry(inset,inset,self.width()-2*inset,self.height()-2*inset)
        self.setWindowOpacity(value)
        if value == 0. and self.result_code is not None:
            super().done(self.result_code)

    def done(self,result):
        if self.result_code is None:
            self.result_code = result
            m.animate(self,"amount",0.,(.2,0,.2,1),ms=300)

class FilmMark(QWidget):
    """Two offset film frames with a play glyph, drawn at the device's native resolution."""
    def __init__(self):
        super().__init__()
        self.setFixedSize(124,92)

    def paintEvent(self,event):
        t = theme(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(62,45)
        for angle, x, y, fill in [(-14,-8,-5,t.aqua),(8,6,4,t.accent)]:
            p.save()
            p.rotate(angle)
            p.translate(x,y)
            p.setPen(QPen(QColor(t.window),2))
            p.setBrush(QColor(fill))
            p.drawRoundedRect(QRectF(-36,-26,72,52),12,12)
            if angle > 0:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(t.on_accent))
                path = QPainterPath()
                path.moveTo(-5,-8)
                path.quadTo(-5,-10,-3,-9)
                path.lineTo(10,-1)
                path.quadTo(12,0,10,1)
                path.lineTo(-3,9)
                path.quadTo(-5,10,-5,8)
                path.closeSubpath()
                p.drawPath(path)
                for i in (-28,24):
                    for j in range(-14,15,9):
                        p.drawRoundedRect(QRectF(i,j,4,4),1,1)
            p.restore()


class Number(QLabel):
    def __init__(self):
        super().__init__()
        self.setFont(font(32,QFont.DemiBold))
        self.offset = 0.
        self.setMinimumHeight(48)

    def display(self,n):
        if self.text() != f"{n}%":
            self.setText(f"{n}%")
            self.offset = 6.
            m.animate(self,"offset",0.,m.SWAP)

    def motion_changed(self,key,value):
        self.setContentsMargins(0,max(0,round(value)),0,0)


class Meter(QProgressBar):
    def __init__(self):
        super().__init__()
        self.level = 0.

    def display(self,n):
        self.setValue(n)
        m.animate(self,"level",float(n),m.GLIDE)

    def paintEvent(self,event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = theme(self)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t.track))
        p.drawRoundedRect(QRectF(self.rect()),4,4)
        p.setBrush(QColor(t.aqua))
        p.drawRoundedRect(QRectF(0,0,self.width()*max(0,min(1,self.level/1000)),8),4,4)


class TaskRow(QPushButton):
    def __init__(self,activate):
        super().__init__()
        self.setMinimumWidth(0)
        self.setFixedHeight(56)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(activate)
        self.data = None
        self.compact = False
        self.active = False
        self.level = 0.

    def sizeHint(self):
        return QSize(42,56)

    def bind(self,item):
        self.data = item
        detail = item.title + " · " + item.status
        self.setAccessibleName(detail)
        self.setToolTip(detail.replace("<","＜"))
        m.animate(self,"level",item.ratio,m.GLIDE)
        self.update()

    def paintEvent(self,event):
        if not self.data:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = theme(self)
        item = self.data
        if self.active and t not in (ui.LIGHT, ui.DARK):
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(t.accent),2))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(2,2,-2,-2),10,10)
        if self.hasFocus() or (self.underMouse() and not self.active):
            p.setBrush(Qt.NoBrush if self.active else QColor(t.hover))
            p.setPen(QPen(QColor(t.focus),1.5) if self.hasFocus() else Qt.NoPen)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1),12,12)
        color = t.success if item.group == "已完成" else t.error if item.group == "需处理" else t.text
        center = self.width()/2 if self.compact else 24
        y = self.height()/2
        if item.group == "执行中":
            p.setPen(QPen(QColor(t.track),2))
            p.drawEllipse(QPointF(center,y),13,13)
            p.setPen(QPen(QColor(t.aqua),2,Qt.SolidLine,Qt.RoundCap))
            p.drawArc(QRectF(center-13,y-13,26,26),1440,-int(5760*self.level))
            ui._glyph(p,item.icon,center-8,y-8,16,color)
        else:
            ui._glyph(p,item.icon,center-10,y-10,20,color)
        if self.compact:
            return
        p.setPen(QColor(t.text))
        p.setFont(font(14,QFont.DemiBold if self.active else QFont.Medium))
        width = max(0,self.width()-56)
        p.drawText(QRectF(46,7,width,21),Qt.AlignLeft|Qt.AlignVCenter,
                   p.fontMetrics().elidedText(item.title,Qt.ElideRight,width))
        p.setFont(font(12))
        p.setPen(QColor(t.muted if color == t.text else color))
        p.drawText(QRectF(46,29,width,19),Qt.AlignLeft|Qt.AlignVCenter,item.status)
