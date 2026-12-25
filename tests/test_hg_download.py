from __future__ import annotations

import io
import json
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import hg_download as hg
from hg_process import WorkerProcess
from hg_skill import SkillError

SERIES = {"id": "7711286992130018329", "title": "测试剧集", "count": 5}


def fake_catalog(count):
    return {n: {"series_id": SERIES["id"], "episode_id": str(1000+n), "number": n,
                "quality": "best", "expected": None} for n in range(1, count+1)}


def fake_inspect(path, probe, encoder, expected=None):
    data = hg.integrity.fingerprint(path)
    return {**data, "video": data["sha256"], "audio": "same", "duration": 30}


class LinkTests(unittest.TestCase):
    def test_info_preserves_season_number_without_changing_display_title(self):
        info = dict(id=SERIES["id"], title="全球终考", episode_count=310, season_index="03")
        run = Mock(return_value=subprocess.CompletedProcess([], 0, json.dumps(info), ""))
        result = hg.resolve_id(SERIES["id"], "ohg", run=run)
        self.assertEqual(result["title"], "全球终考")
        self.assertEqual(hg._target_name(result, "1080p"), "全球终考_第3季_1080p.mp4")

    def test_share_text_and_video_page_resolve_to_checked_series(self):
        short = "https://novelquickapp.com/s/Example/"
        page = "https://novelquickapp.com/hongguo/ug/pages/video-animation-share?video_id=7711286992130018329&vid=7711286992130018432"
        fetcher = Mock(return_value=(page, "{}"))
        runner = Mock(return_value=subprocess.CompletedProcess([], 0, json.dumps({
            "id": SERIES["id"], "title": SERIES["title"], "episode_count": SERIES["count"]}), ""))
        for source in (f"打开红果👉{short}\n免费看", page):
            self.assertEqual(hg.resolve_link(source, Path("ohg.exe"), fetcher=fetcher, run=runner), SERIES)
            runner.assert_called_with([Path("ohg.exe"), "info", SERIES["id"], "--json"], timeout=45)

    def test_bad_urls_and_redirects_rejected_before_access(self):
        for url in ("http://novelquickapp.com/a", "https://novelquickapp.com.evil.example/a",
                    "https://novelquickapp.com@other.example/a", "https://novelquickapp.com:404/a",
                    "https://novelquickapp.com/a https://novelquickapp.com/b"):
            self.assertRaises(SkillError, hg._share_url, url)
        with self.assertRaises(SkillError):
            hg._RedfruitRedirect().redirect_request(None, None, 302, "", {}, "https://127.0.0.1/x")
        fetch = Mock(return_value=("https://novelquickapp.com/video", '{"title":"not enough"}'))
        run = Mock()
        with self.assertRaises(SkillError):
            hg.resolve_link("https://novelquickapp.com/video", Path("ohg.exe"), fetcher=fetch, run=run)
        run.assert_not_called()

    def test_explicit_series_id_wins_over_video_id(self):
        fetch = lambda _: (f"https://novelquickapp.com/?video_id=7711286992130018432&series_id={SERIES['id']}", "{}")
        run = Mock(return_value=subprocess.CompletedProcess([], 0, json.dumps({
            "id": SERIES["id"], "title": SERIES["title"], "episode_count": SERIES["count"]}), ""))
        target = hg.resolve_link("https://novelquickapp.com/video", Path("ohg.exe"), fetcher=fetch, run=run)
        self.assertEqual(target, SERIES)
        run.assert_called_once_with([Path("ohg.exe"), "info", SERIES["id"], "--json"], timeout=45)

    def test_reject_id_that_would_be_interpreted_as_cli_option(self):
        fetcher = lambda _: ("https://novelquickapp.com/?video_id=--help", "{}")
        run = Mock()
        with self.assertRaises(SkillError):
            hg.resolve_link("https://novelquickapp.com/video", Path("ohg.exe"), fetcher=fetcher, run=run)
        run.assert_not_called()


class TaskTests(unittest.TestCase):
    def test_movie_names_normalize_season_suffix_and_keep_quality(self):
        for title, index, expected in [
            ("普通短剧", None, "普通短剧"),
            ("第一季的故事", 0, "第一季的故事"),
            ("全球终考第一季", 1, "全球终考_第1季"),
            ("全球终考_第03季", None, "全球终考_第3季"),
            ("全球终考（第 2 季）", 3, "全球终考_第3季"),
            ("万妖图录传第十六季", None, "万妖图录传_第16季"),
            ("测试 第十季", None, "测试_第10季"),
            ("测试【第二十季】", None, "测试_第20季"),
            ("剧名:副标题", 2, "剧名_副标题_第2季"),
            ("CON", None, "红果_CON"),
        ]:
            with self.subTest(title=title):
                series = hg.series_record(SERIES["id"], title, 5, index)
                self.assertEqual(hg._target_name(series, "720p"), expected + "_720p.mp4")

    def test_episode_selection(self):
        self.assertEqual(hg.episode_numbers("  ", 3), [1, 2, 3])
        self.assertEqual(hg.episode_numbers("5,1-3，2", 5), [1, 2, 3, 5])
        for invalid in ("0", "3-1", "1-9", "-3", " 2, ", "2.5", "4-foo"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                hg.episode_numbers(invalid, 5)

    def test_progress_does_not_count_cache_or_pause_as_rate(self):
        meter = hg._Progress([1, 2, 3, 4], {1: 3_000})
        self.assertIsNone(meter.event()["estimated_total"])
        self.assertIsNone(meter.event()["speed"])
        meter.record({2: 1000, 3: 2000}, 2.0)
        self.assertEqual(meter.event()["speed"], 1500)
        self.assertEqual(meter.event()["downloaded"], 6000)
        self.assertEqual(meter.event()["eta"], 1.0)
        self.assertEqual(meter.event()["estimated_total"], 8000)
        self.assertIsNone(meter.event(paused=True)["eta"])
        self.assertIsNone(meter.event(paused=True)["speed"])
        meter.record({4: 1349}, 2.0)
        self.assertEqual(meter.event()["estimated_total"], 7349)
        self.assertEqual(meter.event()["eta"], 0.0)

    def test_pause_finishes_at_boundary_and_resumes(self):
        stream = queue.Queue()
        class Commands:
            def __iter__(self):
                return iter(stream.get, b"")
        control = hg._Control(Commands())
        stream.put(b"pause\n")
        with control.condition:
            self.assertTrue(control.condition.wait_for(lambda: control.paused, timeout=3))
        events = queue.Queue()
        finished = threading.Event()
        def boundary():
            control.boundary(events.put, hg._Progress([1], {}))
            finished.set()
        thread = threading.Thread(target=boundary, daemon=True)
        thread.start()
        self.assertEqual(events.get(timeout=3)["state"], "paused")
        self.assertFalse(finished.is_set())
        stream.put(b"resume\n")
        stream.put(b"")
        self.assertTrue(finished.wait(3))
        self.assertEqual(events.get(timeout=3)["type"], "progress")
        self.assertEqual(events.get(timeout=3)["state"], "downloading")

    def test_malformed_uncommitted_files_do_not_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            stage = path / "stage"
            stage.mkdir()
            clip = stage / hg._filename(2)
            clip.write_bytes(b"abcd")
            rows = f"2\t{clip}\t3\n1\t{clip}\t4\n2\t{path / clip.name}\t4\n"
            self.assertEqual(hg._reported_sizes(rows, [1, 2], stage), {})
            self.assertEqual(hg._reported_sizes(rows + f"2\t{clip}\t4\n", [1, 2], stage), {2: 4})
            inspection = patch.object(hg.integrity, "inspect_clip", fake_inspect)
            inspection.start()
            self.addCleanup(inspection.stop)
            manifest = hg._Manifest(path, fake_catalog(2), "probe", "encoder")
            self.assertIsNone(manifest.valid(2))
            manifest.commit_batch({2: (clip, manifest.inspect(2, clip))})
            self.assertEqual(hg._Manifest(path, fake_catalog(2), 'probe', 'encoder').valid(2), 4)
            manifest.path(2).write_bytes(b"dcba")
            self.assertIsNone(hg._Manifest(path, fake_catalog(2), 'probe', 'encoder').valid(2))

    def test_missing_clip_never_merges_then_resume_orders_selection(self):
        with tempfile.TemporaryDirectory(prefix="红果 中文 '路径 ") as tmp:
            directory = Path(tmp)
            config = {"series": SERIES, "episodes": [1, 3, 5], "quality": "best", "directory": tmp}
            attempted = []
            omit = {3}
            def downloader(args, **kwargs):
                selection = [int(x) for x in args[args.index("--episodes") + 1].split(",")]
                stage = Path(args[args.index("--dir") + 1])
                attempted.extend(selection)
                rows = []
                for number in selection:
                    if number not in omit:
                        path = stage / hg._filename(number)
                        data = f"clip {number}".encode()
                        path.write_bytes(data)
                        rows.append(f"{number}\t{path}\t{len(data)}")
                return subprocess.CompletedProcess(args, 0, "\n".join(rows), "")
            def merge(inputs, output, *, on_stage, numbers):
                self.assertEqual(numbers, [1, 3, 5])
                self.assertEqual([p.name for p in inputs], [hg._filename(n) for n in config["episodes"]])
                output.write_bytes(b"verified")
            merge_mock = Mock(side_effect=merge)
            publisher = types.SimpleNamespace(merge_episodes=merge_mock)
            control = hg._Control([])
            events = []
            with patch.dict(sys.modules, {"hg_media": publisher}), patch.object(hg, "_run", downloader), patch.object(hg.integrity, "inspect_clip", fake_inspect), patch.object(hg, "_catalog", return_value=fake_catalog(5)), patch.object(hg.time, "sleep"):
                with self.assertRaisesRegex(SkillError, "第 3 集未完成"):
                    hg._export(config, events.append, control, Path("ohg.exe"), "ffprobe")
                merge_mock.assert_not_called()
                self.assertFalse(list(directory.glob("*.mp4")))
                self.assertEqual(attempted, [1, 3, 5, 3, 3])
                omit.clear()
                attempted.clear()
                hg._export(config, events.append, control, Path("ohg.exe"), "ffprobe")
                self.assertEqual(attempted, [3])
            final = events[-1]
            self.assertEqual(final["type"], "publish")
            output = Path(final["path"])
            self.assertFalse(output.exists())
            hg._publish(Path(final["staged"]), output)
            self.assertEqual(output.read_bytes(), b"verified")

    def test_publishing_never_overwrites_existing_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            stage.mkdir()
            source = stage / "candidate.mp4"
            target = Path(tmp) / "成片.mp4"
            source.write_bytes(b"new")
            target.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                hg._publish(source, target)
            self.assertEqual(target.read_bytes(), b"existing")
            self.assertEqual(source.read_bytes(), b"new")


class ParallelTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.manifest = hg._Manifest(Path(folder.name), fake_catalog(50), "probe", "encoder")
        inspection = patch.object(hg.integrity, "inspect_clip", fake_inspect)
        inspection.start()
        self.addCleanup(inspection.stop)
        self.events = []
        self.control = hg._Control([])

    def transfer(self, n, run):
        numbers = list(range(1, n + 1))
        with patch.object(hg, "_run", run), patch.object(hg.time, "sleep"):
            hg._download_missing(numbers, self.manifest, hg._Progress(numbers, {}), self.control,
                                 self.events.append, "ohg", "ffprobe", SERIES["id"], "best")

    @staticmethod
    def clips(args, missing=(), error=""):
        stage = Path(args[args.index("--dir") + 1])
        rows = []
        for number in args[args.index("--episodes") + 1].split(","):
            if int(number) in missing:
                continue
            path = stage / hg._filename(int(number))
            path.write_bytes(int(number).to_bytes(4, "little"))
            rows.append(f"{number}\t{path}\t4")
        return subprocess.CompletedProcess(args, int(bool(error)), "\n".join(rows), error)

    def test_concurrent_batches_refill_during_validation_and_commit_once(self):
        barrier = threading.Barrier(hg.MAX_BATCHES)
        refill = threading.Event()
        count = hg.MAX_BATCHES * hg.BATCH_SIZE
        def download(args, **kwargs):
            first = int(args[args.index("--episodes") + 1].split(",")[0])
            if first <= count:
                barrier.wait(5)
            else:
                refill.set()
            return self.clips(args)
        original = hg._check_clip
        def check(*args):
            self.assertTrue(refill.wait(5))
            return original(*args)
        with patch.object(hg, "_check_clip", check), patch.object(hg.os, "fsync") as sync:
            self.transfer(count + 1, download)
        self.assertEqual(sync.call_count, hg.MAX_BATCHES + 1)
        self.assertEqual(self.events[-1]["downloaded"], 4 * (count + 1))
        manifest = hg._Manifest(self.manifest.directory, fake_catalog(50), "probe", "encoder")
        self.assertTrue(all(manifest.valid(n) == 4 for n in range(1, count + 2)))

    def test_disk_full_stops_without_retry_and_preserves_valid_clip(self):
        run = Mock(side_effect=lambda args, **kwargs: self.clips(args, (2,), "No space left on device"))
        with self.assertRaisesRegex(SkillError, "空间不足"):
            self.transfer(2, run)
        run.assert_called_once()
        self.assertEqual(self.manifest.valid(1), 4)
        self.assertIsNone(self.manifest.valid(2))

    def test_network_retry_only_requests_missing_clips(self):
        selections = []
        def download(args, **kwargs):
            selections.append(args[args.index("--episodes") + 1])
            if len(selections) == 1:
                return self.clips(args, (2,), "connection timeout")
            return self.clips(args)
        self.transfer(3, download)
        self.assertEqual(selections, ["1,2,3", "2"])
        self.assertEqual(self.events[-1]["done"], 3)

    def test_timeout_retries_bounded_and_no_unverified_files_committed(self):
        run = Mock(side_effect=subprocess.TimeoutExpired("ohg", 300))
        with self.assertRaisesRegex(SkillError, "网络"):
            self.transfer(1, run)
        self.assertEqual(run.call_count, hg.MAX_RETRIES + 1)
        self.assertEqual(self.manifest.records, {})

    def test_pausing_drains_running_batches_before_resuming(self):
        count = hg.MAX_BATCHES * hg.BATCH_SIZE
        barrier = threading.Barrier(hg.MAX_BATCHES)
        def download(args, **kwargs):
            if int(args[args.index("--episodes") + 1].split(",")[0]) <= count:
                barrier.wait(5)
                self.control.paused = True
            else:
                self.assertFalse(self.control.paused)
            return self.clips(args)
        def resume(emit, progress):
            self.assertEqual(len(progress.completed), count)
            self.control.paused = False
        with patch.object(self.control, "boundary", side_effect=resume) as boundary:
            self.transfer(count + 1, download)
            boundary.assert_called_once()


class SchedulerTests(unittest.TestCase):
    def test_resolution_bypasses_queue_and_pending_cancel_never_starts(self):
        scheduler = hg.DownloadScheduler()
        events = [queue.Queue() for _ in range(4)]
        services = [hg.DownloadService(q.put, scheduler) for q in events]
        running, cancelled, next_job, resolver = services
        children = queue.Queue()
        class Child:
            def __init__(self, *_):
                self.events = queue.Queue()
            def __enter__(self):
                return self
            def __exit__(self, *_):
                pass
            def send(self, line):
                children.put((json.loads(line), self))
            def wait(self):
                return 0
            def stop(self):
                pass
        with patch("hg_process.WorkerProcess", Child):
            running.download(SERIES, "1", "best", ".")
            _, first = children.get(timeout=3)
            cancelled.download(SERIES, "2", "best", ".")
            next_job.download(SERIES, "3", "720p", ".")
            self.assertEqual(events[1].get(timeout=3)["state"], "queued")
            self.assertEqual(events[2].get(timeout=3)["state"], "queued")
            cancelled.cancel()
            self.assertEqual(events[1].get(timeout=3)["outcome"], "cancelled")
            resolver.resolve("https://novelquickapp.com/s/Example/")
            config, parse = children.get(timeout=3)
            self.assertEqual(config["operation"], "resolve")
            parse.events.put({"type": "resolved", "series": SERIES})
            parse.events.put(None)
            self.assertEqual(events[3].get(timeout=3)["state"], "resolving")
            self.assertEqual(events[3].get(timeout=3)["type"], "resolved")
            self.assertTrue(running.busy)
            first.events.put({"type": "state", "state": "merging"})
            config, second = children.get(timeout=3)
            self.assertEqual(config["episodes"], [3])
            self.assertTrue(running.busy)
            first.events.put(None)
            second.events.put(None)
            for i in (0, 2):
                while events[i].get(timeout=3)["type"] != "finished":
                    pass
            self.assertFalse(any(service.busy for service in services))

    def test_same_cache_waits_until_first_worker_exits_even_on_failure(self):
        scheduler = hg.DownloadScheduler()
        ready = threading.Event()
        config = {"series": SERIES, "quality": "best"}
        first, second = [hg._Operation(config, "queued") for _ in range(2)]
        self.assertTrue(scheduler.submit(first, lambda op: None))
        self.assertFalse(scheduler.submit(second, lambda op: ready.set()))
        scheduler.release(first)
        self.assertFalse(ready.is_set())
        scheduler.release(first, finished=True)
        self.assertTrue(ready.wait(3))
        scheduler.release(second, finished=True)


class WorkerTests(unittest.TestCase):
    def test_cancel_at_each_stage_does_not_publish_late_output(self):
        for stage in ("downloading", "merging", "verifying"):
            with self.subTest(stage=stage), patch("hg_process.WorkerProcess") as factory, \
                    patch.object(hg, "_publish") as publish:
                child = factory.return_value.__enter__.return_value
                child.events = queue.Queue()
                child.events.put({"type": "state", "state": stage})
                child.events.put({"type": "publish", "staged": "partial", "path": "final"})
                child.events.put(None)
                events = []
                def receive(event):
                    events.append(event)
                    if event.get("state") == stage:
                        service.cancel()
                service = hg.DownloadService(receive)
                operation = hg._Operation({"operation": "download"}, "downloading")
                service._active = operation
                service._execute(operation)
                child.stop.assert_called_once()
                publish.assert_not_called()
                self.assertEqual(events[-1]["outcome"], "cancelled")

    def test_child_failure_after_publish_event_never_releases_output(self):
        with patch("hg_process.WorkerProcess") as factory, patch.object(hg, "_publish") as publish:
            child = factory.return_value.__enter__.return_value
            child.events = queue.Queue()
            child.events.put({"type": "publish", "staged": "partial", "path": "final"})
            child.events.put(None)
            child.wait.return_value = 1
            events = []
            service = hg.DownloadService(events.append)
            service._execute(hg._Operation({"operation": "download"}, "verifying"))
            publish.assert_not_called()
            self.assertEqual(events[-1]["outcome"], "failed")

    def test_worker_waits_for_gate_and_cancel_reaps_subprocess_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "fake_worker.py"
            script.write_text("""import json, subprocess, sys
sys.stdin.readline()
child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
print(json.dumps({'type': 'pid', 'value': child.pid}), flush=True)
child.wait()
""", encoding="utf-8")
            with WorkerProcess(script) as process:
                with self.assertRaises(queue.Empty):
                    process.events.get(timeout=.1)
                process.send("start")
                self.assertGreater(process.events.get(timeout=5)["value"], 0)
                if process.job is not None:
                    self.assertGreaterEqual(process.job.active(), 2)
                process.stop()
                self.assertIsNotNone(process.process.poll())
                if process.job is not None:
                    self.assertEqual(process.job.active(), 0)


if __name__ == "__main__":
    unittest.main()
