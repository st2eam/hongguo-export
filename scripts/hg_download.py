"""Desktop download service. No Qt or platform API dependencies in the worker."""
from __future__ import annotations

from collections import deque
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager, redirect_stdout
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

if __package__:
    from .hg_skill import VERSION, SkillError, UA, parse_share, platform_key, safe_name, series_record, integrity, ffmpeg
else:
    from hg_skill import VERSION, SkillError, UA, parse_share, platform_key, safe_name, series_record, integrity, ffmpeg

Event = dict
Emit = Callable[[Event], None]
QUALITIES = ("best", "1080p", "720p", "540p", "480p", "360p", "worst")
HOSTS = frozenset({"novelquickapp.com", "www.novelquickapp.com"})
URL_PATTERN = re.compile(r'https?://[^\s<>"\'\[\]()（）【】《》，。；;]+', re.I)
DIGITS = re.compile(r"\d{10,24}", re.ASCII)
BATCH_SIZE = 6
# ohg child processes share one anonymous-device profile. Concurrent playback
# batches race that profile and can receive empty playback models from Hongguo.
# Keep one transfer process while retaining up to six episode requests inside it.
MAX_BATCHES = 1
MAX_RETRIES = 2


def _share_url(text: str) -> str:
    urls = URL_PATTERN.findall(text)
    if len(urls) != 1:
        raise SkillError("请粘贴一条红果视频链接，或包含一条链接的分享文案。")
    url = urls[0].rstrip(".,;:!?")
    _check_url(url)
    return url


def _check_url(url: str) -> urllib.parse.SplitResult:
    try:
        parts = urllib.parse.urlsplit(url)
        allowed = (parts.scheme.lower() == "https" and parts.hostname in HOSTS
                   and parts.username is None and parts.password is None
                   and parts.port in (None, 443) and "\\" not in url)
    except ValueError:
        allowed = False
    if not allowed:
        raise SkillError("仅支持已知的红果 HTTPS 分享链接或视频页面（novelquickapp.com）。")
    return parts


class _RedfruitRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch_share(url: str) -> tuple[str, str]:
    _check_url(url)
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"})
    try:
        with urllib.request.build_opener(_RedfruitRedirect()).open(request, timeout=20) as response:
            _check_url(response.geturl())
            body = response.read(8 * 1024 * 1024 + 1)
            if len(body) > 8 * 1024 * 1024:
                raise SkillError("分享页面过大，请重新从红果 App 复制分享链接。")
            return response.geturl(), body.decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise SkillError(f"红果分享页面返回 HTTP {exc.code}，请确认链接仍有效。") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SkillError("打不开红果分享页面，请检查网络后重试。") from exc


def _tools() -> tuple[Path, str]:
    if getattr(sys, "frozen", False):
        # The portable worker is in <application>/worker; the tools are siblings of that folder.
        folder = Path(sys.executable).resolve().parents[1] / "bin"
        ohg, ffmpeg, ffprobe = (folder / name for name in ("ohg-windows-amd64.exe", "ffmpeg.exe", "ffprobe.exe"))
        if not all(tool.is_file() for tool in (ohg, ffmpeg, ffprobe)):
            raise SkillError("便携版缺少媒体组件，请完整解压 ZIP 后再启动。")
        os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
        os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")
        return ohg, str(ffprobe)
    system, arch, ext = platform_key()
    ohg = Path(__file__).resolve().parent.parent / "bin" / f"ohg-{system}-{arch}{ext}"
    if not ohg.is_file():
        raise SkillError("缺少当前平台的 ohg 下载器，请完整解压项目的 bin 目录。")
    if os.name != "nt" and not os.access(ohg, os.X_OK):
        raise SkillError("随附的 ohg 没有执行权限，请检查文件权限。")
    if os.name == "nt" and not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")):
        local = os.environ.get("LOCALAPPDATA")
        if local:
            winget = Path(local) / "Microsoft" / "WinGet" / "Packages"
            candidates = sorted(winget.glob("Gyan.FFmpeg*_Microsoft.Winget.Source_*/*/bin"), reverse=True)
            for folder in candidates:
                if all((folder / f"{tool}.exe").is_file() for tool in ("ffmpeg", "ffprobe")):
                    os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")
                    break
    ffprobe = shutil.which("ffprobe")
    if not shutil.which("ffmpeg") or ffprobe is None:
        raise SkillError("找不到 FFmpeg 和 FFprobe。请先安装 FFmpeg（Windows：winget install Gyan.FFmpeg.Essentials），再重新打开软件。")
    return ohg, ffprobe


def _run(args, *, timeout: int) -> subprocess.CompletedProcess:
    # Files, not inherited pipes: a child-of-child retaining stdout cannot hang a timeout.
    kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        process = subprocess.run([str(arg) for arg in args], stdin=subprocess.DEVNULL,
                                 stdout=out, stderr=err, timeout=timeout, **kwargs)
        out.seek(0)
        err.seek(max(0, err.seek(0, os.SEEK_END) - 32 * 1024))
        return subprocess.CompletedProcess(process.args, process.returncode,
                                           out.read(32 * 1024 * 1024).decode("utf-8", "replace"),
                                           err.read(32 * 1024).decode("utf-8", "replace"))


def resolve_link(text: str, ohg: Path, *, fetcher=_fetch_share, run=_run) -> dict:
    url = _share_url(text)
    series_id, title_hint = parse_share(url, fetcher=fetcher, id_keys=("series_id", "seriesId", "video_id"))
    if not isinstance(series_id, str) or DIGITS.fullmatch(series_id) is None:
        raise SkillError("没能从这个页面确认剧集。请在红果 App 里点「分享 → 复制链接」后重试。")
    return resolve_id(series_id, ohg, title_hint=title_hint, run=run, strict=False)


def resolve_id(series_id, ohg, *, title_hint="", run=_run, strict=True, details=False):
    if not isinstance(series_id, str) or not DIGITS.fullmatch(series_id):
        raise SkillError("无效的剧集编号。")
    result = run([ohg, "info", series_id, "--json"], timeout=45)
    if result.returncode != 0:
        raise SkillError("下载器未能确认这个链接对应的剧集，请检查链接或稍后重试。")
    try:
        payload = json.loads(result.stdout)
        canonical = str(payload["id"])
        raw_count = payload["episode_count"]
        if strict and not re.fullmatch(r"[0-9]{1,5}", str(raw_count)):
            raise ValueError
        count = int(raw_count)
        title = payload.get("title") or title_hint
        if strict and canonical != series_id:
            raise SkillError("剧集编号发生变化，请刷新排行榜。")
        if DIGITS.fullmatch(canonical) is None or not 0 < count <= 10_000 or not isinstance(title, str) or not title.strip():
            raise ValueError
    except (TypeError, KeyError, ValueError) as exc:
        raise SkillError("剧集信息不完整，未开始下载。请尝试新的红果分享链接。") from exc
    title = " ".join(title.split())[:240]
    series = series_record(canonical, title, count, payload.get("season_index"))
    if details:
        if __package__:
            from . import hg_rank
        else:
            import hg_rank
        return hg_rank.details(ohg, run, series, payload)
    return series


def episode_numbers(selection: str, total: int) -> list[int]:
    if not 0 < total <= 10_000:
        raise ValueError("无效的剧集数量，请重新解析链接。")
    if not selection.strip():
        return list(range(1, total + 1))
    episodes = set()
    for part in selection.replace("，", ",").split(","):
        match = re.fullmatch(r"([0-9]{1,5})(?:\s*-\s*([0-9]{1,5}))?", part.strip())
        if match is None:
            raise ValueError("集数格式应为 5、1-10 或 1-10,12。")
        first, last = int(match[1]), int(match[2] or match[1])
        if not 1 <= first <= last <= total:
            raise ValueError(f"集数必须介于 1 和 {total} 之间，范围由小到大。")
        episodes.update(range(first, last + 1))
    return sorted(episodes)


_SEASON_SUFFIX = re.compile(
    r"[(（【\[]?\s*第\s*(\d{1,5}|[一二三四五六七八九]?十[一二三四五六七八九]?|[一二三四五六七八九])"
    r"\s*季\s*[)）】\]]?$"
)


def _season_number(token: str) -> int:
    if token.isdecimal():
        return int(token)
    digits = "零一二三四五六七八九"
    tens, unit, ones = token.partition("十")
    if not unit:
        return digits.index(token)
    return digits.index(tens or "一") * 10 + digits.index(ones or "零")


def _target_name(series: dict, quality: str) -> str:
    title = series["title"].strip()
    index = series.get("index")
    if type(index) is not int or not 0 < index <= 10000:
        index = None
    # Prefer the catalogue index, falling back to a season suffix on older titles.
    match = _SEASON_SUFFIX.search(title)
    if match and (base := title[:match.start()].rstrip(" _-·—")):
        index = index or _season_number(match[1])
        if index:
            title = base
    title = safe_name(title).strip(" .") or "红果剧集"
    if re.fullmatch(r"(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])", title.split(".", 1)[0]):
        title = "红果_" + title
    season = f"_第{index}季" if index else ""
    return f"{title}{season}_{quality}.mp4"


def plan_seasons(seasons, quality, directory, active):
    """Validate the entire selection before enqueuing the first task."""
    if not directory or not Path(directory).is_dir() or quality not in QUALITIES:
        raise ValueError("请选择有效的保存目录和画质。")
    seen, outputs, plan = set(), {}, []
    for item in seasons:
        sid, title, count = item["id"], item["title"], item["count"]
        if (not DIGITS.fullmatch(sid) or sid in seen or not title.strip()
                or type(count) is not int or not 0 < count <= 10000):
            raise ValueError("所选季重复或没有可用分集，请刷新后重试。")
        if sid in active:
            raise ValueError(f"《{title}》已有进行中的任务，请取消勾选该季。")
        seen.add(sid)
        series = series_record(sid, title, count, item.get("index"))
        name = _target_name(series, quality)
        outputs.setdefault(name.casefold(), []).append(len(plan))
        plan.append(series)
        if "directory_count" in item:
            plan[-1]["directory_count"] = item["directory_count"]
    # Titles may be identical, including after Windows filename sanitisation.
    for matches in outputs.values():
        if len(matches) > 1:
            for i in matches:
                plan[i]["title"] = f"[{plan[i]['id']}] {plan[i]['title']}"
    names = set()
    for item in plan:
        name = _target_name(item, quality)
        if name.casefold() in names or os.path.lexists(Path(directory) / name):
            raise ValueError(f"文件名冲突：{name}。请更换目录或调整选季。")
        names.add(name.casefold())
    return plan


def _filename(episode: int) -> str:
    return f"第{episode:03d}集.mp4"


@contextmanager
def _workspace_lock(path: Path):
    if path.is_symlink():
        raise SkillError("缓存锁路径异常。")
    stream = path.open("a+b")
    try:
        try:
            stream.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise SkillError("已有窗口正在处理这部剧和这档画质，请等待或选择另一个保存目录。") from exc
        yield
    finally:
        stream.close()


class _Manifest:
    """Only the scheduler writes records. A cache hit requires a fresh content check."""
    def __init__(self, directory: Path, catalog: dict[int, dict], probe: str, encoder: str):
        self.directory = directory
        self.catalog = catalog
        self.probe = probe
        self.encoder = encoder
        self.file = directory / "completed.json"
        self.completed = directory / "episodes"
        self.completed.mkdir(exist_ok=True)
        if (self.completed.resolve() != directory.resolve() / "episodes"
                or self.completed.is_symlink() or self.file.is_symlink()):
            raise SkillError("下载缓存指向了其他目录，请选择一个新的保存目录。")
        try:
            doc = json.loads(self.file.read_text(encoding="utf-8")) if self.file.exists() else {}
            if not isinstance(doc, dict) or (doc and doc.get("version") != 2):
                raise ValueError
            self.records = doc.get("episodes", {})
            if not isinstance(self.records, dict):
                raise ValueError
        except (ValueError, OSError) as exc:
            raise SkillError("下载缓存的完成清单不能读取，请选择另一个保存目录。") from exc

    def path(self, episode: int) -> Path:
        return self.completed / _filename(episode)

    def inspect(self, n, path):
        identity = self.catalog[n]
        return {**identity, **integrity.inspect_clip(path, self.probe, self.encoder, identity["expected"])}

    def valid(self, episode: int) -> int | None:
        path = self.path(episode)
        record = self.records.get(str(episode))
        if not isinstance(record, dict) or path.is_symlink():
            return None
        if any(record.get(k) != v for k, v in self.catalog[episode].items()):
            return None
        try:
            if path.stat().st_size == record.get("size") and self.inspect(episode, path) == record:
                return record["size"]
        except integrity.StreamHashFormatError:
            raise
        except (OSError, SkillError):
            pass
        return None

    def commit_batch(self, clips: dict[int, tuple[Path, dict]], discard=()) -> dict[int, int]:
        changed = False
        for n in discard:
            if self.records.pop(str(n), None) is not None:
                changed = True
        if not clips and not changed:
            return {}
        for episode, (source, record) in clips.items():
            source.replace(self.path(episode))
            self.records[str(episode)] = record
        descriptor, name = tempfile.mkstemp(dir=self.directory, prefix=".manifest-", suffix=".json")
        temp = Path(name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump({"version": 2, "episodes": self.records}, stream, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            temp.replace(self.file)
        finally:
            temp.unlink(missing_ok=True)
        return {n: record["size"] for n, (_, record) in clips.items()}


def _log(emit, stage, message):
    if emit:
        emit({"type": "log", "message": f"【{stage}】{message}"})


def _catalog(ohg, series, quality, emit=None, *, full=False):
    start = time.monotonic()
    sid, expected = series["id"], series["count"]
    try:
        result = _run([ohg, "episodes", sid, "--json"], timeout=60)
    except subprocess.TimeoutExpired as exc:
        raise SkillError("【清单】请求超时（60 秒），请检查网络后重试。") from exc
    if result.returncode:
        raise SkillError(f"【清单】读取失败（下载器退出码 {result.returncode}），请重新解析后重试。")
    try:
        payload = json.loads(result.stdout)
    except ValueError as exc:
        raise SkillError("【清单】下载器返回的分集清单不是有效 JSON，请重试。") from exc
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise SkillError("【清单】返回数据缺少分集列表，请重新解析。")
    numbers = [r["number"] for r in items if isinstance(r, dict) and type(r.get("number")) is int]
    span = f"{min(numbers)}–{max(numbers)}" if numbers else "无有效集号"
    page = "分页状态未知"
    if payload.get("has_more") is False:
        page = "已到末页"
    elif payload.get("has_more"):
        page = "仍有下一页"
    _log(emit, "清单", f"预期 {expected} 集，返回 {len(items)} 条，集号 {span}，"
         f"不同集号 {len(set(numbers))} 个，{page}，耗时 {time.monotonic() - start:.2f} 秒。")
    # Only an implicit full-season request can follow a revised total. Never
    # infer it from the last row, or resize a manual range or the final recheck.
    if full and len(items) != expected and payload.get("has_more") is False and 0 < len(items) <= 10000:
        _log(emit, "复核", "任务集数与清单不同，正在重新读取同一剧集的单季详情。")
        try:
            fresh = resolve_id(sid, ohg, run=_run)["count"]
        except (SkillError, subprocess.TimeoutExpired, OSError) as exc:
            raise SkillError(f"【复核】任务 {expected} 集，清单 {len(items)} 条，无法核实单季详情，未调整集数。") from exc
        _log(emit, "复核", f"单季详情 {fresh} 集，清单 {len(items)} 条。")
        if fresh != len(items):
            missing = sorted(set(range(1, fresh + 1)) - set(numbers))
            gap = f"缺少第 {integrity.indices(missing[:12])} 集。" if missing else ""
            if len(missing) > 12:
                gap = f"共缺 {len(missing)} 集，前 12 个缺失集号为 {integrity.indices(missing[:12])}。"
            raise SkillError(f"【复核】单季详情 {fresh} 集与清单 {len(items)} 条不符。{gap}已停止，请稍后重试。")
        expected = fresh
    try:
        return integrity.catalog(payload, sid, expected, quality)
    except SkillError as exc:
        raise SkillError(f"【清单】{exc}") from exc


def _reported_sizes(stdout: str, batch: list[int], stage: Path) -> dict[int, int]:
    sizes = {}
    for line in stdout.splitlines():
        fields = line.split("\t")
        if len(fields) != 3 or not fields[0].strip().isascii() or not fields[0].strip().isdigit():
            continue
        try:
            episode = int(fields[0])
            size = int(fields[2].strip())
            path = Path(fields[1].strip())
            expected = stage / _filename(episode)
            if (episode in batch and size > 0 and path.is_absolute() and path.parent.resolve() == stage.resolve()
                    and re.fullmatch(r"第[0-9]{3,5}集\.mp4", path.name)
                    and int(path.name[1:-5]) == episode and path.is_file()
                    and not path.is_symlink() and path.stat().st_size == size):
                if path.name != expected.name:
                    if os.path.lexists(expected):
                        raise SkillError(f"第 {episode} 集下载文件重名。")
                    path.rename(expected)
                if episode in sizes:
                    raise SkillError(f"第 {episode} 集回执重复。")
                sizes[episode] = size
        except (ValueError, OSError):
            continue
    return sizes


def _batch_error(stderr: str, exit_code: int, pending: list[int]) -> SkillError:
    stderr = stderr.casefold()
    indices = "、".join(map(str, pending))
    if "no space" in stderr or "not enough space" in stderr or "disk full" in stderr:
        reason = "保存盘空间不足"
    elif _transient(stderr):
        reason = "网络连接异常或下载超时"
    elif "403" in stderr or "404" in stderr:
        reason = "片源暂不可用"
    elif "ffmpeg" in stderr:
        reason = "媒体工具未能处理这个片源"
    else:
        reason = "下载器没有交付可用的分集文件"
    return SkillError(f"第 {indices} 集未完成：{reason}（下载器退出码 {exit_code}）。可以重试，已完成的分集会保留。")


def _transient(stderr: str) -> bool:
    return bool(re.search(r"\b(timeout|timed out|connection|network|eof|429|502|503|504)\b", stderr, re.I))


class _Progress:
    def __init__(self, chosen: list[int], completed: dict[int, int]):
        self.chosen = chosen
        self.completed = completed
        self.samples: deque[tuple[int, int, float]] = deque(maxlen=12)

    def record(self, committed: dict[int, int], seconds: float) -> None:
        if committed:
            self.completed.update(committed)
            self.samples.append((len(committed), sum(committed.values()), max(seconds, .001)))

    def event(self, *, paused: bool = False) -> Event:
        done, total = len(self.completed), len(self.chosen)
        downloaded = sum(self.completed.values())
        samples = sum(count for count, _, _ in self.samples)
        seconds = sum(duration for _, _, duration in self.samples)
        rate = sum(size for _, size, _ in self.samples) / seconds if seconds and not paused else None
        eta = 0.0 if done == total else ((total - done) * seconds / samples if samples and not paused else None)
        estimate = downloaded if done == total else (downloaded * total // done if done >= min(total, 3) else None)
        return {"type": "progress", "done": done, "total": total, "downloaded": downloaded,
                "estimated_total": estimate, "speed": rate, "eta": eta}


class _Control:
    def __init__(self, stream):
        self.condition = threading.Condition()
        self.paused = False
        threading.Thread(target=self._listen, args=(stream,), daemon=True).start()

    def _listen(self, stream) -> None:
        for line in stream:
            action = line.decode("ascii", "ignore").strip()
            with self.condition:
                if action in ("pause", "resume"):
                    self.paused = action == "pause"
                    self.condition.notify_all()

    def boundary(self, emit: Emit, progress: _Progress) -> None:
        with self.condition:
            if not self.paused:
                return
            emit({"type": "state", "state": "paused", "message": "已暂停，已下载的分集已保存。"})
            emit(progress.event(paused=True))
            self.condition.wait_for(lambda: not self.paused)
        emit({"type": "state", "state": "downloading", "message": "继续下载剩余分集。"})
        emit(progress.event())


def _check_clip(manifest, n, path, size):
    record = manifest.inspect(n, path)
    if record["size"] != size:
        raise SkillError("文件大小与下载回执不符")
    return path, record


def _fetch_batch(ohg: Path, series_id: str, quality: str, stage: Path, batch: list[int]):
    try:
        result = _run([ohg, "download", series_id, "--episodes", ",".join(map(str, batch)),
                       "--dir", stage, "--jobs", len(batch), "--quality", quality], timeout=300)
    except subprocess.TimeoutExpired:
        result = subprocess.CompletedProcess([], -1, "", "timeout")
    return result, _reported_sizes(result.stdout, batch, stage)


def _download_missing(missing: list[int], manifest: _Manifest, progress: _Progress, control: _Control,
                      emit: Emit, ohg: Path, probe: str, series_id: str, quality: str,
                      jobs: int = BATCH_SIZE * MAX_BATCHES) -> None:
    # Retry rounds include both members of a duplicate pair, even across batches/cache.
    attempts = {n: 0 for n in progress.chosen}
    capacity = min(MAX_BATCHES, max(1, jobs // BATCH_SIZE))
    while missing:
        retry = max(attempts[n] for n in missing)
        if retry:
            _log(emit, "重试", f"第 {retry}/{MAX_RETRIES} 轮，{len(missing)} 集待重试，等待 {2 ** (retry - 1)} 秒。")
            time.sleep(2 ** (retry - 1))
        for n in missing:
            attempts[n] += 1
        failures = _transfer_round(missing, manifest, progress, control, emit, ohg, series_id,
                                   quality, capacity, min(BATCH_SIZE, jobs))
        if not failures:
            return
        message = "；".join(f"第 {integrity.indices(group)} 集未完成：{reason}"
                           for reason, group in failures.items())
        missing = sorted(set().union(*failures.values()))
        if any(attempts[n] > MAX_RETRIES for n in missing):
            raise SkillError(message + "。已达到重试上限，未合并成片。")
        capacity = max(1, capacity // 2)
        emit({"type": "retry", "message": message + "。正在重试异常分集。"})


def _transfer_round(missing, manifest, progress, control, emit, ohg, series_id, quality, capacity, batch_size):
    pending = deque(missing[i:i + batch_size] for i in range(0, len(missing), batch_size))
    limit = min(capacity, len(pending))
    failures = {}
    running = {}
    checking = deque()
    # Remember rejected duplicates until the round ends so a third copy cannot slip through.
    observed = {n: manifest.records[str(n)] for n in progress.completed}
    last = time.monotonic()

    def can_dispatch():
        return (pending and not control.paused and len(running) < limit
                and len(running) + len(checking) < capacity + 1)

    emit({"type": "log", "message": f"并行下载，最多同时处理 {min(limit * batch_size, len(missing))} 集。"})
    with tempfile.TemporaryDirectory(dir=manifest.directory, prefix="attempt-") as tmp, \
            ThreadPoolExecutor(max_workers=limit) as transfers, \
            ThreadPoolExecutor(max_workers=4) as checks:
        while running or checking or pending:
            if not running and not checking and control.paused:
                control.boundary(emit, progress)
                last = time.monotonic()
            while can_dispatch():
                batch = pending.popleft()
                stage = Path(tmp) / str(batch[0])
                stage.mkdir()
                _log(emit, "下载", f"下载第 {integrity.indices(batch)} 集。")
                started = time.monotonic()
                future = transfers.submit(_fetch_batch, ohg, series_id, quality, stage, batch)
                running[future] = batch, stage, started
            if running and not checking:
                wait(running, return_when=FIRST_COMPLETED)
            for future in [f for f in running if f.done()]:
                batch, stage, started = running.pop(future)
                result, reported = future.result()
                probes = {n: checks.submit(_check_clip, manifest, n, stage / _filename(n), size)
                          for n, size in reported.items()}
                checking.append((batch, result, probes, started))
            if not checking:
                continue
            batch, result, probes, started = checking[0]
            if can_dispatch() and not result.returncode and len(probes) == len(batch):
                continue
            checking.popleft()
            verified = {}
            for n, check in probes.items():
                try:
                    verified[n] = check.result()
                    observed[n] = verified[n][1]
                except integrity.StreamHashFormatError as exc:
                    raise SkillError(f"第 {n} 集校验失败，{exc}。已停止下载。") from exc
                except SkillError as exc:
                    failures.setdefault(str(exc), set()).add(n)
            duplicate = integrity.duplicates(observed)
            if duplicate:
                failures["不同集号的音视频内容完全相同"] = duplicate
                for n in duplicate:
                    verified.pop(n, None)
                    progress.completed.pop(n, None)
            for n, (_, record) in verified.items():
                warning = integrity.short_warning(n, record)
                if warning:
                    emit({"type": "warning", "episode": n, "message": warning})
            committed = manifest.commit_batch(verified, duplicate)
            timed_out = result.returncode == -1 and result.stderr == "timeout"
            status = "请求超时（300 秒）" if timed_out else f"退出码 {result.returncode}"
            _log(emit, "批次", f"第 {integrity.indices(batch)} 集，{status}，"
                 f"收到 {len(probes)}/{len(batch)} 集，校验入库 {len(committed)} 集，"
                 f"{sum(committed.values()) / 1048576:.2f} MiB，含校验耗时 {time.monotonic() - started:.1f} 秒。")
            if committed or duplicate:
                now = time.monotonic()
                progress.record(committed, now - last)
                last = now
                emit(progress.event())
            failed = [n for n in batch if n not in probes]
            if failed:
                if result.returncode and not _transient(result.stderr):
                    raise _batch_error(result.stderr, result.returncode, failed)
                reason = "网络连接异常或下载超时" if _transient(result.stderr) else "未收到有效分集文件"
                failures.setdefault(reason, set()).update(failed)
                limit = max(1, limit // 2)
            elif result.returncode:
                raise SkillError(f"下载器异常退出（退出码 {result.returncode}）。已缓存分集，未合并。")
    return failures


def _prepare(workspace, series, episodes, quality, emit, control, ohg, probe, jobs, *, full=False):
    emit({"type": "state", "state": "downloading", "message": f"正在核对分集信息，共 {len(episodes)} 集。"})
    _log(emit, "任务", f"版本 {VERSION}，剧集编号 {series['id']}，画质 {quality}，"
         f"{'整季' if full else '指定集数'}，任务总集数 {series['count']}，选中 {len(episodes)} 集。")
    if "directory_count" in series:
        _log(emit, "集数", f"系列目录 {series['directory_count']} 集，单季详情 {series['count']} 集，采用单季详情。")
    if full and episodes != list(range(1, series["count"] + 1)):
        raise SkillError("整季任务的选集范围不完整，请重新解析。")
    catalog = _catalog(ohg, series, quality, emit, full=full)
    if full and len(catalog) != series["count"]:
        old_count = series["count"]
        series = {**series, "count": len(catalog)}
        episodes = sorted(catalog)
        emit({"type": "catalog", "count": len(catalog),
              "message": f"【校正】单季详情与完整清单一致，整季从 {old_count} 集调整为 {len(catalog)} 集。"})
    if not episodes or episodes != sorted(set(episodes)) or not set(episodes) <= catalog.keys():
        raise SkillError("选集与分集清单不符。")
    start = time.monotonic()
    manifest = _Manifest(workspace, catalog, probe, ffmpeg())
    _log(emit, "缓存", f"清单校验通过，开始核验 {sum(str(n) in manifest.records for n in episodes)} 条本地完成记录。")
    with ThreadPoolExecutor(max_workers=4) as pool:
        sizes = pool.map(manifest.valid, episodes)
        completed = {n: size for n, size in zip(episodes, sizes) if size is not None}
    duplicate = integrity.duplicates({n: manifest.records[str(n)] for n in completed})
    if duplicate:
        emit({"type": "log", "message": f"缓存第 {integrity.indices(duplicate)} 集内容重复，重新下载。"})
        for n in duplicate:
            completed.pop(n)
    missing = [n for n in episodes if n not in completed]
    _log(emit, "缓存", f"可复用 {len(completed)} 集，待下载 {len(missing)} 集，耗时 {time.monotonic() - start:.1f} 秒。")
    manifest.commit_batch({}, missing)
    progress = _Progress(episodes, completed)
    emit(progress.event())
    if completed:
        emit({"type": "log", "message": f"已核对 {len(completed)} 个本地分集，继续时将跳过。"})
        for n in completed:
            warning = integrity.short_warning(n, manifest.records[str(n)])
            if warning:
                emit({"type": "warning", "episode": n, "message": warning})
    _download_missing(missing, manifest, progress, control, emit, ohg, probe, series["id"], quality, jobs)
    control.boundary(emit, progress)
    if set(progress.completed) != set(episodes):
        raise SkillError("仍有分集未下载，未合并成片。")
    # ohg selects by number. Do not publish if the catalogue changed during transfer.
    if missing:
        _log(emit, "复核", f"已完成 {len(episodes)} 集，合并前再次比对分集身份与时长。")
        current = _catalog(ohg, series, quality, emit)
        changed = [n for n in episodes if current[n] != catalog[n]]
        if changed:
            manifest.commit_batch({}, changed)
            raise SkillError(f"下载期间第 {integrity.indices(changed)} 集信息改变，请重新解析。")
    return [manifest.path(n) for n in episodes], episodes


def _export(config: dict, emit: Emit, control: _Control, ohg: Path, probe: str) -> None:
    if __package__:
        from .hg_media import merge_episodes
    else:
        from hg_media import merge_episodes

    series, episodes, quality = config["series"], config["episodes"], config["quality"]
    directory = Path(config["directory"]).resolve(strict=True)
    if not directory.is_dir():
        raise SkillError("请选择有效的保存文件夹。")
    if not DIGITS.fullmatch(series["id"]) or quality not in QUALITIES:
        raise SkillError("剧集 ID 或画质无效。")
    output = directory / _target_name(series, quality)
    if os.path.lexists(output):
        raise SkillError(f"保存目录已有同名成片：{output.name}。为避免覆盖，请选择其他保存文件夹。")
    workspace = directory / ".hongguo-cache" / "v2" / f"{series['id']}-{quality}"
    if workspace.resolve() != workspace:
        raise SkillError("下载缓存指向了其他目录，请选择新的保存文件夹。")
    workspace.mkdir(parents=True, exist_ok=True)
    with _workspace_lock(workspace / ".lock"):
        inputs, episodes = _prepare(workspace, series, episodes, quality, emit, control, ohg, probe,
                                    BATCH_SIZE * MAX_BATCHES, full=config.get("full_series") is True)
        publish_dir = Path(tempfile.mkdtemp(dir=workspace, prefix="publish-"))
        staged = publish_dir / output.name

        def notify(stage: str, message: str) -> None:
            emit({"type": "state", "state": stage, "message": message})
        try:
            start = time.monotonic()
            with redirect_stdout(sys.stderr):
                merge_episodes(inputs, staged, on_stage=notify, numbers=episodes)
            _log(emit, "成片", f"{len(episodes)} 集合并与体检通过，{staged.stat().st_size / 1048576:.2f} MiB，"
                 f"耗时 {time.monotonic() - start:.1f} 秒。")
        except BaseException:
            shutil.rmtree(publish_dir, ignore_errors=True)
            raise
    emit({"type": "publish", "staged": str(staged), "path": str(output)})


def _worker() -> int:
    # Unbuffered so the daemon control reader never holds a buffered-stdin lock at shutdown.
    control_input = os.fdopen(os.dup(sys.stdin.fileno()), "rb", buffering=0)
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    public = sys.stdout
    def emit(event: Event) -> None:
        public.write(json.dumps(event, ensure_ascii=False) + "\n")
        public.flush()
    # Startup gate: the parent assigns this process to its Job Object before sending data.
    line = control_input.readline()
    if not line:
        control_input.close()
        return 1
    try:
        config = json.loads(line)
        ohg, probe = _tools()
        if config["operation"] == "ranking":
            import hg_rank
            control_input.close()
            page = hg_rank.fetch(ohg, _run, config.get("content", ""), config.get("board", ""),
                                 config.get("cursor", ""))
            emit({"type": "ranking", "page": page})
        elif config["operation"] == "details":
            control_input.close()
            emit({"type": "details", "page": resolve_id(config["id"], ohg, details=True)})
        elif config["operation"] in ("resolve", "rank_info"):
            control_input.close()
            if config["operation"] == "rank_info":
                series = resolve_id(config["id"], ohg)
            else:
                series = resolve_link(config["text"], ohg)
            emit({"type": "resolved", "series": series, "message": f"已解析 · 共 {series['count']} 集"})
        elif config["operation"] == "download":
            _export(config, emit, _Control(control_input), ohg, probe)
        else:
            raise SkillError("未知操作。")
        return 0
    except SkillError as exc:
        emit({"type": "error", "message": _safe_message(str(exc))})
    except subprocess.TimeoutExpired:
        emit({"type": "error", "message": "操作超时。请检查网络或磁盘后重试，已缓存分集不会重下。"})
    except FileNotFoundError:
        emit({"type": "error", "message": "找不到保存文件夹或媒体工具，请检查路径后重试。"})
    except PermissionError:
        emit({"type": "error", "message": "无法读写保存文件夹或文件被占用，请检查权限后重试。"})
    except OSError as exc:
        code = getattr(exc, "winerror", None) or exc.errno
        detail = f"（错误码 {code}）" if code else ""
        emit({"type": "error", "message": f"文件或媒体处理失败{detail}。请检查磁盘空间及工具安装。"})
    except Exception as exc:
        emit({"type": "error", "message": f"后台处理异常（{type(exc).__name__}），请检查依赖或重试。"})
    return 1


def _safe_message(message: str) -> str:
    message = re.sub(r"https?://\S+", "[链接已省略]", message, flags=re.I)
    message = re.sub(r"(?i)\b[0-9a-f]{32,}\b", "[已省略]", message)
    message = re.sub(r"(?i)\b(spade_a|encrypt_(?:did|uid)|decryption_key|device_id|user_id)\s*[:= ]\s*\S+", "[已省略]", message)
    return message[:600].strip()


def _publish(staged: Path, output: Path) -> None:
    if os.name == "nt":
        staged.rename(output)  # Windows rename fails if the destination exists.
    else:
        os.link(staged, output)  # Atomic no-overwrite publish on the same volume.
        staged.unlink()
    try:
        staged.parent.rmdir()
    except OSError:
        pass


class _Operation:
    def __init__(self, config: dict, initial: str):
        self.config = config
        self.state = initial
        self.cancel = threading.Event()
        self.commands: queue.Queue[str] = queue.Queue()


class DownloadScheduler:
    """FIFO across tabs. Allow one transfer and one post-processing job to overlap."""
    def __init__(self):
        self._lock = threading.Lock()
        self._pending = deque()
        self._active = set()
        self._transfer = None

    def submit(self, op, start):
        with self._lock:
            self._pending.append((op, start))
            self._dispatch()
            return op in self._active

    def cancel_pending(self, op):
        with self._lock:
            for item in self._pending:
                if item[0] is op:
                    self._pending.remove(item)
                    self._dispatch()
                    return True
            return False

    def release(self, op, *, finished=False):
        with self._lock:
            if op is self._transfer:
                self._transfer = None
            if finished:
                self._active.discard(op)
            self._dispatch()

    def _dispatch(self):
        if not self._pending or self._transfer is not None or len(self._active) >= 2:
            return
        op, start = self._pending[0]
        # The worker retains its cache lock during merge and verification.
        if any(job.config["series"]["id"] == op.config["series"]["id"]
               and job.config["quality"] == op.config["quality"] for job in self._active):
            return
        self._pending.popleft()
        self._active.add(op)
        self._transfer = op
        threading.Thread(target=start, args=(op,), daemon=True).start()


class DownloadService:
    """One independent task per tab. Resolution never waits for the download queue."""
    def __init__(self, emit: Emit, scheduler: DownloadScheduler | None = None):
        self._emit = emit
        self._scheduler = scheduler or DownloadScheduler()
        self._lock = threading.RLock()
        self._active: _Operation | None = None

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._active is not None

    def resolve(self, text: str) -> None:
        try:
            _share_url(text)
        except SkillError as exc:
            raise ValueError(str(exc)) from exc
        self._start({"operation": "resolve", "text": text}, "resolving", "正在确认红果剧集信息。")

    def download(self, series: dict, episodes: str, quality: str, directory: str) -> None:
        try:
            series_id, title, count = series["id"], series["title"], series["count"]
            if not DIGITS.fullmatch(series_id) or not isinstance(title, str) or not title.strip():
                raise ValueError("请先解析并确认剧集。")
            selected = episode_numbers(episodes, count)
        except (KeyError, TypeError) as exc:
            raise ValueError("请先解析并确认剧集。") from exc
        if quality not in QUALITIES or not directory.strip():
            raise ValueError("请选择保存目录和有效画质。")
        self._start({"operation": "download", "series": dict(series), "episodes": selected,
                     "full_series": not episodes.strip(),
                     "quality": quality, "directory": directory}, "downloading", "正在检查下载环境。")

    def _start(self, config: dict, state: str, message: str) -> None:
        with self._lock:
            if self._active is not None:
                raise ValueError("已有一个任务正在运行。")
            op = self._active = _Operation(config, state)
            if config["operation"] == "download":
                if not self._scheduler.submit(op, self._run_download):
                    op.state = "queued"
                    self._emit({"type": "state", "state": "queued", "message": "已加入队列，轮到时将自动开始。"})
                return
            self._emit({"type": "state", "state": state, "message": message})
            threading.Thread(target=self._execute, args=(op,), daemon=True).start()

    def _run_download(self, op):
        try:
            with self._lock:
                if not op.cancel.is_set() and op.state != "pausing":
                    op.state = "downloading"
                    self._emit({"type": "state", "state": op.state, "message": "正在检查下载环境。"})
            self._execute(op)
        finally:
            self._scheduler.release(op, finished=True)

    def pause(self) -> None:
        self._control("pause", {"downloading"}, "pausing", "已停止分发新任务，当前批次完成后暂停。")

    def resume(self) -> None:
        self._control("resume", {"pausing", "paused"}, "downloading", "正在继续下载。")

    def _control(self, command: str, states: set[str], next_state: str, message: str) -> None:
        with self._lock:
            op = self._active
            if op is None or op.cancel.is_set() or op.state not in states:
                return
            op.state = next_state
            op.commands.put(command)
            self._emit({"type": "state", "state": next_state, "message": message})

    def cancel(self) -> None:
        with self._lock:
            op = self._active
            if op is None or op.cancel.is_set():
                return
            op.cancel.set()
            if op.state == "queued" and self._scheduler.cancel_pending(op):
                self._active = None
                self._emit(self._finished("cancelled", "已从下载队列移除。"))
                return
            self._emit({"type": "state", "state": "cancelling", "message": "正在停止此任务，已保存的分集将保留。"})

    def _execute(self, op: _Operation) -> None:
        final: Event | None = None
        error: str | None = None
        control_failed = False
        try:
            from hg_process import WorkerProcess
            with WorkerProcess(Path(__file__).resolve()) as child:
                if not op.cancel.is_set():
                    child.send(json.dumps(op.config, ensure_ascii=False))
                while not op.cancel.is_set():
                    try:
                        while True:
                            child.send(op.commands.get_nowait())
                    except queue.Empty:
                        pass
                    try:
                        event = child.events.get(timeout=.1)
                    except queue.Empty:
                        continue
                    if event is None:
                        break
                    kind = event.get("type")
                    if kind in ("resolved", "publish"):
                        final = event
                    elif kind == "error":
                        error = event["message"]
                    else:
                        with self._lock:
                            if not op.cancel.is_set():
                                if kind == "state":
                                    if event["state"] == "merging":
                                        self._scheduler.release(op)
                                    # The worker may report the initial stage after the user requested a pause.
                                    if event["state"] == "downloading" and op.state == "pausing":
                                        continue
                                    op.state = event["state"]
                                self._emit(event)
                if op.cancel.is_set():
                    child.stop()
                elif child.wait() != 0:
                    final = None
                    error = error or "后台任务异常退出，请检查网络或媒体工具后重试。"
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            final = None
            control_failed = True
            error = _safe_message(str(exc)) if isinstance(exc, RuntimeError) else "无法启动或关闭后台任务，请重试。"
        with self._lock:
            if op.cancel.is_set() and not control_failed:
                final = self._finished("cancelled", "任务已取消，已完成分集仍可继续使用。")
            elif not error and final and final["type"] == "publish":
                staged, output = Path(final["staged"]), Path(final["path"])
                try:
                    _publish(staged, output)
                    final = self._finished("success", "章节、时间轴及完整音视频解码检查通过。", str(output))
                except FileExistsError:
                    final = self._finished("failed", "保存目录已出现同名文件，未覆盖。请更换保存目录后重试。")
                except OSError:
                    final = self._finished("failed", "成片已校验，但无法移入保存目录。请检查磁盘和文件权限。")
            elif not final or error:
                final = self._finished("failed", error or "任务未完成，请重试。")
            self._active = None
            self._emit(final)

    @staticmethod
    def _finished(outcome: str, message: str, path: str | None = None) -> Event:
        return {"type": "finished", "outcome": outcome, "message": message, "path": path}


if __name__ == "__main__" and sys.argv[1:] == ["--worker"]:
    raise SystemExit(_worker())
