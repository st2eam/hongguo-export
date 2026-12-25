from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import hg_media, hg_skill


class TimelineTests(unittest.TestCase):
    def test_equal_presentation_timestamps_are_separated_by_minimum_native_tick(self):
        rate = hg_media._VIDEO_RATE
        prev_video = hg_media._PacketClock(0, rate - 1536, 0, rate, 30)
        next_video = hg_media._PacketClock(-1024, rate, 0, rate, 30)
        audio = hg_media._PacketClock(0, 42_000, 0, 42_000, 42)
        segments = [hg_media._Segment(0, 1_000_000, clock, audio) for clock in (prev_video, next_video)]

        _, boundary, _ = hg_media._timeline(segments, 44_100)

        self.assertGreater(boundary, 1_000_000)
        self.assertEqual(hg_media._shift_ticks(boundary, rate), rate + 1)
        self.assertEqual(hg_media._shift_ticks(boundary - 1, rate), rate)

    def test_probe_nonzero_exit_without_stderr_is_rejected(self):
        failed = subprocess.CompletedProcess([], 1, '{"streams": []}', '')
        with patch.object(hg_media.subprocess, "run", return_value=failed):
            with self.assertRaisesRegex(hg_skill.SkillError, "退出码 1"):
                hg_media._probe("ffprobe", Path("example.mp4"), "stream=index")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg and FFprobe")
class MediaTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="红果 test's ")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.output = self.directory / "成片 #1.mp4"

    def make_clip(self, number, encoder="libx265", size="96x64", scale=15_360, audio_duration="1", *,
                  video_duration="1", frame_rate=30, sample_rate=44100):
        clip = self.directory / f"第{number:03d}集.mp4"
        video_options = ["-pix_fmt", "yuv420p10le", "-x265-params", "pools=1:frame-threads=1:log-level=error"]
        if encoder == "libx264":
            video_options = ["-pix_fmt", "yuv420p"]
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
             f"testsrc2=s={size}:r={frame_rate}:d={video_duration}",
             "-f", "lavfi", "-i", f"sine=sample_rate={sample_rate}:duration={audio_duration}",
             "-c:v", encoder, "-preset", "fast", *video_options, "-video_track_timescale", str(scale),
             "-c:a", "aac", str(clip)],
            check=True, capture_output=True,
        )
        return clip

    def test_hevc_stream_copy_with_mixed_sizes_and_clocks_preserves_episode_order(self):
        second = self.make_clip(2, size="128x72", scale=29_917)
        first = self.make_clip(1, scale=11_988)
        originals = [clip.read_bytes() for clip in (second, first)]
        stages = []

        def stage(name, message):
            self.assertFalse(self.output.exists())
            self.assertTrue(message)
            stages.append(name)

        hg_media.merge_episodes([second, first], self.output, stage)

        info = json.loads(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_chapters", "-show_streams", "-of", "json", str(self.output)],
            encoding="utf-8",
        ))
        self.assertEqual(stages, ["merging", "verifying"])
        self.assertEqual([c["tags"]["title"] for c in info["chapters"]], ["第002集", "第001集"])
        self.assertEqual(info["streams"][0]["codec_tag_string"], "hev1")
        self.assertEqual(info["streams"][0]["time_base"], "1/15360")
        self.assertEqual([clip.read_bytes() for clip in (second, first)], originals)
        self.assertEqual(set(self.directory.iterdir()), {second, first, self.output})

    def test_avc_stream_copy(self):
        first = self.make_clip(1, encoder="libx264")
        second = self.make_clip(2, encoder="libx264", size="128x72", scale=29_917)

        hg_media.merge_episodes([first, second], self.output)

        _, audio = hg_media._stream_config("ffprobe", self.output)
        self.assertEqual(audio, hg_media._stream_config("ffprobe", first)[1])

    def test_mixed_aac_converts_all_audio_and_preserves_video_and_originals(self):
        clips = [self.make_clip(i, sample_rate=rate) for i, rate in enumerate((44100, 44100, 48000), 1)]
        originals = [p.read_bytes() for p in clips]
        messages = []
        with patch.object(hg_media, "_checked", wraps=hg_media._checked) as commands:
            hg_media.merge_episodes(clips, self.output, lambda _, msg: messages.append(msg))
        encodes = [call.args[0] for call in commands.call_args_list if call.args[1] == "分集转码"]
        self.assertEqual(len(encodes), 3)
        self.assertTrue(all(cmd[cmd.index("-c:v") + 1] == "copy" for cmd in encodes))
        self.assertIn("AAC 配置不同", messages[0])
        codec, audio = hg_media._stream_config("ffprobe", self.output)
        self.assertEqual((codec, audio["profile"], audio["sample_rate"], audio["channels"]),
                         ("hevc", "LC", "48000", 2))
        self.assertEqual([p.read_bytes() for p in clips], originals)
        self.assertEqual(set(self.directory.iterdir()), {*clips, self.output})

    def test_profile_change_at_same_rate_triggers_conversion(self):
        first, second = self.make_clip(1), self.make_clip(2)
        probe_config = hg_media._stream_config

        def profile(probe, path):
            codec, audio = probe_config(probe, path)
            if path == first:
                audio["profile"] = "HE-AACv2"
            return codec, audio

        with patch.object(hg_media, "_stream_config", side_effect=profile):
            hg_media.merge_episodes([first, second], self.output)
        self.assertEqual(probe_config("ffprobe", self.output)[1]["sample_rate"], "48000")

    def test_long_chapter_uses_millisecond_movie_clock(self):
        # At 11,289,600 ticks/s (LCM of the video and audio clocks), a 200 s
        # chapter exceeds the MP4 muxer's signed 32-bit packet duration limit.
        first = self.make_clip(1, encoder="libx264", video_duration="200", audio_duration="200", frame_rate=1)
        second = self.make_clip(2, encoder="libx264")

        hg_media.merge_episodes([first, second], self.output)

        info = json.loads(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_chapters", "-show_streams", "-of", "json", str(self.output)],
            encoding="utf-8",
        ))
        chapter_track, = (stream for stream in info["streams"] if stream["codec_tag_string"] == "text")
        self.assertEqual(chapter_track["time_base"], "1/1000")
        self.assertEqual([chapter["tags"]["title"] for chapter in info["chapters"]], ["第001集", "第002集"])
        self.assertAlmostEqual(float(info["chapters"][1]["start_time"]), 200, delta=0.024)

    def test_rejects_mixed_video_codecs_without_publishing(self):
        first = self.make_clip(1)
        second = self.make_clip(2, encoder="libx264")

        with self.assertRaisesRegex(hg_skill.SkillError, "HEVC 和 AVC"):
            hg_media.merge_episodes([first, second], self.output)

        self.assertEqual(set(self.directory.iterdir()), {first, second})

    def test_rejects_audio_video_duration_mismatch_without_publishing(self):
        clip = self.make_clip(1, encoder="libx264", audio_duration="0.2")

        with self.assertRaisesRegex(hg_skill.SkillError, "音视频时长差"):
            hg_media.merge_episodes([clip], self.output)

        self.assertEqual(set(self.directory.iterdir()), {clip})

    def test_rejects_corrupt_audio_packet_during_full_decode(self):
        clip = self.make_clip(1, encoder="libx264")

        def corrupt_audio(name, _message):
            if name != "verifying":
                return
            merged, = self.directory.glob(".hg-media-*/merged.mp4")
            info = json.loads(subprocess.check_output(
                ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_packets", "-show_entries",
                 "packet=pos,size", "-of", "json", str(merged)],
                encoding="utf-8",
            ))
            packet = info["packets"][10]
            with merged.open("r+b") as target:
                target.seek(int(packet["pos"]))
                target.write(b"\xff" * int(packet["size"]))

        with self.assertRaisesRegex(hg_skill.SkillError, "体检失败.*FFprobe"):
            hg_media.merge_episodes([clip], self.output, corrupt_audio)

        self.assertEqual(set(self.directory.iterdir()), {clip})

    def test_preserves_output_appearing_before_publication(self):
        clip = self.make_clip(1, encoder="libx264")

        def occupy_output(name, _message):
            if name == "verifying":
                self.output.write_bytes(b"existing")

        with self.assertRaises(hg_skill.SkillError):
            hg_media.merge_episodes([clip], self.output, occupy_output)

        self.assertEqual(self.output.read_bytes(), b"existing")
        self.assertEqual(set(self.directory.iterdir()), {clip, self.output})


if __name__ == "__main__":
    unittest.main()
