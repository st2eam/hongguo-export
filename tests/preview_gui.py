"""Render deterministic examples. No links are opened and no user settings are changed."""
import os
from pathlib import Path
import sys
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "windows" if os.name=="nt" else "offscreen")
from test_hg_gui import FakeService, QApplication, Qt, QTest
from hg_gui import DownloaderWindow


class Settings:
    mode = "light"

    def value(self, key, default):
        return self.mode

    def setValue(self, key, value):
        Settings.mode = value


@patch("hg_gui.QSettings", return_value=Settings())
def main(_):
    app = QApplication([])
    app.setProperty("reduceMotion",True)
    root = Path(sys.argv[1])
    root.mkdir(exist_ok=True,parents=True)
    win = DownloaderWindow(FakeService)
    win.setAttribute(Qt.WA_DontShowOnScreen)
    win.show()
    def capture(name,w=1120,h=760):
        win.resize(w,h)
        QTest.qWait(95)
        page = win.stack.currentWidget()
        for control in (page._resolve,page._start,page._cancel,page._pause,page._open_file,
                        page._open_folder,page._new,page._edit,page._retry,page._directory):
            if control.isVisible():
                pos = control.mapTo(page._scroll.viewport(),control.rect().topRight())
                if pos.x()>=page._scroll.viewport().width():
                    raise ValueError(f"{name} overflow {control.objectName()} {pos.x()}")
        pix = win.grab()
        if abs(pix.width()/win.width()-float(os.environ.get("QT_SCALE_FACTOR","1"))) > .01:
            raise ValueError("Unexpected DPI")
        if "--check" in sys.argv:
            return
        if not pix.save(str(root/(name+".png"))):
            raise OSError(name)
        print(name,win.width(),win.height(),pix.width(),pix.height(),flush=True)

    def prepare(title, initial=False):
        if not initial:
            win.add_task()
        page = win.stack.currentWidget()
        page._source.setPlainText("https://novelquickapp.com/s/Example/")
        page._directory.setText(r"D:\视频\红果成片")
        page._resolve_link()
        if initial:
            capture("02-resolving")
        page._service.finish_resolve(title)
        QTest.qWait(40)
        if initial:
            capture("03-ready")
        page._download_series()
        return page

    capture("01-idle")
    first = prepare("穿书反派自救指南第二季",True)
    first._service.progress()
    QTest.qWait(40)
    second = prepare("穿书反派自救指南第三季")
    second._service.state("queued","已加入队列，轮到时将自动开始。")
    third = prepare("穿书反派自救指南")
    third._service.progress(203)
    third._service.finish("success","下载、合并和体检已完成。",r"D:\视频\红果成片\穿书反派自救指南_全集_best.mp4")
    QTest.qWait(60)
    capture("04-success")
    win.select(second)
    capture("05-queued")
    win.select(first)
    capture("06-downloading")
    win.theme_choice.setCurrentIndex(2)
    capture("07-dark",1440,900)
    capture("08-medium",960,640)
    capture("09-rail",720,540)
    capture("10-phone",390,370)
    win.toggle_sidebar()
    capture("11-drawer",390,370)
    win.toggle_sidebar()
    win.theme_choice.setCurrentIndex(1)
    first._pause.click()
    capture("12-pausing")
    first._service.state("paused","已暂停，已下载的分集已保存。")
    first._log_toggle.click()
    capture("13-paused-logs")
    first._log_toggle.click()
    first._pause.click()
    first._service.progress(203)
    first._service.state("merging","正在合并分集。")
    capture("14-merging")
    first._service.state("verifying","正在检查成片。")
    capture("15-verifying")
    first._service.finish("failed","保存目录出现同名成片，未覆盖。请更换目录后重试。")
    capture("16-failed")
    first._retry.click()
    first._service.state("cancelling","正在停止任务。")
    capture("17-cancelling")
    first._service.finish("cancelled","任务已取消，已确认的分集会保留。")
    capture("18-cancelled")
    win.add_task()
    page = win.stack.currentWidget()
    page._source.setPlainText("https://novelquickapp.com/s/Example/")
    page._resolve_link()
    page._service.finish("failed","暂时无法读取剧集信息，请检查链接后重试。")
    capture("19-resolve-failed")
    page._retry.click()
    page._service.finish("cancelled","已取消。")
    capture("20-resolve-cancelled")
    second._service.finish("cancelled","已移出队列。")
    QTest.qWait(80)
    win.close()


if __name__ == "__main__":
    main()
