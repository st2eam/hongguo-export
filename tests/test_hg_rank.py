"""Offline rankings, media isolation and real Qt navigation."""
import json
import os
from pathlib import Path
import queue
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import hg_rank as rank
import hg_download as download

SID = "7706131163806436377"
URL = "https://p3-reading-sign.fqnovelpic.com/covers/example"
CONTENTS = [
    {"id": "all", "name": "全部", "boards": [{"id": "rec", "name": "推荐榜"}, {"id": "hot", "name": "热播榜"}]},
    {"id": "human", "name": "真人剧", "boards": [{"id": "h", "name": "新剧榜"}]},
    {"id": "actor", "name": "演员", "boards": [{"id": "a", "name": "演员榜"}]},
]


def sample(n=16, content="all", board="hot"):
    return {"contents": CONTENTS, "content": content, "board": board, "items": [
        {"title": f"测试短剧 {i}", "series_id": str(int(SID)+i), "score": "123万热度",
         "position": i+1, "rank": i+1, "episode_count": 8} for i in range(n)]}


def response(obj):
    return SimpleNamespace(stdout=json.dumps(obj), returncode=0)


class RankTests(unittest.TestCase):
    def test_dynamic_default_and_invalid_filter(self):
        run = Mock(side_effect=[response(sample(board="rec")), response(sample())])
        page = rank.fetch("ohg", run)
        self.assertEqual(page["board"], "hot")
        self.assertEqual(len(page["contents"]), 2)
        self.assertEqual(run.call_args.args[0][-4:], ["--content", "all", "--board", "hot"])
        with self.assertRaises(rank.SkillError):
            rank.fetch("ohg", run, "--bad", "hot")

    def test_wrong_response_and_failure_do_not_leak(self):
        with self.assertRaises(rank.SkillError):
            rank.fetch("ohg", Mock(return_value=response(sample())), "human", "h")
        with self.assertRaises(rank.SkillError) as error:
            rank.fetch("ohg", Mock(return_value=SimpleNamespace(returncode=1, stderr=URL)))
        self.assertNotIn(URL, str(error.exception))

    def test_change_and_missing_fields(self):
        self.assertEqual([rank.movement({"kind": k, "places": 2}) for k in range(5)],
                         ["新上榜", "↑ 2", "↓ 2", "持平", ""])
        raw = sample(3)
        raw["items"][0].pop("episode_count")
        raw["items"][1]["actor_id"] = "a"
        raw["items"][2]["series_id"] = "bad"
        page = rank.normalise(raw)
        self.assertEqual(len(page["items"]), 1)
        row = page["items"][0]
        self.assertEqual((row["movement"], row["count"], row["cover"]), ("", 0, ""))
        self.assertEqual(row["score"], "123万热度")

    def test_promotions_pagination_duplicates_and_cursor_loop(self):
        first = sample(3)
        first["items"][1]["promoted"] = True
        first.update(cursor="next", has_more=True)
        more = sample(4)
        more["items"] = more["items"][2:]
        more["items"][1]["rank"] = 1
        more.update(cursor="last", has_more=True)
        result = rank.append_page(rank.normalise(first), rank.normalise(more))
        self.assertEqual([r["number"] for r in result["items"]], [1, 0, 2, 3])
        self.assertEqual(result["cursor"], "last")
        self.assertFalse(rank.append_page(result, rank.normalise(more))["cursor"])
        with self.assertRaises(ValueError):
            rank.append_page(result, rank.normalise(sample(board="rec")))

    def test_cache_home_corruption_and_unsafe_cover(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = rank.RankCache(directory)
            page = rank.normalise(sample())
            page["items"][0].update(cover="file:///invalid", movement="↑ 2")
            cache.save(page)
            cached = cache.get(None)
            self.assertEqual(cached["items"][0]["cover"], "")
            self.assertEqual(cached["items"][0]["movement"], "↑ 2")
            cache.path(("all", "hot")).write_text("invalid")
            self.assertIsNone(cache.get(None))

    def test_covers_restricted_and_bounded(self):
        self.assertTrue(rank.valid_cover(URL))
        for url in ["http://p3-reading-sign.fqnovelpic.com/x", "https://localhost/x", URL.replace("p3", "x@p3"),
                    URL.replace(".com/", ".com.invalid/"), URL.replace(".com/", ".com:8080/"), "file:///x"]:
            self.assertFalse(rank.valid_cover(url))
            with self.assertRaises(ValueError):
                rank.SafeRedirect().redirect_request(None, None, 302, "", {}, url)
        with patch.object(rank.urllib.request, "build_opener") as opener:
            reply = opener.return_value.open.return_value.__enter__.return_value
            reply.geturl.return_value = URL
            reply.headers = {"Content-Length": str(rank.COVER_LIMIT + 1)}
            with self.assertRaises(ValueError):
                rank.read_cover(URL)
            reply.read.assert_not_called()
        with patch.object(rank.threading, "Thread") as spawn:
            covers = rank.Covers(".")
            for i in range(8):
                covers.request(URL + str(i))
            self.assertEqual(spawn.call_count, 4)

    def test_thumbnail_cache_and_budget(self):
        data = bytes.fromhex("89504e470d0a1a0a") + bytes(8) + bytes.fromhex("000000fc00000150")
        with tempfile.TemporaryDirectory() as folder, patch.object(rank, "read_cover") as read, \
                patch.object(rank, "thumbnail", return_value=data), patch.object(rank, "DISK_LIMIT", len(data)):
            covers = rank.Covers(folder)
            self.assertEqual(covers.load(URL), data)
            self.assertEqual(covers.load(URL + "?other"), data)
            self.assertEqual(read.call_count, 1)
            covers.load(URL+"two")
            self.assertEqual(len(list(Path(folder).glob("*.png"))), 1)

    def test_info_must_match_and_have_episodes(self):
        for key, count in [(str(int(SID)+1), 5), (SID, 0), (SID, 10001), (SID, 3.6), (SID, True)]:
            run = Mock(return_value=response(dict(id=key, title="测试", episode_count=count)))
            with self.assertRaises(download.SkillError):
                download.resolve_id(SID, "ohg", run=run)
        run = Mock(return_value=response(dict(id=SID, title="新剧名", episode_count=12)))
        self.assertEqual(download.resolve_id(SID, "ohg", run=run), dict(id=SID, title="新剧名", count=12))


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    import hg_gui as gui
    from hg_rank_ui import RankPage
except ModuleNotFoundError as exc:
    if exc.name != "PySide6":
        raise
    QApplication = None


@unittest.skipUnless(QApplication, "requires PySide6")
class RankWindowTests(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.app.setQuitOnLastWindowClosed(False)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.requests = []

        def request(config):
            req = SimpleNamespace(cancel=threading.Event(), results=queue.Queue(), config=config)
            self.requests.append(req)
            return req

        stub = patch.object(rank, "RankRequest", request)
        stub.start()
        self.addCleanup(stub.stop)
        with patch.object(gui, "RankPage", lambda: RankPage(self.root)):
            self.win = gui.DownloaderWindow(lambda emit: Mock(busy=False))
        self.win.show()
        self.view = self.win.rank
        self.app.processEvents()

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()
        self.app.processEvents()

    def send(self, **event):
        self.requests[-1].results.put(event)
        self.view.poll()
        self.app.processEvents()

    def test_late_reply_ignored_and_scroll_restored(self):
        self.assertEqual(self.requests, [])
        self.win.rank_button.click()
        self.send(type="ranking", page=rank.normalise(sample()))
        self.view.scroll.setValue(220)
        self.view.boards.setCurrentIndex(0)
        old = self.requests[-1]
        self.view.groups.setCurrentIndex(1)
        self.assertTrue(old.cancel.is_set())
        old.results.put(dict(type="ranking", page=rank.normalise(sample(board="rec"))))
        self.send(type="ranking", page=rank.normalise(sample(16, "human", "h")))
        self.assertEqual(self.view.key, ("human", "h"))
        self.view.groups.setCurrentIndex(0)
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(self.view.scroll.value(), 220)
        self.win.close_current()
        self.win.show_rank()
        self.assertEqual(self.view.scroll.value(), 220)

    def test_expired_cache_network_failure_and_retry(self):
        page = rank.normalise(sample())
        page["time"] = int(time.time()) - rank.TTL - 10
        self.view.cache.save(page)
        self.win.show_rank()
        self.assertEqual(self.view.rows.rowCount(), 16)
        self.send(type="error")
        self.assertIn("缓存", self.view.status.text())
        self.assertIn("更新", self.view.status.text())
        self.view.reload.click()
        self.send(type="ranking", page=rank.normalise(sample(0)))
        self.assertIn("暂无", self.view.status.text())
        self.assertFalse(self.view.error)

    def test_ready_only_on_verified_id_and_duplicate_prompt(self):
        original = self.win.stack.currentWidget()
        original._directory.setText(str(self.root))
        original._quality.setCurrentIndex(2)
        self.win.show_rank()
        self.send(type="ranking", page=rank.normalise(sample()))
        QTest.keyClick(self.view.view, Qt.Key_Return)
        self.assertEqual(self.requests[-1].config, dict(operation="rank_info", id=SID))
        self.send(type="resolved", series=dict(id="0", title="错误", count=9))
        self.assertEqual(self.win.stack.count(), 1)
        self.view.choose(0)
        series = dict(id=SID, title="核验后的名字", count=9)
        self.send(type="resolved", series=series)
        page = self.win.stack.currentWidget()
        self.assertIsNot(page, original)
        self.assertEqual(page._phase, "ready")
        self.assertTrue(page._composer.isHidden())
        self.assertEqual(page._series, series)
        self.assertEqual(page._quality.currentIndex(), 2)
        self.assertEqual(page._directory.text(), str(self.root))
        page._service.download.assert_not_called()
        self.win.show_rank()
        self.win.from_rank(series)
        self.assertEqual(self.win.stack.count(), 2)
        dialog = self.win.findChild(gui.widgets.Confirm)
        self.assertIsNotNone(dialog)
        dialog.confirm.click()
        QTest.qWait(550)
        self.assertFalse(self.win.on_rank())
        self.assertIs(self.win.stack.currentWidget(), page)
        page._episodes.setText("1,3")
        page._start.click()
        page._service.download.assert_called_once_with(series, "1,3", "720p", str(self.root))
        self.win.show_rank()
        self.win.status(page)
        self.assertEqual(self.win.caption.text(), "排行榜")
        self.assertIn(page, self.win.busy())
        page._operation = None

    def test_unavailable_and_cancelled_lookup(self):
        self.win.show_rank()
        raw = sample()
        raw["items"][0].pop("episode_count")
        self.send(type="ranking", page=rank.normalise(raw))
        self.view.choose(0)
        self.assertEqual(len(self.requests), 1)
        self.view.choose(1)
        self.win.close_current()
        self.assertTrue(self.requests[-1].cancel.is_set())
        self.assertEqual(self.win.stack.count(), 1)

    def test_narrow_board_selector_and_pagination(self):
        self.win.resize(390, 370)
        self.win.show_rank()
        raw = sample()
        raw.update(cursor="resume", has_more=True)
        raw["contents"] = [dict(CONTENTS[0], boards=CONTENTS[0]["boards"] + [
            dict(id=f"b{i}", name=f"分类榜单{i}") for i in range(8)])]
        self.send(type="ranking", page=rank.normalise(raw))
        self.assertTrue(self.view.board_choice.isVisible())
        self.assertEqual(self.view.board_choice.currentText(), "热播榜")
        self.view.scroll.setValue(self.view.scroll.maximum())
        self.view.poll()
        self.assertEqual(self.requests[-1].config["cursor"], "resume")
        self.send(type="ranking", page=rank.normalise(sample(20)))
        self.assertEqual(self.view.rows.rowCount(), 20)
        self.assertGreater(self.view.scroll.value(), 0)
        self.view.board_choice.activated.emit(0)
        self.assertEqual(self.requests[-1].config["board"], "rec")
