"""Checks shared by desktop downloads and the command line. No UI dependencies."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


class SkillError(Exception):
    pass


class StreamHashFormatError(SkillError):
    """A different clip cannot fix an unsupported FFmpeg output format."""

    def __init__(self):
        super().__init__("无法识别 FFmpeg 的音视频指纹格式，请检查媒体工具版本")


def catalog(payload: dict, sid: str, total: int, quality: str) -> dict[int, dict]:
    """Take only stable identifiers and duration, never URLs or session data."""
    rows = {}
    seen = set()
    if not isinstance(payload, dict) or payload.get("has_more") or not isinstance(payload.get("items"), list):
        raise SkillError("分集清单不完整，无法确认分集身份。")
    for item in payload["items"]:
        if not isinstance(item, dict):
            raise SkillError("分集清单格式错误。")
        n, eid = item.get("number"), item.get("id")
        if type(n) is not int or not 1 <= n <= total or n in rows:
            raise SkillError("分集编号重复或超出范围，请重新解析。")
        if (item.get("series_id") != sid or not isinstance(eid, str) or
                not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", eid) or eid in seen):
            raise SkillError(f"第 {n} 集所属剧集不符、身份缺失或重复，请重新解析。")
        seen.add(eid)
        duration = item.get("duration_seconds")
        rows[n] = {"series_id": sid, "episode_id": eid, "number": n, "quality": quality,
                   "expected": duration if type(duration) is int and 0 < duration < 86400 else None}
    if len(rows) != total:
        missing = sorted(set(range(1, total + 1)) - rows.keys())
        raise SkillError(f"分集清单缺少第 {indices(missing)} 集，请重新解析。")
    return rows


def indices(numbers) -> str:
    return "、".join(map(str, sorted(numbers)))


def fingerprint(path: Path) -> dict:
    digest = hashlib.sha256()
    length = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
            length += len(block)
    return {"size": length, "sha256": digest.hexdigest()}


def _read(cmd):
    try:
        result = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=120,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except subprocess.TimeoutExpired as exc:
        raise SkillError("分集检查超时") from exc
    if result.returncode or result.stderr.strip():
        raise SkillError("媒体工具无法完整读取分集")
    return result.stdout


def _stream_hashes(output: bytes) -> dict[str, str]:
    # The two -map arguments in inspect_clip fix the output order to video, audio.
    lines = [line.strip() for line in output.decode("ascii", "replace").splitlines() if line.strip()]
    rows = [line for line in lines if not line.startswith("#")]
    # FFmpeg 9.1 streamhash v2 moves the algorithm into the header and
    # replaces the media type with the byte count. Ignore #extradata hashes.
    versions = [line for line in lines if line.startswith("#version:")]
    algorithms = [line for line in lines if line.startswith("#hash:")]
    v2 = versions == ["#version: 2"] and algorithms == ["#hash: SHA256"]
    if (versions or algorithms) and not v2:
        raise StreamHashFormatError()
    if len(rows) != 2:
        raise SkillError("无法取得完整音视频指纹")
    streams = {}
    for index, kind in enumerate(("v", "a")):
        prefix = rf"{index},\s*(?P<size>\d+),\s*" if v2 else f"{index},{kind},SHA256="
        match = re.fullmatch(prefix + r"(?P<digest>[a-f0-9]{64})", rows[index])
        if not match:
            raise StreamHashFormatError()
        digest = match["digest"]
        if (v2 and int(match["size"]) == 0) or digest == hashlib.sha256(b"").hexdigest():
            raise SkillError("无法取得完整音视频指纹")
        streams[kind] = digest
    return streams


def inspect_clip(path: Path, probe: str, ffmpeg: str, expected: int | None = None) -> dict:
    if path.is_symlink() or not path.is_file():
        raise SkillError("分集不存在或路径异常")
    stat = path.stat()
    raw = _read([probe, "-v", "error", "-protocol_whitelist", "file", "-show_entries",
                 "format=duration:stream=codec_type,width,height,channels,nb_frames",
                 "-of", "json", path])
    try:
        info = json.loads(raw)
        duration = float(info["format"]["duration"])
        video = next(s for s in info["streams"] if s["codec_type"] == "video")
        audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
        if (not 0 < duration < 86400 or min(video["width"], video["height"], audio["channels"]) <= 0
                or any(s.get("nb_frames") == "0" for s in (video, audio))):
            raise ValueError
    except (StopIteration, KeyError, TypeError, ValueError) as exc:
        raise SkillError("无有效音视频轨或时长异常") from exc
    if expected and abs(duration - expected) > max(2, expected * .02):
        raise SkillError(f"预期 {expected} 秒，实际 {duration:.2f} 秒")
    hashes = _read([ffmpeg, "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
                    "-i", path, "-map", "0:v:0", "-map", "0:a:0", "-c", "copy",
                    "-f", "streamhash", "-hash", "sha256", "-"])
    streams = _stream_hashes(hashes)
    record = fingerprint(path)
    if record["size"] != stat.st_size or path.stat().st_mtime_ns != stat.st_mtime_ns:
        raise SkillError("校验期间分集发生变化")
    return {**record, "duration": duration, "video": streams["v"], "audio": streams["a"]}


def duplicates(records: dict[int, dict]) -> set[int]:
    first, suspects = {}, set()
    for n, record in records.items():
        for key in (record["sha256"], (record["video"], record["audio"])):
            previous = first.setdefault(key, n)
            if previous != n:
                suspects.update((previous, n))
    return suspects


def short_warning(n: int, record: dict) -> str | None:
    if not record.get("expected") and record["duration"] < 15:
        return f"第 {n} 集仅 {record['duration']:.2f} 秒，无参考时长，请留意。"
    return None


def local_selection(directory: Path, selection: str, parse) -> dict[int, Path]:
    """Never guess an order from a title, a year or an opaque video ID."""
    files = {}
    for file in directory.iterdir():
        if file.suffix.lower() != ".mp4":
            continue
        labels = re.findall(r"第\s*([0-9]{1,5})\s*集", file.stem)
        if not labels:
            match = re.fullmatch(r"(?:ep(?:isode)?[ _-]*)?([0-9]{1,5})", file.stem, re.I)
            labels = [match[1]] if match else []
        if len(labels) != 1 or not 1 <= int(labels[0]) <= 10000 or file.is_symlink() or not file.is_file():
            raise SkillError(f"无法确认集号或文件无效：{file.name}，请使用「第001集.mp4」格式。")
        n = int(labels[0])
        if n in files:
            raise SkillError(f"第 {n} 集存在多个文件，请先整理。")
        files[n] = file
    if not files:
        raise SkillError("目录里没有 MP4 文件。")
    try:
        wanted = parse(selection, 10000) if selection.strip() else list(range(1, max(files) + 1))
    except ValueError as exc:
        raise SkillError(str(exc)) from exc
    missing = set(wanted) - files.keys()
    if missing:
        raise SkillError(f"缺少第 {indices(missing)} 集。需要跳集时请显式指定 --episodes 1,3,5。")
    return {n: files[n] for n in wanted}
