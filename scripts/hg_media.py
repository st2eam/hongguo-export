"""Stream-copy an ordered list of episodes into a verified chaptered MP4."""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

if __package__:
    from . import hg_skill
else:
    import hg_skill

SkillError = hg_skill.SkillError

_VIDEO_RATE = 15_360
_MICROSECONDS = 1_000_000
_VIDEO_COPY = {
    "hevc": ("hevc_mp4toannexb", "hev1"),
    "h264": ("h264_mp4toannexb", "avc3"),
}
_AUDIO_CONFIG = ("profile", "sample_rate", "channels", "channel_layout", "extradata_hash")
_MAP_AV = ["-map", "0:v:0", "-map", "0:a:0"]
_CREATION_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


@dataclass
class _PacketClock:
    first_dts: int = 0
    last_dts: int = 0
    min_pts: int = 0
    max_pts: int = 0
    count: int = 0

    def add(self, pts: int, dts: int) -> None:
        if self.count:
            if dts <= self.last_dts:
                raise SkillError(f"DTS 未严格递增 ({self.last_dts} → {dts})")
            self.min_pts = min(self.min_pts, pts)
            self.max_pts = max(self.max_pts, pts)
        else:
            self.first_dts = dts
            self.min_pts = pts
            self.max_pts = pts
        self.last_dts = dts
        self.count += 1


@dataclass
class _Segment:
    start_us: int
    duration_us: int
    video: _PacketClock
    audio: _PacketClock


def _checked(cmd: list[str | Path], action: str) -> str:
    result = subprocess.run(
        cmd, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
        creationflags=_CREATION_FLAGS,
    )
    if result.returncode or result.stderr.strip():
        detail = result.stderr.strip()[-800:] or f"退出码 {result.returncode}"
        raise SkillError(f"{action}失败：{detail}")
    return result.stdout


def _probe(probe: str, path: Path, entries: str, *options: str) -> dict:
    raw = _checked(
        [probe, "-v", "error", "-protocol_whitelist", "file", *options,
         "-show_entries", entries, "-of", "json", path],
        f"探测 {path.name}",
    )
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise SkillError(f"探测 {path.name} 时收到无效数据") from exc


def _av_streams(info: dict, path: Path) -> tuple[dict, dict]:
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None or audio is None:
        raise SkillError(f"{path.name} 缺少视频流或音频流")
    return video, audio


def _stream_config(probe: str, path: Path) -> tuple[str, dict]:
    info = _probe(probe, path, "stream=codec_type,codec_name," + ",".join(_AUDIO_CONFIG),
                  "-show_data_hash", "sha256")
    video, audio = _av_streams(info, path)
    codec = video.get("codec_name")
    if codec not in _VIDEO_COPY:
        raise SkillError(f"不支持的视频编码：{codec}")
    if audio.get("codec_name") != "aac" or not audio.get("extradata_hash"):
        raise SkillError("仅支持带有效配置的 AAC 音轨")
    return codec, {field: audio.get(field) for field in _AUDIO_CONFIG}


def _scan_timestamps(
    probe: str, path: Path, video_index: int, audio_index: int, *, decode: bool = False,
) -> tuple[_PacketClock, _PacketClock]:
    video = _PacketClock()
    audio = _PacketClock()
    clocks = {video_index: video, audio_index: audio}
    video_pts: set[int] = set()
    last_frame_pts = None
    video_frames = 0
    audio_frames = 0
    cmd = [probe, "-v", "error", "-protocol_whitelist", "file"]
    entries = "packet=stream_index,pts,dts,flags"
    if decode:
        # The decoder outputs native frames directly. No frame-rate conversion,
        # pixel format conversion or resampling can hide a timing/decode error.
        # FFprobe defaults to one decoder thread; auto-thread long seasons.
        cmd += ["-threads", "0", "-err_detect", "explode", "-show_frames"]
        entries += ":frame=stream_index,pts,nb_samples"
    cmd += ["-show_packets", "-show_entries", entries, "-of", "compact", path]
    with tempfile.TemporaryFile(dir=path.parent) as stderr:
        with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=stderr,
                              creationflags=_CREATION_FLAGS) as process:
            stdout = process.stdout
            assert stdout is not None  # PIPE always supplies the stream.
            try:
                for line in stdout:
                    kind, *fields = line.strip().split(b"|")
                    if kind not in (b"packet", b"frame"):
                        continue
                    row = dict(field.split(b"=", 1) for field in fields if b"=" in field)
                    index = int(row[b"stream_index"])
                    if index not in clocks:
                        continue
                    if kind == b"packet":
                        pts = int(row[b"pts"])
                        clock = clocks[index]
                        if index == video_index:
                            if pts in video_pts:
                                raise SkillError(f"视频包 PTS 重复 ({pts})")
                            if clock.count == 0 and b"K" not in row[b"flags"]:
                                raise SkillError("视频首包缺少关键帧")
                            video_pts.add(pts)
                        clock.add(pts, int(row[b"dts"]))
                    elif index == video_index:
                        pts = int(row[b"pts"])
                        if last_frame_pts is not None and pts <= last_frame_pts:
                            raise SkillError(f"解码后的视频 PTS 未严格递增 ({last_frame_pts} → {pts})")
                        if pts not in video_pts:
                            raise SkillError(f"解码后的视频 PTS 与原始时间戳不符 ({pts})")
                        last_frame_pts = pts
                        video_frames += 1
                    elif int(row[b"nb_samples"]) > 0:
                        audio_frames += 1
            except BaseException:
                process.kill()
                raise
            finally:
                stdout.close()
            status = process.wait()
        size = stderr.seek(0, os.SEEK_END)
        if status or size:
            stderr.seek(max(0, size - 800))
            detail = stderr.read().decode("utf-8", errors="replace").strip()
            error = detail or f"退出码 {status}"
            raise SkillError(f"FFprobe 探测失败：{error}")
    if not video.count or not audio.count:
        raise SkillError("未读到视频包或音频包")
    if decode and (video_frames != video.count or not audio_frames):
        raise SkillError(f"解码不完整（视频 {video_frames}/{video.count} 帧，音频 {audio_frames} 帧）")
    return video, audio


def _normalized_segment(probe: str, path: Path, audio_rate: int) -> _Segment:
    info = _probe(probe, path, "format=start_time,duration:stream=index,codec_type,time_base")
    video, audio = _av_streams(info, path)
    if Fraction(video["time_base"]) != Fraction(1, _VIDEO_RATE):
        raise SkillError("视频时间基归一失败")
    if Fraction(audio["time_base"]) != Fraction(1, audio_rate):
        raise SkillError("不支持此音频时间基")
    start = int(Fraction(info["format"]["start_time"]) * _MICROSECONDS)
    duration = int(Fraction(info["format"]["duration"]) * _MICROSECONDS)
    if duration <= 0:
        raise SkillError("分集时长无效")
    return _Segment(start, duration, *_scan_timestamps(probe, path, video["index"], audio["index"]))


def _shift_ticks(offset_us: int, rate: int) -> int:
    # FFmpeg av_rescale_q rounds to the nearest tick, with ties away from zero.
    magnitude = (abs(offset_us) * rate + _MICROSECONDS // 2) // _MICROSECONDS
    return magnitude if offset_us >= 0 else -magnitude


def _offset_for_tick(tick: int, rate: int) -> int:
    # Invert that rounding to get the first microsecond reaching this tick.
    numerator = (2 * tick - 1) * _MICROSECONDS + (tick <= 0)
    return -(-numerator // (2 * rate))


def _timeline(segments: Sequence[_Segment], audio_rate: int) -> list[int]:
    boundaries = [0]
    for prev, following in zip(segments, segments[1:]):
        start = boundaries[-1]
        next_start = start + prev.duration_us
        for rate, last, first in (
            (_VIDEO_RATE, prev.video.max_pts, following.video.min_pts),
            (_VIDEO_RATE, prev.video.last_dts, following.video.first_dts),
            (audio_rate, prev.audio.last_dts, following.audio.first_dts),
        ):
            last += _shift_ticks(start - prev.start_us, rate)
            needed = _offset_for_tick(last + 1 - first, rate)
            next_start = max(next_start, following.start_us + needed)
        boundaries.append(next_start)
    boundaries.append(boundaries[-1] + segments[-1].duration_us)
    return boundaries


def _verify(
    probe: str, path: Path, segments: Sequence[_Segment], chapter_ms: Sequence[int], codec: str, audio_rate: int,
    labels: Sequence[str],
) -> None:
    _, encrypted = hg_skill.inspect_encryption(path)
    if encrypted:
        raise SkillError(f"成片包含加密标记：{', '.join(encrypted)}")
    info = _probe(
        probe, path,
        "stream=index,codec_type,codec_name,time_base,duration_ts:chapter=time_base,start,end:chapter_tags=title",
    )
    video, audio = _av_streams(info, path)
    video_base = Fraction(video["time_base"])
    if video["codec_name"] != codec or video_base != Fraction(1, _VIDEO_RATE):
        raise SkillError("成片视频格式或时间基与合并设置不符")
    audio_base = Fraction(audio["time_base"])
    if audio["codec_name"] != "aac" or audio_base != Fraction(1, audio_rate):
        raise SkillError("成片音频格式或时间基与合并设置不符")
    video_duration = int(video["duration_ts"]) * video_base
    audio_duration = int(audio["duration_ts"]) * audio_base
    if min(video_duration, audio_duration) <= 0:
        raise SkillError("成片音视频时长无效")
    difference = abs(video_duration - audio_duration)
    if difference >= Fraction(1, 2):
        raise SkillError(f"音视频时长差 {float(difference):.3f} 秒")
    chapters = info.get("chapters", [])
    if len(chapters) != len(labels):
        raise SkillError(f"章节数不符（期望 {len(labels)}，实际 {len(chapters)}）")
    for index, (chapter, start) in enumerate(zip(chapters, chapter_ms)):
        if chapter.get("tags", {}).get("title") != labels[index]:
            raise SkillError(f"第 {index + 1} 个章节名称与选集不符")
        base = Fraction(chapter["time_base"])
        actual_start = int(chapter["start"]) * base
        actual_end = int(chapter["end"]) * base
        if abs(actual_start - Fraction(start, 1000)) > base or actual_end <= actual_start:
            raise SkillError("章节时间与合并时间表不符")
        # The MP4 demuxer ends the final chapter at the movie duration.
        if index < len(chapters) - 1 and abs(actual_end - Fraction(chapter_ms[index + 1], 1000)) > base:
            raise SkillError("章节时间与合并时间表不符")
        if index == len(chapters) - 1 and abs(actual_end - max(video_duration, audio_duration)) > Fraction(1, 2):
            raise SkillError("末章结束时间与成片时长不符")
    video_clock, audio_clock = _scan_timestamps(probe, path, video["index"], audio["index"], decode=True)
    if (video_clock.count != sum(segment.video.count for segment in segments)
            or audio_clock.count != sum(segment.audio.count for segment in segments)):
        raise SkillError("成片音视频包数与原分集不符")


def merge_episodes(
    episodes: Sequence[Path], output: Path, on_stage: Callable[[str, str], None] | None = None,
    *, numbers: Sequence[int] | None = None, chapters: bool = True, h264: bool = False,
    convert_audio: bool = False, full: bool = False,
) -> None:
    """Merge in the given order and publish the absent staging path after verification."""
    sources = [Path(episode).absolute() for episode in episodes]
    output = Path(output).absolute()
    if not sources:
        raise SkillError("没有可合并的分集")
    if numbers is None:
        numbers = [int(m[1]) if (m := re.fullmatch(r"第([0-9]+)集", p.stem)) else i
                   for i, p in enumerate(sources, 1)]
    if len(numbers) != len(sources) or len(set(numbers)) != len(sources):
        raise SkillError("分集编号重复或数量不符")
    labels = [f"第{n:03d}集" for n in numbers] if chapters else []
    if os.path.lexists(output):
        raise SkillError(f"成片暂存目标已存在：{output}")
    for source in sources:
        if not source.is_file():
            raise SkillError(f"分集文件不存在：{source}")
    ffmpeg, ffprobe = hg_skill.ffmpeg(), hg_skill.ffprobe()
    # Decide before writing any segments. Even the first episode needs a
    # matching AAC configuration if a later episode uses a different one.
    configs = []
    if not h264 and not convert_audio:
        for source in sources:
            try:
                config = _stream_config(ffprobe, source)
                if configs and config[0] != configs[0][0]:
                    raise SkillError("分集混用了 HEVC 和 AVC，无法安全流拷贝")
                configs.append(config)
            except (SkillError, OSError) as exc:
                raise SkillError(f"分集 {source.name} 处理失败：{exc}") from exc
        convert_audio = any(audio != configs[0][1] for _, audio in configs)
    if on_stage is not None:
        mode = "流拷贝"
        if h264:
            mode = "H.264 转码"
        elif convert_audio:
            mode = "AAC 配置不同，统一音频，视频流拷贝" if configs else "音频转码，视频流拷贝"
        on_stage("merging", f"分集校验通过，正在合并 {len(sources)} 集（{mode}）…")
    try:
        with tempfile.TemporaryDirectory(prefix=".hg-media-", dir=output.parent) as tmp:
            work = Path(tmp)
            segments = []
            normalized = []
            codec = None
            audio_config = None
            ffmpeg_cmd = [ffmpeg, "-nostdin", "-v", "error", "-xerror", "-n"]
            video_args = hg_skill.pick_h264_args() if h264 else []
            for index, source in enumerate(sources, 1):
                try:
                    media = source
                    if h264 or convert_audio:
                        media = work / f"encoded-{index}.mp4"
                        encode = video_args if h264 else ["-c:v", "copy"]
                        _checked([*ffmpeg_cmd, "-protocol_whitelist", "file", "-i", source,
                                  *_MAP_AV, "-map_chapters", "-1", *encode,
                                  "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2", media],
                                 "分集转码")
                        current_codec, current_audio = _stream_config(ffprobe, media)
                    else:
                        current_codec, current_audio = configs[index - 1]
                    if codec is not None and current_codec != codec:
                        raise SkillError("分集混用了 HEVC 和 AVC，无法安全流拷贝")
                    if audio_config is not None and current_audio != audio_config:
                        raise SkillError("分集的 AAC 配置不同，无法安全流拷贝")
                    codec, audio_config = current_codec, current_audio
                    audio_rate = int(current_audio["sample_rate"])
                    bitstream_filter, tag = _VIDEO_COPY[codec]
                    clip = work / f"{index:04d}.mp4"
                    _checked(
                        [*ffmpeg_cmd, "-protocol_whitelist", "file", "-i", media, *_MAP_AV,
                         "-map_chapters", "-1", "-c", "copy", "-bsf:v", bitstream_filter,
                         "-tag:v", tag, "-video_track_timescale", str(_VIDEO_RATE), clip],
                        "归一分集",
                    )
                    if h264 or convert_audio:
                        media.unlink()
                        if on_stage and index % 10 == 0:
                            on_stage("merging", f"已完成转码 {index}/{len(sources)} 集。")
                    segments.append(_normalized_segment(ffprobe, clip, audio_rate))
                    normalized.append(clip)
                except (hg_skill.SkillError, KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
                    raise SkillError(f"分集 {source.name} 处理失败：{exc}") from exc

            boundaries = _timeline(segments, audio_rate)
            concat = work / "episodes.ffconcat"
            with concat.open("w", encoding="utf-8", newline="\n") as manifest:
                manifest.write("ffconcat version 1.0\n")
                for clip, start, end in zip(normalized, boundaries, boundaries[1:]):
                    seconds, micros = divmod(end - start, _MICROSECONDS)
                    manifest.write(f"file '{hg_skill.ffconcat_quote(clip)}'\nduration {seconds}.{micros:06d}\n")
            chapter_ms = [(timestamp + 500) // 1000 for timestamp in boundaries]
            rows = [(Fraction(end - start, 1000), label)
                    for label, start, end in zip(labels, chapter_ms, chapter_ms[1:])]
            metadata = work / "chapters.ffmetadata"
            title = re.sub(r"([\\=;#])", r"\\\1", hg_skill.safe_name(output.stem))
            hg_skill.write_chapters(rows, metadata, title)
            merged = work / "merged.mp4"
            # FFmpeg 9 can pick the LCM of the A/V clocks for the movie clock.
            # Chapter packets use that clock and must fit a signed 32-bit duration.
            _checked(
                [*ffmpeg_cmd, "-f", "concat", "-safe", "0", "-protocol_whitelist", "file", "-i", concat,
                 "-f", "ffmetadata", "-i", metadata, *_MAP_AV, "-map_metadata", "1", "-map_chapters", "1" if chapters else "-1",
                 "-c", "copy", "-tag:v", tag, "-video_track_timescale", str(_VIDEO_RATE),
                 "-movie_timescale", str(hg_skill.CHAPTER_TIMESCALE),
                 "-avoid_negative_ts", "disabled", "-movflags", "+faststart", merged],
                "合并分集",
            )
            if on_stage is not None:
                detail = "时间戳、章节和完整音视频解码" if chapters else "时间戳和完整音视频解码"
                on_stage("verifying", f"正在体检成片的{detail}…")
            try:
                _verify(ffprobe, merged, segments, chapter_ms, codec, audio_rate, labels)
                if full and not hg_skill.verify(merged, full=True):
                    raise SkillError("扩展体检未通过")
            except (hg_skill.SkillError, KeyError, ValueError, ZeroDivisionError) as exc:
                raise SkillError(f"成片体检失败：{exc}") from exc
            # Atomic no-clobber publication on the same volume.
            if os.name == "nt":
                merged.rename(output)
            else:
                os.link(merged, output)
    except OSError as exc:
        raise SkillError(f"合并或写入成片失败：{exc}") from exc
