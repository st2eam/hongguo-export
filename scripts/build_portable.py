"""Build the Windows x64 portable ZIP from a Python environment with Qt and PyInstaller."""
from __future__ import annotations

import argparse
import hashlib
from importlib import metadata
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
NAME = "HongguoDownloader"
DOWNLOADER_NAME = "ohg-windows-amd64.exe"
OHG_VERSION = "v0.4.1"


def fetch_notice(url: str, marker: bytes, destination: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "HongguoExport-PortableBuild/1.0"})
    with urllib.request.urlopen(request, timeout=40) as response:
        notice = response.read(128 * 1024 + 1)
    if marker not in notice or len(notice) > 128 * 1024:
        raise ValueError(f"Unexpected license response: {url}")
    destination.write_bytes(notice)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def copy_licenses(app: Path, ffmpeg: Path) -> None:
    notices = app / "licenses"
    notices.mkdir()
    shutil.copy2(ffmpeg / "LICENSE", notices / "FFmpeg-LICENSE.txt")
    shutil.copy2(ffmpeg / "README.txt", notices / "FFmpeg-build-and-source.txt")
    shutil.copy2(Path(sys.base_prefix) / "LICENSE.txt", notices / "Python-LICENSE.txt")
    installer = metadata.distribution("PyInstaller")
    copying = next(p for p in installer.files or () if p.name == "COPYING.txt" and "dist-info" in str(p))
    shutil.copy2(installer.locate_file(copying), notices / "PyInstaller-COPYING.txt")
    fetch_notice(f"https://raw.githubusercontent.com/beilunyang/openhongguo/{OHG_VERSION}/LICENSE",
                 b"Apache License", notices / "openhongguo-LICENSE.txt")
    fetch_notice("https://raw.githubusercontent.com/qt/qtbase/dev/LICENSES/LGPL-3.0-only.txt",
                 b"GNU LESSER GENERAL PUBLIC LICENSE", notices / "Qt-LGPL-3.0.txt")
    qt_version = metadata.version("PySide6-Essentials")
    (notices / "组件和源代码.txt").write_text(
        f"openhongguo {OHG_VERSION} — Apache-2.0\n"
        f"https://github.com/beilunyang/openhongguo/tree/{OHG_VERSION}\n\n"
        "FFmpeg/FFprobe — Gyan Essentials 静态构建，GPLv3\n"
        "请查看 FFmpeg-build-and-source.txt 中的精确源代码链接和构建配置。\n"
        "构建发布页：https://www.gyan.dev/ffmpeg/builds/\n\n"
        f"PySide6、Shiboken6 和 Qt {qt_version} — 使用其开放源代码许可（LGPLv3/GPLv3）。\n"
        "本包保留 Qt DLL 和插件文件，可替换为兼容的自建版本；没有限制调试或替换。\n"
        f"PySide 源代码：https://code.qt.io/cgit/pyside/pyside-setup.git/tag/?h=v{qt_version}\n"
        f"Qt 源代码：https://code.qt.io/cgit/qt/qtbase.git/tag/?h=v{qt_version}\n"
        "Qt 许可：https://www.qt.io/licensing/open-source-lgpl-obligations\n\n"
        f"CPython {platform.python_version()} — Python Software Foundation License\n"
        f"https://www.python.org/downloads/release/python-{platform.python_version().replace('.', '')}/\n\n"
        f"PyInstaller {installer.version} — GPL with bootloader exception\n"
        f"https://github.com/pyinstaller/pyinstaller/tree/v{installer.version}\n",
        encoding="utf-8-sig")


def freeze(work: Path, entry: str, name: str, mode: str) -> Path:
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", mode,
                    "--name", name, "--icon", str(ROOT / "assets" / "app-icon.ico"),
                    "--distpath", str(work / "dist"), "--workpath", str(work / "build"),
                    "--specpath", str(work), str(ROOT / "scripts" / entry)],
                   cwd=ROOT, check=True)
    return work / "dist" / name


def archive(ffmpeg: Path, output: Path) -> None:
    if sys.platform != "win32" or struct.calcsize("P") != 8 or platform.machine().lower() not in {"amd64", "x86_64"}:
        raise ValueError("Build the x64 ZIP with x64 Python on Windows.")
    ffmpeg = ffmpeg.resolve(strict=True)
    tools = [ffmpeg / "bin" / file for file in ("ffmpeg.exe", "ffprobe.exe")]
    for required in [*tools, ffmpeg / "LICENSE", ffmpeg / "README.txt"]:
        if not required.is_file():
            raise FileNotFoundError(required)
    ohg = ROOT / "bin" / DOWNLOADER_NAME
    published = (ROOT / "bin" / "SHA256SUMS").read_text(encoding="ascii").splitlines()
    if [digest(ohg), DOWNLOADER_NAME] not in [line.split() for line in published]:
        raise ValueError(f"Bundled downloader hash mismatch: {ohg}")
    output = output.resolve()
    if os.path.lexists(output):
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".build-portable-", dir=output.parent) as directory:
        work = Path(directory)
        print("Building Windows application and console worker…", flush=True)
        app = freeze(work, "hg_gui.py", NAME, "--windowed")
        worker = freeze(work, "hg_download.py", "HongguoWorker", "--console")
        worker.rename(app / "worker")
        (app / "bin").mkdir()
        for tool in (ohg, *tools):
            shutil.copy2(tool, app / "bin" / tool.name)
        (app / "assets").mkdir()
        shutil.copy2(ROOT / "assets" / "app-icon.ico", app / "assets" / "app-icon.ico")
        shutil.copy2(ROOT / "PORTABLE-README.txt", app / "使用说明.txt")
        shutil.copy2(ROOT / "VERSION.txt", app / "VERSION.txt")
        copy_licenses(app, ffmpeg)
        print("Creating and checking ZIP…", flush=True)
        staged_zip = work / output.name
        with ZipFile(staged_zip, "x", compression=ZIP_DEFLATED, compresslevel=6) as z:
            for member in sorted(app.rglob("*")):
                if member.is_file():
                    z.write(member, arcname=f"{NAME}/{member.relative_to(app).as_posix()}")
        with ZipFile(staged_zip) as z:
            bad = z.testzip()
            if bad:
                raise RuntimeError(f"Invalid ZIP entry: {bad}")
        staged_zip.rename(output)
    print(f"ZIP: {output}\nBytes: {output.stat().st_size}\nSHA256: {digest(output)}", flush=True)


def main() -> int:
    version = (ROOT / "VERSION.txt").read_text(encoding="utf-8").split()[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", type=Path, required=True, help="Gyan FFmpeg build root (contains bin/, LICENSE, README.txt)")
    parser.add_argument("--output", type=Path, default=ROOT / "release" / f"hongguo-export-{version}-windows-x64-portable.zip")
    args = parser.parse_args()
    try:
        if not re.fullmatch(r"\d+\.\d+\.\d+", version) or args.output.suffix.lower() != ".zip":
            raise ValueError("Invalid version or output extension")
        archive(args.ffmpeg, args.output)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, urllib.error.URLError) as exc:
        print(f"Build failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
