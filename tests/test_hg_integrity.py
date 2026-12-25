"""Offline end-to-end checks with synthetic tracks and a deterministic ohg transport."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import hg_download as download
import hg_integrity as guard
import hg_media as media
import hg_skill as cli

SID = "770000000000001"
SERIES = {"id": SID, "title": "样本", "count": 5}


def listing():
    return {"items": [{"number": n, "id": f"vid{n}", "series_id": SID, "duration_seconds": 1,
                       "cover_url": "omitted"} for n in range(1, 6)], "has_more": False}


class StreamHashTests(unittest.TestCase):
    video, audio = "a" * 64, "b" * 64
    header = "#format: stream checksums\n#version: 2\n#hash: SHA256\n"
    rows = f"0,    21044341, {video}\n1,     2734754, {audio}\n"

    def test_both_formats_produce_identical_cache_keys(self):
        old = f"0,v,SHA256={self.video}\n1,a,SHA256={self.audio}\n"
        new = self.header + f"#extradata 0, 204, {'c' * 64}\n#stream#, size, hash\n" + self.rows
        for output in (old, new, new.replace("\n", "\r\n")):
            self.assertEqual(guard._stream_hashes(output.encode()), {"v": self.video, "a": self.audio})

    def test_invalid_fingerprints_are_rejected(self):
        for output in (self.header + self.rows.splitlines()[0], self.header + self.rows * 2,
                       self.header + self.rows.replace("\n1,", "\n0,"),
                       self.header + self.rows.replace("2734754", "0"),
                       self.header + self.rows.replace(self.audio, hashlib.sha256(b"").hexdigest()),
                       self.header + self.rows[:-2], self.rows,
                       self.header.replace("SHA256", "SHA512") + self.rows,
                       self.header.replace("version: 2", "version: 3") + self.rows):
            with self.subTest(output=output), self.assertRaises(guard.SkillError):
                guard._stream_hashes(output.encode())


class CatalogueTests(unittest.TestCase):
    def test_stale_season_total_requires_matching_info_and_complete_catalogue(self):
        for old, actual in ((786, 784), (311, 310), (4, 5)):
            with self.subTest(old=old, actual=actual):
                series = dict(SERIES, count=old)
                body = dict(has_more=False, items=[dict(number=i, id=f"v{i}", series_id=SID)
                                                  for i in range(1, actual + 1)])
                info = dict(id=SID, title="样本", episode_count=actual)
                responses = [subprocess.CompletedProcess([], 0, json.dumps(payload), "") for payload in (body, info)]
                with patch.object(download, "_run", side_effect=responses):
                    rows = download._catalog("ohg", series, "best", full=True)
                self.assertEqual(sorted(rows), list(range(1, actual + 1)))
                with patch.object(download, "_run", side_effect=responses) as run:
                    with self.assertRaises(guard.SkillError):
                        download._catalog("ohg", series, "best")
                    run.assert_called_once()

    def test_no_truncation_on_real_gap_partial_page_or_wrong_identity(self):
        for reason in ("gap", "partial", "wrong_id", "different_count", "duplicate", "unverified", "empty"):
            with self.subTest(reason=reason):
                body = listing()
                body["items"].pop(2 if reason == "gap" else -1)
                info = dict(id=SID, title="样本", episode_count=4)
                if reason == "partial":
                    body["has_more"] = True
                if reason == "wrong_id":
                    info["id"] = str(int(SID) + 1)
                if reason == "different_count":
                    info["episode_count"] = 5
                if reason == "duplicate":
                    body["items"][1]["id"] = body["items"][0]["id"]
                if reason == "unverified":
                    body.pop("has_more")
                if reason == "empty":
                    body["items"].clear()
                responses = [subprocess.CompletedProcess([], 0, json.dumps(payload), "") for payload in (body, info)]
                with patch.object(download, "_run", side_effect=responses), self.assertRaises(guard.SkillError):
                    download._catalog("ohg", SERIES, "best", full=True)

    def test_invalid_or_incomplete_list(self):
        for changes in ({"id": ""}, {"series_id": "wrong"}, {"id": "vid1"},
                        {"number": 1}, {"number": 5.5}, {"number": 7}):
            body = listing()
            body["items"][-1].update(changes)
            with self.subTest(changes=changes), self.assertRaises(guard.SkillError):
                guard.catalog(body, SID, 5, "best")
        body = listing()
        body["items"].pop(2)
        with self.assertRaisesRegex(guard.SkillError, "第 3 集"):
            guard.catalog(body, SID, 5, "best")

    def test_duration_and_private_fields(self):
        body = listing()
        body["items"][1]["duration_seconds"] = 0
        result = guard.catalog(body, SID, 5, "720p")
        self.assertNotIn("cover_url", result[1])
        self.assertEqual(result[1]["quality"], "720p")
        self.assertIsNone(result[2]["expected"])
        self.assertIsNotNone(guard.short_warning(2, {**result[2], "duration": 10}))
        self.assertIsNone(guard.short_warning(1, {**result[1], "duration": 1}))

    def test_content_and_transport_failures_share_retry_budget(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        manifest = download._Manifest(Path(root.name), guard.catalog(listing(), SID, 5, "best"), "probe", "encoder")
        calls = []
        def fake(ohg, sid, quality, stage, batch):
            calls.append(batch)
            if len(calls) == 2:
                return subprocess.CompletedProcess([], 1, "", "timeout"), {}
            return subprocess.CompletedProcess([], 0, "", ""), {1: 1}
        with patch.object(download, "_fetch_batch", fake), patch.object(download.time, "sleep"), \
                patch.object(manifest, "inspect", side_effect=guard.SkillError("异常时长")):
            with self.assertRaisesRegex(guard.SkillError, "重试上限"):
                download._download_missing([1], manifest, download._Progress([1], {}), download._Control([]),
                                           lambda event: None, "ohg", "probe", SID, "best")
        self.assertEqual(len(calls), 3)
        self.assertFalse(manifest.records)

    def test_long_series_padding(self):
        with tempfile.TemporaryDirectory() as folder:
            clip = Path(folder) / "第0001集.mp4"
            clip.write_bytes(b"clip")
            self.assertEqual(download._reported_sizes(f"1\t{clip}\t4", [1], clip.parent), {1: 4})
            self.assertTrue((clip.parent / "第001集.mp4").exists())

    def test_gap_ambiguous_names_and_numeric_order(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            for name in ("第10集", "第2集", "第01集"):
                (path / f"{name}.mp4").touch()
            with self.assertRaisesRegex(guard.SkillError, "缺少第 3、4"):
                guard.local_selection(path, "", download.episode_numbers)
            self.assertEqual(list(guard.local_selection(path, "10,1,2", download.episode_numbers)), [1, 2, 10])
            (path / "02.mp4").touch()
            with self.assertRaisesRegex(guard.SkillError, "多个"):
                guard.local_selection(path, "", download.episode_numbers)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "2026年的故事.mp4").touch()
            with self.assertRaisesRegex(guard.SkillError, "无法确认集号"):
                guard.local_selection(Path(folder), "", download.episode_numbers)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.source = Path(temp.name)
        for n in range(1, 6):
            # Identical audio and first frames, different full video tracks.
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=96x64:r=24:d=1",
                            "-f", "lavfi", "-i", "sine=duration=1",
                            "-vf", f"drawbox=x={n*10}:y=12:w=8:h=8:color=white:t=fill:enable='gt(t,0.2)'",
                            "-c:v", "libx264", "-c:a", "aac", cls.source / download._filename(n)], check=True)
        cls.repacked = cls.source / "repacked.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-i", cls.source / download._filename(1),
                        "-c", "copy", "-metadata", "title=altered", cls.repacked], check=True)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="红果 测试' ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "成片.mp4"
        self.raw = self.root / "raw"
        self.raw.mkdir()
        self.events = []
        self.requests = []
        self.body = listing()
        self.sources = {}
        self.config = {"series": SERIES, "episodes": [1, 3, 5], "quality": "best", "directory": str(self.root)}
        self.args = argparse.Namespace(src=str(self.raw), raw=str(self.raw), title="测试", input=SID,
                                       episodes="1,3,5", jobs=4, out=str(self.out), quality="best",
                                       full=False, no_chapters=False, h264=False)
        self.cache = self.root / ".hongguo-cache" / "v2" / (SID + "-best")
        for p in (patch.object(download, "_run", self.transport), patch.object(download.time, "sleep")):
            p.start()
            self.addCleanup(p.stop)

    def transport(self, args, **kwargs):
        if args[1] == "info":
            info = dict(id=SID, title="样本", episode_count=5)
            return subprocess.CompletedProcess(args, 0, json.dumps(info), "")
        if args[1] == "episodes":
            return subprocess.CompletedProcess(args, 0, json.dumps(self.body), "")
        self.assertEqual(args[1], "download")
        batch = list(map(int, args[args.index("--episodes")+1].split(",")))
        self.requests.append(batch)
        stage = Path(args[args.index("--dir")+1])
        rows = []
        for n in batch:
            src = self.sources.get(n, self.source / download._filename(n))
            dst = stage / download._filename(n)
            shutil.copyfile(src, dst)
            rows.append(f"{n}\t{dst}\t{dst.stat().st_size}")
        return subprocess.CompletedProcess(args, 0, "\n".join(rows), "")

    def export(self):
        download._export(self.config, self.events.append, download._Control([]), Path("ohg"), cli.ffprobe())
        event = self.events[-1]
        self.assertEqual(event["type"], "publish")
        return Path(event["staged"])

    def titles(self, path):
        info = media._probe(cli.ffprobe(), path, "chapter_tags=title")
        return [c["tags"]["title"] for c in info.get("chapters", [])]

    def test_reconciled_season_uses_correct_progress_chapters_and_recheck(self):
        self.config.update(series=dict(SERIES, count=7, index=3), episodes=list(range(1, 8)), full_series=True)
        path = self.export()
        self.assertEqual(path.name, "样本_第3季_best.mp4")
        self.assertEqual(Path(self.events[-1]["path"]), self.root.resolve() / path.name)
        self.assertEqual(self.titles(path), [f"第{i:03d}集" for i in range(1, 6)])
        self.assertEqual(self.requests, [[1, 2, 3, 4, 5]])
        self.assertEqual([e["count"] for e in self.events if e["type"] == "catalog"], [5])
        self.assertEqual([e["total"] for e in self.events if e["type"] == "progress"], [5, 5])
        logs = "\n".join(e.get("message", "") for e in self.events)
        for detail in ("预期 7 集", "返回 5 条", "单季详情 5 集", "预期 5 集", "校验入库 5 集", "合并与体检通过"):
            self.assertIn(detail, logs)
        self.assertNotIn("cover_url", logs)

    def test_cache_migration_tampering_and_identity(self):
        old = self.cache.parent.parent / (SID + "-best")
        old.mkdir(parents=True)
        (old / "completed.json").write_bytes(b"old")
        staged = self.export()
        self.assertEqual(staged.name, "样本_best.mp4")
        self.assertEqual(self.titles(staged), ["第001集", "第003集", "第005集"])
        self.assertEqual(self.requests, [[1, 3, 5]])
        self.assertEqual((old / "completed.json").read_bytes(), b"old")
        self.assertNotIn("cover_url", (self.cache / "completed.json").read_text("utf-8"))
        self.export()
        self.assertEqual(len(self.requests), 1)
        (self.cache / "episodes" / download._filename(3)).write_bytes(b"invalid")
        self.body["items"][4]["id"] = "revision2"
        self.export()
        self.assertEqual(self.requests[-1], [3, 5])

    def test_remux_duplicate_blocks_and_only_involved_are_retried(self):
        self.sources[3] = self.repacked
        with self.assertRaisesRegex(guard.SkillError, "1、3.*完全相同"):
            self.export()
        self.assertEqual(self.requests, [[1, 3, 5], [1, 3], [1, 3]])
        self.assertFalse(any(e.get("done") == 3 or e["type"] == "publish" for e in self.events))
        self.assertEqual(list(json.loads((self.cache / "completed.json").read_text())["episodes"]), ["5"])

    def test_duplicate_against_cache_is_not_counted(self):
        self.config["episodes"] = [1]
        self.export()
        self.config["episodes"] = [1, 3]
        self.sources[3] = self.source / download._filename(1)
        with self.assertRaisesRegex(guard.SkillError, "完全相同"):
            self.export()
        self.assertEqual(self.requests, [[1], [3], [1, 3], [1, 3]])

    def test_wrong_duration_and_unknown_short_duration(self):
        self.body["items"][2]["duration_seconds"] = 90
        self.body["items"][0]["duration_seconds"] = 0
        with self.assertRaisesRegex(guard.SkillError, "预期 90 秒"):
            self.export()
        self.assertEqual(self.requests, [[1, 3, 5], [3], [3]])
        self.body["items"][2]["duration_seconds"] = 1
        self.export()
        self.assertEqual(self.requests[-1], [3])
        self.assertTrue(any("无参考时长" in e.get("message", "") for e in self.events))

    def test_unsupported_hash_format_stops_early_and_preserves_cache(self):
        self.config["episodes"] = [1]
        self.export()
        saved = (self.cache / "completed.json").read_bytes()
        with patch.object(guard, "_stream_hashes", side_effect=guard.StreamHashFormatError()):
            with self.assertRaisesRegex(guard.SkillError, "指纹格式"):
                self.export()
            self.assertEqual((self.cache / "completed.json").read_bytes(), saved)
            self.config["episodes"] = [2]
            with self.assertRaisesRegex(guard.SkillError, "第 2 集校验失败.*指纹格式"):
                self.export()
        self.assertEqual(self.requests, [[1], [2]])

    def test_catalog_change_prevents_publish(self):
        old = guard.catalog(self.body, SID, 5, "best")
        self.body["items"][2]["id"] = "changed"
        current = guard.catalog(self.body, SID, 5, "best")
        with patch.object(download, "_catalog", side_effect=[old, current]):
            with self.assertRaisesRegex(guard.SkillError, "信息改变"):
                self.export()
        self.assertFalse(any(event["type"] == "publish" for event in self.events))
        self.assertNotIn("3", json.loads((self.cache / "completed.json").read_text())["episodes"])

    def test_chapter_label_mismatch_blocks_publish(self):
        write = cli.write_chapters
        def rename(rows, meta, title):
            write(rows, meta, title)
            meta.write_text(meta.read_text("utf-8").replace("第003集", "第002集"), encoding="utf-8")
        with patch.object(cli, "write_chapters", rename):
            with self.assertRaisesRegex(guard.SkillError, "章节名称"):
                self.export()
        self.assertFalse(any(event["type"] == "publish" for event in self.events))

    def test_cli_new_skips_unselected_history(self):
        shutil.copyfile(self.repacked, self.raw / download._filename(2))
        info = dict(id=SID, title="样本", episode_count=5, season_index=2)
        with patch.object(cli, "ohg_json", return_value=info), patch.object(cli, "ohg_path", return_value="ohg"):
            cli.cmd_new(self.args)
        self.assertEqual(self.titles(self.out), ["第001集", "第003集", "第005集"])
        self.assertEqual(self.requests, [[1, 3, 5]])

    def test_default_name_prevents_overwrite_before_download(self):
        target = self.root / "样本_第2季_best.mp4"
        target.write_bytes(b"existing")
        self.config["series"] = dict(SERIES, index=2)
        with self.assertRaisesRegex(guard.SkillError, "同名成片"):
            self.export()
        self.args.out = None
        info = dict(id=SID, title="样本第二季", episode_count=5, season_index=2)
        with patch.object(cli, "ohg_json", return_value=info), patch.object(Path, "cwd", return_value=self.root):
            with self.assertRaisesRegex(guard.SkillError, "同名成片"):
                cli.cmd_new(self.args)
        self.assertEqual(target.read_bytes(), b"existing")
        self.assertEqual(self.requests, [])

    def test_local_merge_conversion_and_no_chapters(self):
        for n in [1, 3, 5]:
            shutil.copyfile(self.source / download._filename(n), self.raw / download._filename(n))
        self.args.h264 = self.args.no_chapters = self.args.full = True
        cli.cmd_merge(self.args)
        self.assertEqual(self.titles(self.out), [])
        with self.assertRaisesRegex(guard.SkillError, "同名"):
            cli.cmd_merge(self.args)

    def test_local_duplicate_blocks_before_publish(self):
        for n in [1, 3, 5]:
            shutil.copyfile(self.repacked, self.raw / download._filename(n))
        with self.assertRaisesRegex(guard.SkillError, "内容完全相同"):
            cli.cmd_merge(self.args)
        self.assertFalse(self.out.exists())

    def test_cache_cannot_reuse_stale_clear_directory(self):
        (self.raw / download._filename(1)).touch()
        old = self.root / "clear_raw"
        old.mkdir()
        shutil.copyfile(self.repacked, old / download._filename(1))
        self.args.episodes = "1"
        with self.assertRaisesRegex(guard.SkillError, "侧车"):
            cli.cmd_cache(self.args)
        self.assertFalse(self.out.exists())

    def test_full_check_failure_is_not_published(self):
        shutil.copyfile(self.repacked, self.raw / download._filename(1))
        self.args.episodes = "1"
        self.args.full = True
        with patch.object(cli, "verify", return_value=False):
            with self.assertRaisesRegex(guard.SkillError, "扩展体检"):
                cli.cmd_merge(self.args)
        self.assertFalse(self.out.exists())
