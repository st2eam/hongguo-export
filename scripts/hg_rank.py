"""Short drama rankings. Only normalised catalogue fields leave the worker."""
from __future__ import annotations

import hashlib
import http.client
import json
import shutil
import subprocess
import sys
from pathlib import Path
import queue
import re
import tempfile
import threading
import time
import urllib.parse
import urllib.request

if __package__:
    from .hg_integrity import SkillError
    from .hg_process import WorkerProcess
else:
    from hg_integrity import SkillError
    from hg_process import WorkerProcess

TTL = 900
COVER_LIMIT = 4 * 1024 * 1024
DISK_LIMIT = 200 * 1024 * 1024
IDENT = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,95}")
SERIES = re.compile(r"[0-9]{10,24}")
HOST = re.compile(r"p[0-9]+-(?:reading-sign\.fqnovelpic\.com|novel\.byteimg\.com)")


def text(value, size=100):
    if not isinstance(value, str):
        return ""
    return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", "", value).split())[:size]


def valid_cover(url):
    if not isinstance(url, str) or len(url) > 4096 or re.search(r"[\s\\\x00-\x1f\x7f]", url):
        return False
    try:
        p = urllib.parse.urlsplit(url)
        return (p.scheme == "https" and p.port in (None, 443) and p.username is None
                and not p.fragment and bool(HOST.fullmatch(p.hostname or "")))
    except ValueError:
        return False


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = 2

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not valid_cover(newurl):
            raise ValueError("不支持的海报地址")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def read_cover(url):
    if not valid_cover(url):
        raise ValueError("不支持的海报来源")
    with urllib.request.build_opener(SafeRedirect()).open(url, timeout=8) as reply:
        if not valid_cover(reply.geturl()) or int(reply.headers.get("Content-Length", 0)) > COVER_LIMIT:
            raise ValueError("海报响应异常")
        data = reply.read(COVER_LIMIT + 1)
        if not 0 < len(data) <= COVER_LIMIT:
            raise ValueError("海报大小异常")
        return data


def _entry(obj):
    key, name = obj.get("id"), text(obj.get("name"), 20)
    if not name or not isinstance(key, str) or not IDENT.fullmatch(key):
        raise ValueError
    return {"id": key, "name": name}


def movement(change):
    if not isinstance(change, dict):
        return ""
    kind, places = change.get("kind"), change.get("places")
    if type(kind) is not int:
        return ""
    if kind in (1, 2) and type(places) is int and places > 0:
        return ("↑ " if kind == 1 else "↓ ") + str(places)
    return {0: "新上榜", 3: "持平"}.get(kind, "")


def normalise(data, requested=("", "")):
    contents = []
    for raw in data["contents"]:
        if raw.get("id") == "ranklist_celebrity" or raw.get("name") == "演员":
            continue
        boards = [_entry(b) for b in raw.get("boards", [])]
        if boards:
            contents.append({**_entry(raw), "boards": boards})
    key = data["content"], data["board"]
    pairs = {(c["id"], b["id"]) for c in contents for b in c["boards"]}
    if key not in pairs or (requested[0] and key != requested):
        raise ValueError
    items = []
    seen = set()
    promotions = 0
    if not isinstance(data.get("items"), list):
        raise ValueError
    for row in data["items"]:
        sid = row.get("series_id")
        title = text(row.get("title"), 240)
        if not isinstance(sid, str) or not SERIES.fullmatch(sid) or sid in seen or not title or row.get("actor_id"):
            continue
        seen.add(sid)
        count, position = row.get("episode_count"), row.get("position")
        url = row.get("cover_url")
        promoted = row.get("promoted") is True
        promotions += int(promoted)
        number = position - promotions if type(position) is int and position > promotions else 0
        items.append({"id": sid, "title": title, "score": text(row.get("score"), 32),
                      "count": count if type(count) is int and 0 < count <= 10000 else 0,
                      "position": position if type(position) is int and position > 0 else 0,
                      "number": 0 if promoted else number, "promoted": promoted,
                      "movement": movement(row.get("change")),
                      "cover": url if valid_cover(url) else ""})
    cursor = data.get("cursor") if data.get("has_more") else ""
    if not isinstance(cursor, str) or len(cursor) > 24000 or re.search(r"[\x00-\x1f]", cursor):
        cursor = ""
    return {"contents": contents, "content": key[0], "board": key[1], "items": items,
            "cursor": cursor, "time": int(time.time())}


def _positive(value):
    if type(value) not in (int, str) or not re.fullmatch(r"[0-9]{1,5}", str(value)):
        return 0
    number = int(value)
    return number if 0 < number <= 10000 else 0


def season(row):
    """Use the same narrow record for catalogue entries and local associations."""
    if not isinstance(row, dict):
        return None
    sid, title = row.get("id"), text(row.get("title"), 240)
    if not isinstance(sid, str) or not SERIES.fullmatch(sid) or not title:
        return None
    return {"id": sid, "title": title, "count": _positive(row.get("count")), "index": _positive(row.get("index"))}


def _season_counts(ohg, run, ids, album):
    """Fetch the same per-series totals used by single-season downloads."""
    if not ids:
        return {}
    try:
        result = run([ohg, "info", *ids, "--json"], timeout=45)
        if result.returncode:
            return {}
        data = json.loads(result.stdout)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return {}
    counts = {}
    for info in data if isinstance(data, list) else [data]:
        if not isinstance(info, dict) or info.get("id") not in ids:
            continue
        sid = info["id"]
        if sid in counts or info.get("related_album_id") not in (None, "", album):
            counts[sid] = 0
        else:
            counts[sid] = _positive(info.get("episode_count"))
    return counts


def details(ohg, run, series, payload):
    current = season({**series, "index": payload.get("season_index")})
    if not current or not current["count"]:
        raise SkillError("无法确认剧集信息，请重新解析。")
    cover = payload.get("cover_url")
    page = {"current": current, "description": text(payload.get("description"), 4000),
            "cover": cover if valid_cover(cover) else "", "seasons": [current],
            "album": "", "warning": ""}
    album = payload.get("related_album_id")
    if not (payload.get("is_multi_season") or album or current["index"]):
        return page
    try:
        result = run([ohg, "seasons", current["id"], "--json"], timeout=25)
        if result.returncode:
            raise ValueError
        data = json.loads(result.stdout)
        aid = data["id"]
        if not isinstance(aid, str) or not SERIES.fullmatch(aid) or (album and aid != str(album)):
            raise ValueError
        rows = {}
        for raw in data["seasons"]:
            item = season({"id": raw.get("series_id"), "title": raw.get("title"),
                           "count": raw.get("episode_count"), "index": raw.get("index")})
            if item and item["id"] not in rows:
                rows[item["id"]] = item
        if current["id"] not in rows:
            raise ValueError
        # The verified info response takes priority over a stale album entry.
        current["index"] = current["index"] or rows[current["id"]]["index"]
        if rows[current["id"]]["count"] != current["count"]:
            current["directory_count"] = rows[current["id"]]["count"]
        rows[current["id"]] = current
        ids = [sid for sid, row in rows.items() if sid != current["id"] and row["count"]]
        counts = _season_counts(ohg, run, ids, aid)
        if any(not counts.get(sid) for sid in ids):
            page["warning"] = "部分季的详情暂时不可用，显示目录集数，下载前会再次核对。"
        for sid, count in counts.items():
            row = rows[sid]
            if count and row["count"] != count:
                row["directory_count"] = row["count"]
                row["count"] = count
        page.update(album=aid, seasons=sorted(rows.values(), key=lambda row: row["index"] or 10001))
    except (KeyError, ValueError, TypeError, AttributeError, OSError, subprocess.TimeoutExpired):
        page["warning"] = "系列目录暂时不可用，仍可下载本季。"
    return page


def preferred(content):
    boards = content["boards"]
    return next((b["id"] for b in boards if "热播" in b["name"] or "热度" in b["name"]), boards[0]["id"])


def fetch(ohg, run, content="", board="", cursor=""):
    if (content or board) and not (IDENT.fullmatch(content) and IDENT.fullmatch(board)):
        raise SkillError("无效的榜单分类。")
    if cursor and (not board or len(cursor) > 24000 or cursor.startswith("--") or "\x00" in cursor):
        raise SkillError("翻页信息已失效，请刷新。")
    args = [ohg, "rank", "--shorts", "--json"]
    if content:
        args += ["--content", content, "--board", board]
    if cursor:
        args += ["--cursor", cursor]
    response = run(args, timeout=30)
    if response.returncode:
        raise SkillError("暂时无法获取排行榜，请检查网络后重试。")
    try:
        page = normalise(json.loads(response.stdout), (content, board))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise SkillError("榜单数据不完整，请刷新。") from exc
    if not content:
        group = next((c for c in page["contents"] if c["name"] == "全部"), page["contents"][0])
        hot = preferred(group)
        if (group["id"], hot) != (page["content"], page["board"]):
            try:
                return fetch(ohg, run, group["id"], hot)
            except SkillError:
                pass  # Platform default is still a usable, explicitly named board.
    return page


def append_page(first, more):
    if (first["content"], first["board"]) != (more["content"], more["board"]):
        raise ValueError("榜单已切换")
    ids = {item["id"] for item in first["items"]}
    # Position includes sponsored slots. Raw rank resets on every page.
    ads = sum(item["promoted"] for item in first["items"])
    new = [{**item, "number": max(0, item["number"] - ads)}
           for item in more["items"] if item["id"] not in ids]
    cursor = more["cursor"] if new and first["cursor"] != more["cursor"] else ""
    return {**first, "items": first["items"] + new, "cursor": cursor}


def atomic_write(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.close()
            name.replace(path)
        finally:
            tmp.close()
            name.unlink(missing_ok=True)


class RankCache:
    """The page cache is disposable. It never stores media or user settings."""
    def __init__(self, root):
        self.root = Path(root)

    def path(self, key):
        name = hashlib.sha256(json.dumps(key).encode()).hexdigest()
        return self.root / (name + ".json")

    def save(self, page):
        key = page["content"], page["board"]
        try:
            atomic_write(self.path(key), json.dumps(page, ensure_ascii=False).encode())
            groups = page["contents"]
            group = next((c for c in groups if c["name"] == "全部"), groups[0])
            if (group["id"], preferred(group)) == key:
                atomic_write(self.root / "home", json.dumps(key).encode())
        except OSError:
            pass

    def get(self, key):
        try:
            if not key:
                key = tuple(json.loads((self.root / "home").read_text("utf-8")))
            path = self.path(key)
            if path.stat().st_size > 8 * 1024 * 1024:
                return None
            page = json.loads(path.read_text("utf-8"))
            if (page["content"], page["board"]) != key or not 0 < page["time"] <= time.time():
                return None
            # Treat the local cache as untrusted, including cover addresses.
            raw = [{**r, "series_id": r["id"], "episode_count": r["count"], "cover_url": r["cover"]}
                   for r in page["items"]]
            result = normalise({**page, "items": raw, "has_more": bool(page["cursor"])}, key)
            saved = {r["id"]: r for r in page["items"]}
            for item in result["items"]:
                item["movement"] = text(saved[item["id"]].get("movement"), 12)
            result["time"] = page["time"]
            return result
        except (OSError, KeyError, TypeError, ValueError, AttributeError):
            return None


class RankRequest:
    """An isolated worker, with a private result queue per navigation."""
    def __init__(self, config):
        self.cancel = threading.Event()
        self.results = queue.Queue()
        self.thread = threading.Thread(target=self._run, args=(config,), daemon=True)
        self.thread.start()

    def _run(self, config):
        failure = {"type": "error", "message": "无法读取排行榜或剧集信息，请重试。"}
        try:
            with WorkerProcess(Path(__file__).with_name("hg_download.py")) as child:
                child.send(json.dumps(config, ensure_ascii=False))
                result = None
                while not self.cancel.is_set():
                    try:
                        event = child.events.get(timeout=.1)
                    except queue.Empty:
                        continue
                    if event is None:
                        if child.wait() == 0 and result:
                            self.results.put(result)
                        else:
                            self.results.put(failure)
                        return
                    if event["type"] == "error":
                        failure = event
                    else:
                        result = event
        except Exception:
            self.results.put(failure)


def cover_key(url):
    return hashlib.sha256(url.partition("?")[0].encode()).hexdigest()


def thumbnail(data, root):
    # HEIC needs a seekable input. Force a single image demuxer, no network.
    if data.startswith(b"\xff\xd8\xff"):
        fmt = "jpeg_pipe"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        fmt = "png_pipe"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        fmt = "webp_pipe"
    elif data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"mif1", b"heix", b"avif"):
        fmt = "mov"
    else:
        raise ValueError("未知海报格式")
    exe = (Path(sys.executable).parent / "bin/ffmpeg.exe" if getattr(sys, "frozen", False)
           else shutil.which("ffmpeg"))
    if not exe:
        raise ValueError("需要 FFmpeg")
    with tempfile.TemporaryDirectory(dir=root) as folder:
        source = Path(folder) / "image"
        source.write_bytes(data)
        result = subprocess.run(
            [exe, "-nostdin", "-v", "error", "-max_alloc", "67108864", "-protocol_whitelist", "file",
             "-threads", "1", "-max_pixels", "16777216", "-f", fmt, "-i", source,
             "-frames:v", "1", "-vf", "scale=252:336:force_original_aspect_ratio=increase,crop=252:336",
             "-threads", "1", "-c:v", "png", "-f", "image2pipe", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return result.stdout


def is_thumbnail(data):
    return (data.startswith(b"\x89PNG\r\n\x1a\n") and data[16:24] == b"\x00\x00\x00\xfc\x00\x00\x01\x50"
            and len(data) <= 1024 * 1024)


class Covers:
    def __init__(self, root):
        self.root = Path(root)
        self.lock = threading.Lock()
        self.results = queue.Queue()
        self.pending = set()

    def request(self, url):
        key = cover_key(url)
        if len(self.pending) < 4 and key not in self.pending and valid_cover(url):
            self.pending.add(key)
            threading.Thread(target=self._load, args=(key, url), daemon=True).start()

    def _load(self, key, url):
        try:
            result = self.load(url)
        except (ValueError, OSError, subprocess.SubprocessError, RuntimeError, http.client.HTTPException):
            result = b""
        self.results.put((key, result))

    def load(self, url):
        path = self.root / (cover_key(url) + ".png")
        if path.is_file() and path.stat().st_size <= 1024 * 1024:
            data = path.read_bytes()
            if is_thumbnail(data):
                path.touch()
                return data
        self.root.mkdir(parents=True, exist_ok=True)
        data = thumbnail(read_cover(url), self.root)
        if not is_thumbnail(data):
            return b""
        with self.lock:
            atomic_write(path, data)
            files = [(p.stat().st_mtime, p) for p in self.root.glob("*.png")
                     if re.fullmatch("[a-f0-9]{64}", p.stem)]
            total = sum(p.stat().st_size for _, p in files)
            for _, p in sorted(files):
                if total <= DISK_LIMIT:
                    break
                total -= p.stat().st_size
                p.unlink()
        return data
