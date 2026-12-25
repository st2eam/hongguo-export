"""Drive the real Qt window with a deterministic download service (no network)."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
try:
    from PySide6.QtCore import QPoint, QRect, QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from hg_download import SkillError, _share_url
    from hg_gui import DownloaderWindow, MainWindow
except ModuleNotFoundError as exc:
    if exc.name != "PySide6":
        raise
    QApplication = None


class FakeService:
    def __init__(self, emit):
        self.send = emit
        self.calls = []
        self.busy = False

    def state(self, value, text):
        self.send({"type": "state", "state": value, "message": text})

    def resolve(self, text):
        try:
            _share_url(text)
        except SkillError as exc:
            raise ValueError(str(exc)) from exc
        self.calls.append(("resolve", text))
        self.busy = True
        self.state("resolving", "正在确认链接。")

    def finish_resolve(self, title="穿书反派自救指南第二季"):
        self.busy = False
        self.send({"type": "resolved", "series": {
            "id": "7706131163806436377", "title": title, "count": 203},
            "message": "已解析 · 共 203 集"})

    def download(self, series, episodes, quality, directory):
        self.calls.append(("download", series, episodes, quality, directory))
        self.busy = True
        self.state("downloading", "正在下载分集。")

    def progress(self, count=85):
        self.send({"type": "progress", "done": count, "total": 203,
                   "downloaded": 329_808_634, "estimated_total": 789_700_000,
                   "speed": 2_299_000.0, "eta": 203.0})

    def pause(self):
        self.calls.append(("pause",))
        self.state("pausing", "完成当前小批次后暂停。")

    def resume(self):
        self.calls.append(("resume",))
        self.state("downloading", "继续下载剩余分集。")

    def cancel(self):
        self.calls.append(("cancel",))
        self.state("cancelling", "正在停止任务。")

    def finish(self, outcome, message, path=None):
        self.busy = False
        self.send({"type": "finished", "outcome": outcome, "message": message, "path": path})


@unittest.skipUnless(QApplication is not None, "requires PySide6 Essentials")
class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.settings = tempfile.TemporaryDirectory()
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, cls.settings.name)
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    @classmethod
    def tearDownClass(cls):
        cls.settings.cleanup()

    def setUp(self):
        self.window = MainWindow(service_factory=FakeService)
        self.service = self.window._service
        self.window.show()
        self.settle()

    def tearDown(self):
        if self.window._operation is not None:
            self.service.finish("cancelled", "测试任务结束。")
            self.settle()
        self.window.close()
        self.window.deleteLater()
        self.settle()

    def settle(self):
        QTest.qWait(35)

    def click(self, button):
        self.window._scroll.ensureWidgetVisible(button, 0, 8)
        self.settle()
        self.assertTrue(button.isVisible() and button.isEnabled(), button.objectName())
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        self.settle()

    def confirm_cancel(self, win):
        self.assertIsNotNone(win._cancel_prompt)
        self.assertFalse(any(c[0]=="cancel" for c in win._service.calls))
        win._cancel_prompt.confirm.click()
        QTest.qWait(400)
        if self.app.platformName() == "offscreen":
            win.window().activateWindow()
            self.settle()

    def assert_in_viewport(self, *widgets):
        viewport = self.window._scroll.viewport()
        for widget in widgets:
            rect = QRect(widget.mapTo(viewport, QPoint()), widget.size())
            self.assertTrue(widget.isVisible() and viewport.rect().contains(rect),
                            (widget.text(), rect, viewport.rect()))

    def resolve_series(self, title="穿书反派自救指南第二季"):
        self.window._source.setPlainText("分享文案 https://novelquickapp.com/s/Example/")
        self.click(self.window._resolve)
        self.assertEqual(self.window._phase, "resolving")
        self.service.finish_resolve(title)
        self.settle()
        self.assertEqual(self.window._phase, "ready")

    def start_download(self, title="穿书反派自救指南第二季"):
        self.resolve_series(title)
        self.window._directory.setText(r"D:\视频\红果成片")
        self.click(self.window._start)
        self.assertEqual(self.window._phase, "downloading")
        self.service.progress()
        self.settle()
        self.assertEqual(self.window._percentage.text(), "41%")

    def test_catalogue_correction_updates_retry_count_and_redacts_timed_log(self):
        self.start_download()
        self.service.send({"type": "catalog", "count": 201,
                           "message": "【校正】调整为 201 集 https://example.org/private token=hiddenvalue"})
        self.service.finish("failed", "请重试")
        self.settle()
        self.assertEqual(self.window._series["count"], 201)
        self.assertIn("201 集", self.window._series_count.text())
        log = self.window._logs.toPlainText()
        self.assertRegex(log, r"\[\d\d:\d\d:\d\d\] 【校正】调整为 201 集")
        self.assertNotIn("private", log)
        self.assertNotIn("hiddenvalue", log)
        self.click(self.window._retry)
        self.assertEqual(self.service.calls[-1][1]["count"], 201)

    def test_application_icon_loads_in_windows_sizes(self):
        icon = self.window.windowIcon()
        self.assertFalse(icon.isNull())
        sizes = {(size.width(), size.height()) for size in icon.availableSizes()}
        self.assertTrue({(16, 16), (32, 32), (48, 48), (256, 256)} <= sizes, sizes)
        self.assertFalse(self.window._brand.pixmap().isNull())

    def test_sidebar_tasks_resolve_and_cancel_independently_while_downloading(self):
        app = DownloaderWindow(FakeService)
        self.addCleanup(app.deleteLater)
        app.show()
        self.settle()
        first = app.stack.currentWidget()
        first._source.setPlainText("https://novelquickapp.com/s/Example/")
        first._resolve.click()
        first._service.finish_resolve("第一部")
        self.settle()
        first._directory.setText(r"D:\视频")
        first._start.click()
        first._service.progress()
        self.settle()
        app.add_button.click()
        self.settle()
        second = app.stack.currentWidget()
        self.assertIsNot(first, second)
        self.assertEqual(second._directory.text(), first._directory.text())
        second._source.setPlainText("https://novelquickapp.com/s/Another/")
        second._resolve.click()
        first._service.progress(100)
        self.settle()
        self.assertEqual(second._phase, "resolving")
        self.assertIn("49%", app.rows[first].accessibleName())
        self.assertIn("第一部", app.rows[first].accessibleName())
        second._service.finish_resolve("第二部")
        self.settle()
        second._start.click()
        second._service.state("queued", "已加入队列。")
        self.settle()
        self.assertIn("等待下载", app.rows[second].accessibleName())
        self.assertFalse(second._pause.isVisible())
        second._cancel.click()
        self.confirm_cancel(second)
        second._service.finish("cancelled", "已移除。")
        self.settle()
        app.close_current()
        self.settle()
        self.assertEqual(app.stack.count(), 1)
        self.assertEqual(first._phase, "downloading")
        self.assertEqual(first._series["title"], "第一部")
        first._service.finish("success", "下载完成。", r"D:\视频\第一部.mp4")
        self.settle()
        self.assertTrue(app.close())

    def test_paste_and_keyboard_resolve(self):
        if self.app.platformName() != "offscreen":
            self.skipTest("clipboard test does not touch the system clipboard")
        win = self.window
        clipboard = self.app.clipboard()
        self.assertTrue(win._download_settings.isHidden())
        QTest.keyClick(win._source, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
        self.settle()
        self.assertIn("请先粘贴", win._source_error.text())
        clipboard.clear()
        self.click(win._paste)
        self.assertIn("剪贴板没有文本", win._source_error.text())
        share = "漫剧分享文案\nhttps://novelquickapp.com/s/Example/"
        clipboard.setText(share)
        self.addCleanup(clipboard.clear)
        self.click(win._paste)
        self.assertEqual(win._source.toPlainText(), share)
        self.assertTrue(win._source_error.isHidden())
        self.assertTrue(win._source.hasFocus())
        self.assertEqual(self.service.calls, [])
        QTest.keyClick(win._source, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
        self.settle()
        self.assertEqual(self.service.calls, [("resolve", share)])
        self.service.finish_resolve()
        self.settle()
        self.assertTrue(win._start.hasFocus())
        self.assertTrue(win._download_settings.isVisible())
        self.assertEqual(win._confirmed_count.text(), "全剧共 203 集")
        win._episodes.setText("2-4")
        win._quality.setCurrentIndex(win._quality.findData("720p"))
        win._directory.setText(r"D:\收藏")
        win._source.setPlainText("https://novelquickapp.com/s/Another/")
        self.assertEqual(win._phase, "idle")
        self.assertTrue(win._download_settings.isHidden())
        self.click(win._resolve)
        self.service.finish_resolve()
        self.settle()
        self.assertTrue(win._episodes.hasFocus())
        self.assertEqual((win._episodes.text(), win._quality.currentData(), win._directory.text()),
                         ("2-4", "720p", r"D:\收藏"))

    def test_field_errors_are_local_and_async_resolve_has_one_retry(self):
        win = self.window
        win._source.setPlainText("https://example.org/not-supported")
        self.click(win._resolve)
        self.assertTrue(win._source.hasFocus())
        self.assertTrue(win._source_error.isVisible())
        self.assertEqual(self.service.calls, [])
        win._source.setPlainText("https://novelquickapp.com/s/Example/")
        self.assertTrue(win._source_error.isHidden())
        self.click(win._resolve)
        # A genuine pending user focus must not be replaced by the newly available retry.
        win._theme_choice.setFocus()
        self.service.finish("failed", "暂时无法连接，请重试。")
        self.settle()
        self.assertTrue(win._theme_choice.hasFocus())
        self.assertEqual(win._phase, "resolve_failed")
        self.assertTrue(win._resolve.isHidden())
        self.assertTrue(win._retry.isVisible())
        self.assertIn("暂时无法连接", win._detail_label.text())
        self.click(win._edit)
        self.assertTrue(win._source.hasFocus())
        self.click(win._retry)
        self.service.finish_resolve()
        self.settle()
        win._episodes.setText("999")
        self.click(win._start)
        self.assertTrue(win._episodes.hasFocus())
        self.assertIn("203", win._episode_error.text())
        win._directory.clear()
        self.assertTrue(win._episode_error.isVisible())
        win._episodes.setText("1-4")
        self.assertTrue(win._episode_error.isHidden())
        self.click(win._start)
        self.assertTrue(win._directory.hasFocus())
        self.assertTrue(win._directory_error.isVisible())
        self.assertFalse(any(call[0] == "download" for call in self.service.calls))

    def test_cancel_resolve_does_not_suggest_episode_cache(self):
        win = self.window
        win.resize(390, 370)
        win._source.setPlainText("https://novelquickapp.com/s/Example/")
        self.click(win._resolve)
        self.assert_in_viewport(win._phase_label, win._cancel)
        self.click(win._cancel)
        self.confirm_cancel(win)
        self.assertFalse(win._cancel.isEnabled())
        self.assertIn("停止解析", win._detail_label.text())
        self.service.finish("cancelled", "任务已取消，已完成分集仍可继续使用。")
        self.settle()
        self.assertEqual(win._phase, "resolve_cancelled")
        self.assertNotIn("分集", win._detail_label.text())
        self.assertNotIn("分集", win._logs.toPlainText())
        self.assert_in_viewport(win._phase_label, win._retry, win._edit)

    def test_pause_resume_and_success(self):
        win = self.window
        self.start_download()
        original_pause_position = win._pause.geometry()
        self.click(win._pause)
        self.assertEqual(win._phase, "pausing")
        self.assertEqual(win._pause.geometry(), original_pause_position)
        self.assertIn("暂停中", win._pause.text())
        self.assertFalse(win._pause.isEnabled())
        self.assertIn("当前小批", win._detail_label.text())
        self.service.progress(88)
        self.service.state("paused", "已暂停。")
        self.settle()
        self.assertEqual(win._percentage.text(), "43%")
        self.assertEqual(win._metric_values["speed"].text(), "—")
        self.assertEqual(win._pause.text(), "继续下载")
        self.assertTrue(win._pause.property("primary"))
        self.assertTrue(win._pause.hasFocus())
        self.click(win._pause)
        self.assertEqual(win._phase, "downloading")
        self.service.progress(203)
        self.settle()
        self.assertEqual(win._percentage.text(), "100%")
        self.assertTrue(win._open_file.isHidden())
        self.service.state("merging", "合并全部分集。")
        self.settle()
        self.assertIn("2 / 3", win._series_count.text())
        self.assertTrue(win._progress_block.isHidden())
        self.assertTrue(win._cancel.isEnabled())
        self.service.state("verifying", "检查结果。")
        self.settle()
        self.assertEqual(win._phase, "verifying")
        self.assertIn("3 / 3", win._series_count.text())
        self.assertTrue(win._pause.isHidden())
        self.service.finish("success", "下载并体检完成。", r"D:\视频\红果成片\全集.mp4")
        self.settle()
        self.assertEqual(win._phase, "succeeded")
        self.assertTrue(win._open_file.isVisible())
        self.assertTrue(win._open_folder.isVisible())
        self.assertTrue(win._start.isHidden())
        self.assertIn("全集.mp4", win._result_path.text())

    def test_cancel_failure_retry_and_theme_reflow(self):
        self.start_download()
        self.window.resize(560, 650)
        self.settle()
        self.assertFalse(self.window._wide)
        self.window._theme_choice.setCurrentIndex(self.window._theme_choice.findData("dark"))
        self.settle()
        self.assertTrue(self.window._theme.dark)
        self.click(self.window._cancel)
        self.confirm_cancel(self.window)
        self.assertEqual(self.window._phase, "cancelling")
        self.service.finish("cancelled", "已停止，分集仍保留。")
        self.settle()
        self.assertEqual(self.window._phase, "download_cancelled")
        self.click(self.window._retry)
        self.service.finish("failed", "保存目录已有同名成片，请更换目录后重试。")
        self.settle()
        self.assertEqual(self.window._phase, "download_failed")
        self.assertIn("已有同名成片", self.window._detail_label.text())
        self.assertTrue(self.window._start.isHidden())
        self.click(self.window._log_toggle)
        self.assertIn("已有同名成片", self.window._logs.toPlainText())
        self.window.resize(390, 370)
        self.settle()
        self.click(self.window._edit)
        self.assertTrue(self.window._directory.hasFocus())
        self.assertTrue(self.window._retry.isHidden())
        self.assertEqual(self.window._start.text(), "重试下载")
        self.assert_in_viewport(self.window._directory, self.window._start)
        self.window._directory.setText(r"D:\视频\新的目录")
        self.click(self.window._start)
        self.assertEqual(self.service.calls[-1][-1], r"D:\视频\新的目录")
        self.assertEqual(sum(call[0] == "resolve" for call in self.service.calls), 1)

    def test_narrow_reflow_keeps_actions_reachable_with_long_titles(self):
        win = self.window
        title = "穿书反派自救指南第二季续篇" * 14 + "UnbrokenSeriesTitle" * 8
        self.start_download(title)
        for width, height in ((790, 670), (789, 670), (390, 370)):
            with self.subTest(width=width):
                win.resize(width, height)
                self.settle()
                self.assertEqual(win._wide, width >= 790)
                self.assert_in_viewport(win._phase_label, win._pause, win._cancel)
        self.assertTrue(win._setup.isHidden())
        self.assertEqual(win._series_title.accessibleName(), title)
        self.assertEqual(win._series_title.toolTip(), title)
        self.assertNotEqual(win._series_title.text(), title)
        self.click(win._log_toggle)
        win._logs.setFocus()
        bar = win._scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        old_position = bar.value()
        self.service.progress(109)
        self.settle()
        self.assertEqual(bar.value(), old_position)
        self.assertTrue(win._logs.hasFocus())
        self.service.finish("failed", "保存失败：" + "(Details)" * 100)
        self.settle()
        self.assertTrue(win._logs.hasFocus())
        self.assertIn("(Details)" * 20, win._detail_label.toolTip())
        self.assertLessEqual(len(win._detail_label.text().splitlines()), 2)

    def test_narrow_success_can_start_fresh_without_touching_old_video(self):
        win = self.window
        win.resize(390, 370)
        self.settle()
        self.start_download()
        self.assert_in_viewport(win._phase_label, win._pause, win._cancel)
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / ("无空格长标题" * 10 + ".mp4")
            output.write_bytes(b"pretend this is the verified video")
            folder_setting = win._directory.text()
            self.service.finish("success", "下载并体检完成。", str(output))
            self.settle()
            self.assert_in_viewport(win._phase_label, win._open_file, win._open_folder, win._new, win._result_path)
            self.assertTrue(win._open_file.hasFocus())
            self.assertTrue(win._result_path.isReadOnly())
            self.assertEqual(win._result_path.toolTip(), win._result_path.text())
            self.assertEqual(win._result_path.cursorPosition(), 0)
            with mock.patch("hg_gui.QDesktopServices.openUrl", return_value=True) as open_url:
                self.click(win._open_file)
                self.click(win._open_folder)
            self.assertEqual([Path(call.args[0].toLocalFile()) for call in open_url.call_args_list],
                             [output, output.parent])
            quality_setting = win._quality.currentData()
            self.click(win._new)
            self.assertEqual(win._phase, "idle")
            self.assertTrue(win._source.hasFocus())
            self.assertEqual(win._source.toPlainText(), "")
            self.assertIsNone(win._output)
            self.assertEqual(win._result_path.text(), "")
            self.assertEqual((win._directory.text(), win._quality.currentData()), (folder_setting, quality_setting))
            self.assertEqual(output.read_bytes(), b"pretend this is the verified video")
            self.assertEqual(sum(call[0] == "download" for call in self.service.calls), 1)

    def test_short_episode_warning_visible_after_success(self):
        self.start_download()
        self.service.send({"type": "warning", "episode": 3, "message": "第 3 集无参考时长"})
        self.service.progress(203)
        self.service.state("verifying", "正在复核章节")
        self.settle()
        self.assertFalse(self.window._open_file.isVisible())
        self.service.finish("success", "体检通过", "verified.mp4")
        self.settle()
        self.assertIn("第 3 集较短", self.window._detail_label.text())
        self.assertIn("无参考时长", self.window._logs.toPlainText())

    def test_optional_preview_capture(self):
        target = os.environ.get("HONGGUO_GUI_PREVIEW")
        if not target:
            self.skipTest("preview path not requested")
        self.start_download()
        dark = os.environ.get("HONGGUO_GUI_PREVIEW_MODE") == "dark"
        self.window.resize(620 if dark else 1000, 710 if dark else 670)
        self.window._theme_choice.setCurrentIndex(self.window._theme_choice.findData("dark" if dark else "light"))
        self.settle()
        if dark:
            self.window._scroll.ensureWidgetVisible(self.window._cancel, 0, 24)
            self.settle()
        self.assertTrue(self.window.grab().save(target), target)


if __name__ == "__main__":
    unittest.main()
