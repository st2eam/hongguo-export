#!/usr/bin/env python3
"""红果短剧：分享链接 -> 全集下载 -> 解密 -> 合并 -> 体检。

可移植版：macOS / Linux / Windows，Python 3.9+，依赖 ffmpeg/ffprobe。
ohg 二进制随包提供（openhongguo v0.4.1），也可自动从 GitHub Releases 下载。
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

if __package__:
    from . import hg_integrity as integrity
else:
    import hg_integrity as integrity

SkillError = integrity.SkillError
VERSION = "2.2.0"
CHAPTER_TIMESCALE = 1000
OHG_VERSION = "v0.4.1"
SKILL_DIR = Path(__file__).resolve().parent.parent
BIN_DIR = SKILL_DIR / "bin"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
KEY_RE = re.compile(r"^[0-9a-f]{32}$", re.I)


def log(msg: str = "") -> None:
    print(msg, flush=True)


def run(cmd, capture: bool = False, timeout: int | None = None):
    kwargs = dict(stdout=subprocess.PIPE if capture else None,
                  stderr=subprocess.PIPE if capture else None,
                  text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return subprocess.run([str(c) for c in cmd], **kwargs)


def need_tool(name: str) -> str:
    p = shutil.which(name)
    if not p:
        hints = {
            "Darwin": "brew install ffmpeg",
            "Linux": "sudo apt install ffmpeg  # 或 dnf/pacman 对应包",
            "Windows": "winget install Gyan.FFmpeg  # 安装后重开终端",
        }
        raise SkillError(f"缺少 {name}。安装: {hints.get(platform.system(), '安装 ffmpeg 并加入 PATH')}")
    return p


def ffmpeg() -> str:
    return need_tool("ffmpeg")


def ffprobe() -> str:
    return need_tool("ffprobe")


# ---------------------------------------------------------------- ohg binary

def platform_key() -> tuple[str, str, str]:
    sysname = platform.system().lower()
    mach = platform.machine().lower()
    if not mach and sysname == "windows":
        # Some restricted Windows sessions do not expose PROCESSOR_ARCHITECTURE.
        import sysconfig
        mach = sysconfig.get_platform().removeprefix("win-").lower()
    if sysname == "darwin":
        osname = "darwin"
    elif sysname == "windows":
        osname = "windows"
    elif sysname == "linux":
        osname = "linux"
    else:
        raise SkillError(f"不支持的系统: {platform.system()}")
    if mach in ("arm64", "aarch64"):
        arch = "arm64"
    elif mach in ("x86_64", "amd64", "x64"):
        arch = "amd64"
    else:
        raise SkillError(f"不支持的架构: {platform.machine()}")
    ext = ".exe" if osname == "windows" else ""
    return osname, arch, ext


def ohg_path() -> Path:
    osname, arch, ext = platform_key()
    p = BIN_DIR / f"ohg-{osname}-{arch}{ext}"
    if p.exists():
        if osname != "windows":
            try:
                p.chmod(0o755)
            except OSError:
                pass
            if osname == "darwin":
                run(["xattr", "-d", "com.apple.quarantine", str(p)], capture=True)
        return p
    return download_ohg(osname, arch, ext)


def download_ohg(osname: str, arch: str, ext: str) -> Path:
    import io
    log(f"bin/ 里没有当前平台的 ohg，尝试从 GitHub 下载 {OHG_VERSION} ...")
    base = f"https://github.com/beilunyang/openhongguo/releases/download/{OHG_VERSION}"
    if osname == "windows":
        name = f"openhongguo-cli_{OHG_VERSION}_windows_{arch}.zip"
    else:
        name = f"openhongguo-cli_{OHG_VERSION}_{osname}_{arch}.tar.gz"
    url = f"{base}/{name}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=120) as r:
            blob = r.read()
    except Exception as e:
        raise SkillError(f"下载 ohg 失败: {e}。请手动把 {name} 解压后的 ohg 放到 {BIN_DIR}")
    target = BIN_DIR / f"ohg-{osname}-{arch}{ext}"
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            member = next((m for m in z.namelist() if m.endswith("ohg.exe")), None)
            if not member:
                raise SkillError("zip 里没有 ohg.exe")
            target.write_bytes(z.read(member))
    else:
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as t:
            member = next((m for m in t.getmembers() if m.isfile() and m.name.endswith("/ohg")), None)
            if not member:
                raise SkillError("tar.gz 里没有 ohg")
            target.write_bytes(t.extractfile(member).read())
    if osname != "windows":
        target.chmod(0o755)
    log(f"已下载: {target}")
    return target


def ohg_json(args: list[str]) -> dict:
    ohg = ohg_path()
    p = run([ohg] + args, capture=True, timeout=180)
    if p.returncode != 0:
        raise SkillError(f"ohg 失败 ({p.returncode}): {(p.stderr or p.stdout or '').strip()[:500]}")
    try:
        return json.loads(p.stdout)
    except json.JSONDecodeError as e:
        raise SkillError(f"ohg 输出不是 JSON: {e}\n{p.stdout[:300]}")


# ---------------------------------------------------------------- share link

def fetch(url: str) -> tuple[str, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"})
    with urllib.request.urlopen(req, timeout=30) as r:
        final = r.geturl()
        body = r.read().decode("utf-8", "replace")
    return final, body


def parse_share(url: str, *, fetcher=None, id_keys=("video_id", "series_id", "seriesId")) -> tuple[str | None, str | None]:
    final, body = (fetch if fetcher is None else fetcher)(url)
    q = urllib.parse.parse_qs(urllib.parse.urlparse(final).query)
    sid = None
    for k in id_keys:
        if q.get(k):
            sid = q[k][0]
            break
    title = None
    m = re.search(r'"title"\s*:\s*"([^"]+)"', body)
    if m:
        title = m.group(1)
    if not sid:
        for key in id_keys:
            m = re.search(r'"' + re.escape(key) + r'"\s*:\s*"(\d{10,})"', body)
            if m:
                sid = m.group(1)
                break
    return sid, title


def resolve_target(text: str) -> tuple[str, str, int]:
    text = text.strip()
    sid: str | None = None
    title_hint: str | None = None
    # 支持直接粘贴整段分享口令 / Markdown 链接，从任意位置抓第一个 URL
    url_match = re.search(r'https?://[^\s<>"\'\[\]()（）【】《》，。；;]+', text, re.I)
    if url_match:
        url = url_match.group(0).rstrip(".,;:!?")
        sid, title_hint = parse_share(url)
        if not sid and title_hint:
            text = title_hint
    elif re.fullmatch(r"\d{10,}", text):
        sid = text

    if not sid:
        data = ohg_json(["search", text, "--json"])
        items = data.get("items") or []
        if not items:
            raise SkillError(f"搜不到剧集: {text}")
        sid = str(items[0]["id"])

    info = ohg_json(["info", sid, "--json"])
    title = str(info.get("title") or title_hint or sid)
    count = int(info.get("episode_count") or 0)
    if count <= 0:
        raise SkillError(f"读取集数失败: {sid}")
    return str(info.get("id") or sid), title, count


# ---------------------------------------------------------------- key / cache

def b64_decode(text: str) -> bytes:
    text = text.strip().replace("-", "+").replace("_", "/")
    text = "".join(c for c in text if c.isalnum() or c in "+/")
    rem = len(text) % 4
    if rem == 1:
        text = text[:-1]
    elif rem == 2:
        text += "=="
    elif rem == 3:
        text += "="
    return base64.b64decode(text)


def derive_key(spade_a: str) -> bytes:
    raw = bytearray(b64_decode(spade_a))
    if len(raw) < 3:
        raise SkillError("spade_a 太短")
    size = len(raw) - (raw[0] ^ raw[1] ^ raw[2]) + 0x2F
    if size > len(raw) - 1:
        size = len(raw) - 1
    if size < 0x21:
        raise SkillError("spade_a 长度不受支持")
    work = bytearray(raw[1:1 + size])
    a, b = 0x55, 0xF6
    for i in range(size):
        old = work[i]
        if i & 1:
            prev, a = a, old
        else:
            prev, b = b, old
        work[i] = (-0x15 - bin(i).count("1") + (prev ^ old)) & 0xFF
    text = bytes(work[1:0x21]).decode("latin1")
    if not KEY_RE.match(text):
        raise SkillError("spade_a 里的密钥格式无效")
    return bytes.fromhex(text)


def spade_of(sidecar: Path) -> str:
    d = json.loads(sidecar.read_text(encoding="utf-8"))
    vm = d.get("video_model")
    if isinstance(vm, str):
        vm = json.loads(vm)
    for v in (vm or {}).get("video_list", []):
        info = v.get("encrypt_info") or {}
        if info.get("spade_a"):
            return info["spade_a"]
    raise SkillError(f"侧车里没有 spade_a: {sidecar}")


def hgplayer_root() -> Path:
    sysname = platform.system()
    if sysname == "Darwin":
        return Path.home() / "Library" / "Application Support" / "hgplayer"
    if sysname == "Windows":
        return Path(os.environ.get("APPDATA", str(Path.home()))) / "hgplayer"
    return Path.home() / ".local" / "share" / "hgplayer"


def series_title(sid: str) -> str | None:
    db = hgplayer_root() / "hgplayer.db"
    if not db.exists():
        return None
    try:
        import sqlite3
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        for (task,) in con.execute("select task from download"):
            try:
                t = json.loads(task)
            except Exception:
                continue
            if str(t.get("seriesId")) == sid and t.get("seriesTitle"):
                return str(t["seriesTitle"])
    except Exception:
        return None
    return None


def decrypt_one(src: Path, dst: Path) -> str:
    side = Path(str(src) + ".json")
    if not side.exists():
        return f"skip {src.name} (无侧车)"
    if dst.exists() and dst.stat().st_size > 100_000:
        return "exists"
    key = derive_key(spade_of(side)).hex()
    tmp = dst.with_suffix(".part.mp4")
    cmd = [ffmpeg(), "-v", "error", "-y", "-decryption_key", key, "-i", str(src),
           "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
           "-video_track_timescale", "15360", "-movflags", "+faststart", str(tmp)]
    p = run(cmd, capture=True, timeout=600)
    if p.returncode != 0:
        try:
            tmp.unlink()
        except OSError:
            pass
        first = (p.stderr or "?").strip().splitlines()[0][:160]
        return f"FAIL {src.name}: {first}"
    os.replace(tmp, dst)
    return "ok"


# ---------------------------------------------------------------- probes

def audio_profile(f: Path) -> str:
    p = run([ffprobe(), "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=profile", "-of", "csv=p=0", str(f)], capture=True)
    return (p.stdout or "").strip()


def ffconcat_quote(p: Path) -> str:
    s = str(p.resolve()).replace("\\", "/")
    return s.replace("'", "'\\''")


def pick_h264_args() -> list[str]:
    p = run([ffmpeg(), "-hide_banner", "-encoders"], capture=True)
    if platform.system() == "Darwin" and "h264_videotoolbox" in (p.stdout or ""):
        return ["-c:v", "h264_videotoolbox", "-b:v", "6M", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p"]


def safe_name(s: str) -> str:
    s = re.sub(r'[/\\:*?"<>|]', "_", s).strip()
    return s[:120] or "hongguo"


def write_chapters(rows, meta: Path, title: str) -> None:
    lines = [";FFMETADATA1", "title=" + title]
    t = 0
    for i, (dur, name) in enumerate(rows, 1):
        ms = round(dur * CHAPTER_TIMESCALE)
        m = re.search(r"(\d+)", name)
        label = f"第{int(m.group(1)):03d}集" if m else f"第{i:03d}集"
        lines += ["[CHAPTER]", f"TIMEBASE=1/{CHAPTER_TIMESCALE}", f"START={t}", f"END={t + ms}", f"title={label}"]
        t += ms
    meta.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- merge

def _modules():
    if __package__:
        from . import hg_download, hg_media
    else:
        import hg_download, hg_media
    return hg_download, hg_media


def _new_output(path: Path) -> Path:
    path = path.expanduser().absolute()
    if os.path.lexists(path):
        raise SkillError("已有同名成片，未覆盖。请选择其他输出文件。")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def merge_plain(files: dict[int, Path], output: Path, args, *, inspected=False) -> None:
    _, media = _modules()
    inputs = list(files.values())
    if not inspected:
        probe, encoder = ffprobe(), ffmpeg()
        log(f"正在核对 {len(inputs)} 集的音视频与内容指纹…")
        def inspect(item):
            n, path = item
            try:
                return integrity.inspect_clip(path, probe, encoder)
            except SkillError as exc:
                raise SkillError(f"第 {n} 集校验失败：{exc}") from exc
        with ThreadPoolExecutor(max_workers=4) as pool:
            records = dict(zip(files, pool.map(inspect, files.items())))
        for n, record in records.items():
            warning = integrity.short_warning(n, record)
            if warning:
                log(warning)
        repeated = integrity.duplicates(records)
        if repeated:
            raise SkillError(f"第 {integrity.indices(repeated)} 集内容完全相同，请检查本地文件。")
    # Preserve the existing automatic AAC conversion for mixed audio profiles.
    mixed = not args.h264 and len({audio_profile(f) for f in inputs}) > 1
    media.merge_episodes(inputs, output, lambda _stage, message: log(message),
                         numbers=list(files), chapters=not args.no_chapters,
                         h264=args.h264, convert_audio=mixed, full=args.full)
    log(f"体检通过，已发布：{output}")


# ---------------------------------------------------------------- verify

def parse_boxes(data: bytes, start: int, end: int, depth: int = 0):
    i = start
    while i + 8 <= end:
        size = int.from_bytes(data[i:i + 4], "big")
        typ = data[i + 4:i + 8]
        hdr = 8
        if size == 1:
            if i + 16 > end:
                break
            size = int.from_bytes(data[i + 8:i + 16], "big")
            hdr = 16
        if size == 0:
            size = end - i
        if size < hdr or i + size > end:
            break
        yield typ, i + hdr, i + size
        i += size


def inspect_encryption(path: Path) -> tuple[list[str], list[str]]:
    stsd: list[str] = []
    boxes: set[str] = set()
    with open(path, "rb") as f:
        top = list(parse_boxes_file(f))
        for typ, bs, be in top:
            boxes.add(typ.decode("latin1"))
            if typ == b"moov":
                f.seek(bs)
                moov = f.read(be - bs)
                def walk(data, s, e, depth=0):
                    if depth > 4:
                        return
                    for t, a, b in parse_boxes(data, s, e):
                        boxes.add(t.decode("latin1"))
                        if t == b"stsd":
                            n = int.from_bytes(data[a + 4:a + 8], "big")
                            off = a + 8
                            for _ in range(n):
                                if off + 8 > len(data):
                                    break
                                sz = int.from_bytes(data[off:off + 4], "big")
                                entry = data[off + 4:off + 8].decode("latin1")
                                stsd.append(entry)
                                boxes.add(entry)
                                if sz <= 0:
                                    break
                                off += sz
                        elif t in (b"trak", b"mdia", b"minf", b"stbl"):
                            walk(data, a, b, depth + 1)
                walk(moov, 0, len(moov))
    bad = [x for x in ("encv", "enca", "senc", "saiz", "saio", "pssh", "tenc") if x in boxes]
    return stsd, bad


def parse_boxes_file(f):
    f.seek(0, os.SEEK_END)
    total = f.tell()
    pos = 0
    while pos + 8 <= total:
        f.seek(pos)
        hdr = f.read(8)
        if len(hdr) < 8:
            break
        size = int.from_bytes(hdr[:4], "big")
        typ = hdr[4:8]
        hdrlen = 8
        if size == 1:
            ext = f.read(8)
            if len(ext) < 8:
                break
            size = int.from_bytes(ext, "big")
            hdrlen = 16
        if size == 0:
            size = total - pos
        if size < hdrlen or pos + size > total:
            break
        yield typ, pos + hdrlen, pos + size
        pos += size


def av_durations(path: Path) -> dict[str, float]:
    p = run([ffprobe(), "-v", "error", "-show_entries", "stream=codec_type,duration",
             "-of", "csv=p=0", str(path)], capture=True)
    if p.returncode or p.stderr:
        raise SkillError("音视频时长读取失败")
    d = {}
    for line in (p.stdout or "").splitlines():
        parts = line.strip().split(",")
        if len(parts) == 2 and parts[0] in ("video", "audio"):
            try:
                d[parts[0]] = float(parts[1])
            except ValueError:
                pass
    return d


def quicklook_ok(path: Path) -> bool:
    if platform.system() != "Darwin" or not shutil.which("qlmanage"):
        return True
    tmp = Path(tempfile.mkdtemp())
    try:
        run(["qlmanage", "-t", "-s", "480", "-o", str(tmp), str(path)], capture=True, timeout=120)
        return any(tmp.glob("*.png"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def verify(path: Path, full: bool = False) -> bool:
    path = Path(path)
    if not path.exists():
        raise SkillError(f"文件不存在: {path}")
    ok = True
    stsd, bad = inspect_encryption(path)
    log(f"stsd: {', '.join(stsd) or '?'}；加密 box: {', '.join(bad) or '无'}")
    if bad:
        ok = False

    d = av_durations(path)
    if all(0 < d.get(kind, 0) < float("inf") for kind in ("video", "audio")):
        diff = abs(d["video"] - d["audio"])
        log(f"音视频时长差 {diff:.3f}s")
        if diff >= 0.5:
            ok = False
    else:
        log("音视频时长: 读取失败")
        ok = False

    _, media = _modules()
    info = media._probe(ffprobe(), path, "stream=index,codec_type:chapter=start_time,end_time:chapter_tags=title")
    video, audio = media._av_streams(info, path)
    previous_end, previous_number = 0.0, 0
    chapters = info.get("chapters", [])
    try:
        for chapter in chapters:
            title = chapter.get("tags", {}).get("title", "")
            match = re.fullmatch(r"第([0-9]+)集", title)
            start, end = float(chapter["start_time"]), float(chapter["end_time"])
            if not match or int(match[1]) <= previous_number or not end > start or abs(start - previous_end) > .002:
                raise SkillError("章节编号或时间边界异常")
            previous_number, previous_end = int(match[1]), end
        if chapters and (not d or abs(previous_end - max(d.values())) >= .5):
            raise SkillError("末章结束时间异常")
    except (KeyError, TypeError, ValueError) as exc:
        raise SkillError("无法读取章节信息") from exc
    log(f"章节数：{len(chapters)}")
    video_clock, _ = media._scan_timestamps(ffprobe(), path, video["index"], audio["index"], decode=full)
    log(f"视频包 {video_clock.count}，DTS 回退 0")

    if full:
        for kind in ("0:v", "0:a"):
            log(f"整片解码 {kind} ...")
            # Keep the demuxer's time base. Rounding VFR frames to the nominal FPS
            # can otherwise produce false duplicate DTS warnings at chapter seams.
            clock = ["-fps_mode", "passthrough", "-enc_time_base", "demux"] if kind == "0:v" else []
            p = run([ffmpeg(), "-nostdin", "-v", "warning", "-xerror", "-i", str(path),
                     "-map", kind, *clock, "-f", "null", "-"], capture=True)
            warnings = [l for l in (p.stderr or "").splitlines() if l.strip()]
            log("  ✓ 干净" if not warnings and not p.returncode else f"  ✗ {len(warnings)} 条警告")
            if warnings or p.returncode:
                log("  " + (warnings[0][:200] if warnings else f"退出码 {p.returncode}"))
                ok = False

    if platform.system() == "Darwin":
        q = quicklook_ok(path)
        log("QuickLook 缩略图: " + ("OK" if q else "失败"))
        if not q:
            ok = False

    return ok


# ---------------------------------------------------------------- commands

def cmd_setup(args) -> int:
    log(f"hongguo-export {VERSION}  platform={platform.system()} {platform.machine()}  python={platform.python_version()}")
    log("ffmpeg: " + ffmpeg())
    log("ffprobe: " + ffprobe())
    ohg = ohg_path()
    p = run([ohg, "--help"], capture=True, timeout=60)
    log(f"ohg: {ohg}  (exit {p.returncode})")
    log("setup OK")
    return 0


def cmd_new(args) -> int:
    download, _ = _modules()
    sid, title, count = resolve_target(args.input)
    if not download.DIGITS.fullmatch(sid) or args.jobs < 1:
        raise SkillError("剧集 ID 或并发数无效。")
    try:
        numbers = download.episode_numbers(args.episodes or "", count)
    except ValueError as exc:
        raise SkillError(str(exc)) from exc
    log(f"剧集：{title}（{sid}），共 {count} 集，本次选中 {len(numbers)} 集。")
    name = download._target_name(title, args.quality, numbers, count)
    out = _new_output(Path(args.out) if args.out else Path.cwd() / name)
    raw = Path(args.raw).expanduser() if args.raw else Path.home() / "Downloads" / "hongguo" / sid
    workspace = raw.resolve() / ".hongguo-cache" / "v2" / f"{sid}-{args.quality}"
    if workspace.resolve() != workspace:
        raise SkillError("缓存路径指向了其他目录。")
    workspace.mkdir(parents=True, exist_ok=True)
    log(f"本次缓存目录：{workspace}")
    series = {"id": sid, "title": title, "count": count}

    def emit(event):
        if event.get("message"):
            log(download._safe_message(event["message"]))

    with download._workspace_lock(workspace / ".lock"):
        inputs = download._prepare(workspace, series, numbers, args.quality, emit,
                                   download._Control([]), ohg_path(), ffprobe(), args.jobs)
        merge_plain(dict(zip(numbers, inputs)), out, args, inspected=True)
    return 0


def cmd_merge(args) -> int:
    download, _ = _modules()
    out = _new_output(Path(args.out))
    files = integrity.local_selection(Path(args.src).expanduser(), args.episodes, download.episode_numbers)
    merge_plain(files, out, args)
    return 0


def cmd_cache(args) -> int:
    download, _ = _modules()
    src = Path(args.src).expanduser()
    if not src.exists():
        src = hgplayer_root() / "downloads" / args.src
    if not src.is_dir():
        raise SkillError("找不到缓存目录")
    title = args.title or series_title(src.name) or src.name
    files = integrity.local_selection(src, args.episodes, download.episode_numbers)
    scope = "选集" if args.episodes else "全集"
    out = _new_output(Path(args.out) if args.out else Path.cwd() / f"{safe_name(title)}_{scope}.mp4")
    # Never mix a previous clear_* directory into the current request.
    with tempfile.TemporaryDirectory(prefix=".hg-cache-", dir=out.parent) as tmp:
        clear = {n: Path(tmp) / download._filename(n) for n in files}
        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            tasks = {n: pool.submit(decrypt_one, path, clear[n]) for n, path in files.items()}
            for n, task in tasks.items():
                if task.result() != "ok" or not clear[n].is_file():
                    raise SkillError(f"第 {n} 集没有成功导出，请核对源文件和侧车。")
        merge_plain(clear, out, args)
    return 0


def cmd_verify(args) -> int:
    ok = verify(Path(args.file).expanduser(), full=args.full)
    log("OK" if ok else "FAILED")
    return 0 if ok else 1


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(prog="hg_skill.py", description="红果短剧下载/解密/合并")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("setup", help="检查依赖和 ohg")
    p.set_defaults(func=cmd_setup)

    p = sub.add_parser("new", help="分享链接/ID/剧名 -> 全集下载合并")
    p.add_argument("input")
    p.add_argument("--out")
    p.add_argument("--raw")
    p.add_argument("--quality", default="best", choices=["best", "worst", "360p", "480p", "540p", "720p", "1080p"])
    p.add_argument("--episodes", help="只下部分集，如 1-10 或 1-10,12（默认全集）")
    p.add_argument("--jobs", type=int, default=12, help="分集下载并发数（默认 12）")
    p.add_argument("--h264", action="store_true")
    p.add_argument("--no-chapters", action="store_true")
    p.add_argument("--full", action="store_true")
    p.set_defaults(func=cmd_new)

    p = sub.add_parser("merge", help="明文分集目录 -> 整部")
    p.add_argument("src")
    p.add_argument("--episodes", default="", help="显式选集，如 1-10 或 1,3,5，默认从第 1 集连续合并")
    p.add_argument("out")
    p.add_argument("--h264", action="store_true")
    p.add_argument("--no-chapters", action="store_true")
    p.add_argument("--full", action="store_true")
    p.set_defaults(func=cmd_merge)

    p = sub.add_parser("cache", help="hgplayer 缓存 -> 解密合并")
    p.add_argument("src")
    p.add_argument("--episodes", default="", help="显式选集，如 1-10 或 1,3,5，默认从第 1 集连续合并")
    p.add_argument("--out")
    p.add_argument("--title")
    p.add_argument("--jobs", type=int, default=8)
    p.add_argument("--h264", action="store_true")
    p.add_argument("--no-chapters", action="store_true")
    p.add_argument("--full", action="store_true")
    p.set_defaults(func=cmd_cache)

    p = sub.add_parser("verify", help="体检成片")
    p.add_argument("file")
    p.add_argument("--full", action="store_true")
    p.set_defaults(func=cmd_verify)

    args = ap.parse_args()
    try:
        return args.func(args)
    except (SkillError, OSError, subprocess.TimeoutExpired, ValueError) as e:
        download, _ = _modules()
        detail = "操作超时" if isinstance(e, subprocess.TimeoutExpired) else str(e)
        print("ERROR: " + download._safe_message(detail), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
