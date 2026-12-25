"""Offline Windows smoke test: python tests/check_portable.py <portable.zip>."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile


# The frozen worker launches its transport as a sibling EXE. In a private
# test directory, supply local samples instead of extracting the real one.
TRANSPORT = r"""
using System;
using System.IO;
using System.Text;
class Sample {
    public static int Main(string[] args) {
        Console.OutputEncoding = new UTF8Encoding(false);
        string root = AppDomain.CurrentDomain.BaseDirectory;
        if (args[0] == "episodes") {
            Console.Write(File.ReadAllText(Path.Combine(root, "samples.json")));
            return 0;
        }
        if (args[0] != "download") return 2;
        string folder = args[Array.IndexOf(args, "--dir") + 1];
        foreach (string n in args[Array.IndexOf(args, "--episodes") + 1].Split(',')) {
            string path = Path.Combine(folder, "\u7b2c" + n.PadLeft(3,'0') + "\u96c6.mp4");
            File.Copy(Path.Combine(root, n + ".mp4"), path);
            Console.WriteLine(n + "\t" + path + "\t" + new FileInfo(path).Length);
        }
        return 0;
    }
}
"""


def check(app: Path, count: int = 13):
    tools = app / "bin"
    worker = app / "worker" / "HongguoWorker.exe"
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    source = app / "sample.cs"
    source.write_text(TRANSPORT, encoding="ascii")
    transport = tools / "ohg-windows-amd64.exe"
    if transport.exists():
        raise FileExistsError(transport)
    subprocess.run([compiler, "/nologo", f"/out:{transport}", source], check=True)
    sid = "770000000000001"
    series = {"id": sid, "title": "样本", "count": count}
    numbers = list(range(1, count + 1))
    rows = [{"number": n, "id": f"sample{n}", "series_id": sid, "duration_seconds": 1} for n in numbers]
    (tools / "samples.json").write_text(json.dumps({"items": rows}), encoding="ascii")
    for n in numbers:
        rate = 44100 if n % 2 else 48000
        subprocess.run([tools / "ffmpeg.exe", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        f"color=c=0x{n * 81001:06x}:s=128x72:r=25:d=1", "-f", "lavfi", "-i",
                        f"anullsrc=r={rate}:cl=stereo:d=1", "-c:v", "libx264", "-threads", "1",
                        "-c:a", "aac", tools / f"{n}.mp4"], check=True)
    dst = app / "output"
    dst.mkdir()
    request = dict(operation="download", directory=str(dst), series=series, episodes=numbers, quality="best")
    for expected in ([*range(0, count, 6), count], [count]):
        result = subprocess.run([worker, "--worker"], cwd=app, input=json.dumps(request) + "\n",
                                capture_output=True, encoding="utf-8", timeout=480)
        events = [json.loads(line) for line in result.stdout.splitlines()]
        done = [e["done"] for e in events if e["type"] == "progress"]
        if result.returncode or not events or events[-1]["type"] != "publish" or done != expected:
            raise RuntimeError((events, result.stderr))
        info = json.loads(subprocess.check_output([
            tools / "ffprobe.exe", "-v", "error", "-show_chapters", "-select_streams", "a:0",
            "-show_entries", "stream=sample_rate,channels", "-of", "json", events[-1]["staged"]]))
        if [c["tags"]["title"] for c in info["chapters"]] != [f"第{n:03d}集" for n in numbers]:
            raise RuntimeError("Unexpected chapter order")
        audio, = info["streams"]
        if (audio["sample_rate"], audio["channels"]) != ("48000", 2):
            raise RuntimeError(audio)
        print(f"Verified progress {done}, stereo AAC and {count} chapters")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work, ZipFile(sys.argv[1]) as archive:
        root = "HongguoDownloader/"
        for required in ("HongguoDownloader.exe", "bin/ohg-windows-amd64.exe", "使用说明.txt", "VERSION.txt"):
            archive.getinfo(root + required)
        for member in archive.namelist():
            if member.startswith(root + "worker/") or member in (root + "bin/ffmpeg.exe", root + "bin/ffprobe.exe"):
                archive.extract(member, work)
        check(Path(work) / root)
