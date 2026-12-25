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


def season_page():
    current = dict(id=SID, title="测试第二季", count=9, index=2)
    return dict(current=current, album="7706131163806436390", description="一个系列的故事。", cover="", warning="",
                seasons=[dict(id=str(int(SID)-1), title="测试第一季", count=7, index=1), current,
                         dict(id=str(int(SID)+1), title="测试第三季", count=0, index=3)])


class SeriesTests(unittest.TestCase):
    def test_verified_album_preserves_info_sorts_and_disables_unreleased(self):
        data = season_page()
        info = dict(id=SID, title=data["current"]["title"], episode_count=9, season_index=2,
                    related_album_id=data["album"], description=data["description"], cover_url="file:///bad")
        rows = [dict(series_id=r["id"], title=r["title"], episode_count=r["count"], index=r["index"])
                for r in reversed(data["seasons"])]
        rows[0].pop("episode_count")
        rows[1]["episode_count"] = 1
        rows.extend([rows[-1], {"series_id": "x", "title": "坏数据", "episode_count": 10}])
        extra = dict(id=rows[2]["series_id"], episode_count=7, related_album_id=data["album"])
        run = Mock(side_effect=[response(info), response(dict(id=data["album"], seasons=rows)), response(extra)])
        result = download.resolve_id(SID, "ohg", run=run, details=True)
        data["current"]["directory_count"] = 1
        self.assertEqual(result, data)
        self.assertEqual([c.args[0][1] for c in run.call_args_list], ["info", "seasons", "info"])
        self.assertEqual(run.call_args.args[0], ["ohg", "info", extra["id"], "--json"])

    def test_season_counts_match_by_id_not_position(self):
        ids = [str(int(SID) + i) for i in range(5)]
        rows = [dict(series_id=sid, index=i, title=f"第{i}季", episode_count=count)
                for i, (sid, count) in enumerate(zip(ids, [786, 250, 311, 398, 0]), 1)]
        album = "7706131163806436390"
        run = Mock(side_effect=[response(dict(id=album, seasons=rows)),
                                response([dict(id=ids[i], related_album_id=album, episode_count=count)
                                          for i, count in [(2, 310), (0, 784), (1, 250)]])])
        current = dict(id=ids[3], title="第4季", count=398)
        page = rank.details("ohg", run, current, dict(related_album_id=album))
        self.assertEqual([s["count"] for s in page["seasons"]], [784, 250, 310, 398, 0])
        self.assertEqual(run.call_args.args[0], ["ohg", "info", *ids[:3], "--json"])
        with tempfile.TemporaryDirectory() as root:
            plan = download.plan_seasons(page["seasons"][:3:2], "best", root, set())
        self.assertEqual([(s["directory_count"], s["count"]) for s in plan], [(786, 784), (311, 310)])

    def test_partial_lookup_does_not_reassign_another_seasons_count(self):
        current = season_page()["current"]
        aid = season_page()["album"]
        rows = [dict(series_id=s["id"], title=s["title"], episode_count=s["count"], index=s["index"])
                for s in season_page()["seasons"]]
        for bad in [TimeoutError(), response(dict(id=SID, episode_count=111)),
                    response(dict(id=rows[0]["series_id"], episode_count=111, related_album_id="other"))]:
            run = Mock(side_effect=[response(dict(id=aid, seasons=rows)), bad])
            page = rank.details("ohg", run, current, dict(related_album_id=aid))
            self.assertTrue(page["warning"])
            self.assertEqual([s["count"] for s in page["seasons"]], [7, 9, 0])

    def test_unknown_album_isolated_from_verified_season(self):
        data = season_page()
        for value in (dict(id=SID, seasons=[dict(series_id=SID, title="测试")]),
                      dict(id=data["album"], seasons=[]), TimeoutError()):
            run = Mock(side_effect=value if isinstance(value, Exception) else [response(value)])
            page = rank.details("ohg", run, data["current"], dict(related_album_id=data["album"], season_index=2))
            self.assertTrue(page["warning"])
            self.assertEqual(page["seasons"], [data["current"]])
        run = Mock()
        single = rank.details("ohg", run, data["current"], {})
        self.assertEqual(len(single["seasons"]), 1)
        self.assertFalse(single["warning"])
        run.assert_not_called()

    def test_batch_checks_all_targets_and_disambiguates_names(self):
        first, second, unavailable = season_page()["seasons"]
        with tempfile.TemporaryDirectory() as root:
            for choices, active in (([first, second], {SID}), ([first, first], set()), ([unavailable], set())):
                with self.assertRaises(ValueError):
                    download.plan_seasons(choices, "best", root, active)
            path = Path(root) / "测试_第2季_best.mp4"
            path.write_bytes(b"existing")
            with self.assertRaisesRegex(ValueError, "文件名冲突"):
                download.plan_seasons([first, second], "best", root, set())
            self.assertEqual(path.read_bytes(), b"existing")
            same_title = [dict(first, title="同剧"), dict(second, title="同剧")]
            result = download.plan_seasons(same_title, "720p", root, set())
            self.assertEqual([download._target_name(s, "720p") for s in result],
                             ["同剧_第1季_720p.mp4", "同剧_第2季_720p.mp4"])
            result = download.plan_seasons([first, dict(second, title=first["title"], index=1)], "720p", root, set())
            self.assertNotEqual(result[0]["title"], result[1]["title"])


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
    from PySide6.QtCore import QSettings, Qt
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
        self.settings = QSettings(str(self.root / "details.ini"), QSettings.IniFormat)
        settings = patch("hg_details.QSettings", return_value=self.settings)
        settings.start()
        self.addCleanup(settings.stop)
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
        (self.win.detail if self.win.on_details() else self.view).poll()
        self.app.processEvents()

    def test_open_from_ranking_and_return_without_starting_tasks(self):
        self.win.show_rank()
        self.send(type="ranking", page=rank.normalise(sample()))
        row = self.view.view.visualRect(self.view.rows.index(0))
        QTest.mouseClick(self.view.view.viewport(), Qt.LeftButton, pos=row.center())
        self.assertTrue(self.win.on_details())
        self.assertEqual(self.requests[-1].config, dict(operation="details", id=SID))
        old = self.requests[-1]
        self.win.close_current()
        self.assertTrue(old.cancel.is_set())
        self.assertTrue(self.win.on_rank())
        QTest.keyClick(self.view.view, Qt.Key_Right)
        old.results.put(dict(type="details", page=season_page()))
        self.send(type="error")
        d = self.win.detail
        self.assertFalse(d.start.isEnabled())
        d.reload.click()
        self.send(type="details", page=season_page())
        self.assertEqual(d.title.text(), "测试第二季")
        self.assertIn("故事", d.description.text())
        self.assertIn("已出 2 季", d.stats.text())
        self.assertEqual(self.win.stack.count(), 1)
        d.return_button.click()
        self.assertTrue(self.win.on_rank())

    def test_multi_season_download_reuses_full_draft_and_keeps_settings(self):
        draft = self.win.stack.currentWidget()
        draft.ready_from_rank(dict(id=SID, title="测试第二季", count=9))
        draft._details.click()
        self.send(type="details", page=season_page())
        d = self.win.detail
        self.assertEqual([c.isChecked() for c in d.checks], [False, True, False])
        self.assertFalse(d.checks[2].isEnabled())
        d.all.click()
        self.assertIn("16 集", d.summary.text())
        d.all.click()
        self.assertFalse(d.start.isEnabled())
        d.all.click()
        d.directory.clear()
        d.start.click()
        self.assertTrue(d.error.isVisible())
        self.assertFalse(self.win.busy())
        d.directory.setText(str(self.root))
        d.quality.setCurrentIndex(d.quality.findData("720p"))
        d.start.click()
        self.assertFalse(self.win.on_details())
        self.assertEqual(len(self.win.busy()), 2)
        self.assertEqual(self.win.stack.count(), 2)
        self.assertIsNot(self.win.stack.currentWidget(), draft)
        for p in self.win.busy():
            p._service.download.assert_called_once_with(p._series, "", "720p", str(self.root))
            p._operation = None
        self.assertEqual(self.win.stack.currentWidget()._series["title"], "测试第一季")

    def test_manual_link_deduplication_persistence_and_refresh(self):
        page = season_page()
        self.win.resize(390, 370)
        self.win.show_details(page["current"])
        self.send(type="details", page=page)
        d = self.win.detail
        d.link.click()
        d.url.setText("https://novelquickapp.com/s/test/")
        d.attach.click()
        self.send(type="resolved", series=page["current"])
        self.assertIn("已在", d.error.text())
        extra = dict(id=str(int(SID)+4), title="外传", count=15, unrelated="omitted")
        d.attach.click()
        self.send(type="resolved", series=extra)
        self.assertEqual(len(d.checks), 4)
        self.assertNotIn("omitted", self.settings.value(d.key))
        self.assertNotIn("https", self.settings.value(d.key))
        d.reload.click()
        self.send(type="details", page=page)
        self.assertEqual(d.checks[-1].item["title"], "外传")
        self.assertLess(d.start.geometry().right(), d.width())
        d.unlink(extra["id"])
        self.assertEqual(len(d.checks), 3)
        self.assertEqual(self.settings.value(d.key), "[]")

    def test_real_scheduler_orders_seasons_and_preserves_custom_selection(self):
        scheduler = download.DownloadScheduler()
        self.win._factory = lambda emit: download.DownloadService(emit, scheduler)
        page = season_page()
        draft = self.win.stack.currentWidget()
        draft.ready_from_rank(page["current"])
        draft._episodes.setText("2,4")
        draft._directory.setText(str(self.root))
        draft._details.click()
        self.send(type="details", page=page)
        d = self.win.detail
        d.all.click()
        started = queue.Queue()

        def worker(*args):
            child = Mock(events=queue.Queue())
            child.send.side_effect = lambda line: started.put((json.loads(line), child))
            child.wait.return_value = 0
            context = Mock()
            context.__enter__ = Mock(return_value=child)
            context.__exit__ = Mock(return_value=False)
            return context

        with patch("hg_process.WorkerProcess", worker):
            d.start.click()
            first, child = started.get(timeout=3)
            self.app.processEvents()
            self.assertEqual(first["episodes"], list(range(1, 8)))
            self.assertEqual(first["series"]["id"], page["seasons"][0]["id"])
            self.assertEqual(first["series"]["index"], 1)
            self.assertEqual(len(self.win.busy()), 2)
            self.assertIn("queued", [p._phase for p in self.win.busy()])
            self.assertEqual(draft._episodes.text(), "2,4")
            self.assertEqual(draft._phase, "ready")
            self.win.show_details(page["current"])
            self.send(type="details", page=page)
            self.assertFalse(d.all.isEnabled())
            child.events.put({"type": "state", "state": "merging"})
            second, other = started.get(timeout=3)
            self.assertEqual(second["episodes"], list(range(1, 10)))
            self.assertEqual(second["series"]["id"], SID)
            self.assertEqual(second["series"]["index"], 2)
            child.events.put(None)
            other.events.put(None)
            end = time.monotonic() + 3
            while self.win.busy() and time.monotonic() < end:
                self.app.processEvents()
                time.sleep(.01)
            self.assertFalse(self.win.busy())
            self.assertTrue(d.all.isEnabled())
            self.assertEqual(self.win.caption.text(), "剧集详情")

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
