"""Compare verified episode throughput on fresh directories, excluding merge and playback checks."""
from __future__ import annotations

import argparse
from pathlib import Path
from statistics import median
import tempfile
import time

import hg_download as hg


def baseline(numbers, manifest, ohg, probe, series_id, quality):
    # Original desktop path: three at a time, serial probing and one fsync per episode.
    for i in range(0, len(numbers), 3):
        batch = numbers[i:i + 3]
        with tempfile.TemporaryDirectory(dir=manifest.directory) as tmp:
            stage = Path(tmp)
            result, sizes = hg._fetch_batch(ohg, series_id, quality, stage, batch)
            if result.returncode or len(sizes) != len(batch):
                raise hg._batch_error(result.stderr, result.returncode, batch)
            for n in batch:
                clip = stage / hg._filename(n)
                manifest.commit_batch({n: hg._check_clip(manifest, n, clip, sizes[n])})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("series_id")
    parser.add_argument("--episodes", default="1-18")
    parser.add_argument("--quality", choices=hg.QUALITIES, default="best")
    parser.add_argument("--rounds", type=int, default=2)
    args = parser.parse_args()
    if not hg.DIGITS.fullmatch(args.series_id) or args.rounds < 1 or not args.episodes.strip():
        parser.error("请指定数字剧集 ID、集数和正数轮次")
    numbers = hg.episode_numbers(args.episodes, 10_000)
    tools = (*hg._tools(), args.series_id, args.quality)
    import json
    info = json.loads(hg._run([tools[0], "info", args.series_id, "--json"], timeout=45).stdout)
    catalog = hg._catalog(tools[0], {"id": args.series_id, "count": int(info["episode_count"])}, args.quality)
    samples = {"baseline": [], "parallel": []}
    reference = None
    for i in range(args.rounds):
        for name in (list(samples) if i % 2 == 0 else list(reversed(samples))):
            with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
                manifest = hg._Manifest(Path(tmp), catalog, tools[1], hg.ffmpeg())
                start = time.perf_counter()
                if name == "baseline":
                    baseline(numbers, manifest, *tools)
                else:
                    hg._download_missing(numbers, manifest, hg._Progress(numbers, {}), hg._Control([]),
                                         lambda event: None, *tools)
                seconds = time.perf_counter() - start
                records = manifest.records
                if len(records) != len(numbers) or (reference is not None and records != reference):
                    raise hg.SkillError("不同轮次的分集数量或 SHA-256 不一致，无法比较")
                reference = records
                size = sum(r["size"] for r in records.values())
                rate = size / seconds / 1e6
                samples[name].append(rate)
                print(f"{name}: {len(numbers)} episodes, {size} bytes, {seconds:.3f} s, {rate:.3f} MB/s", flush=True)
    old, new = map(median, samples.values())
    print(f"Median: {old:.3f} -> {new:.3f} MB/s ({new / old:.2f}x)")


if __name__ == "__main__":
    main()
