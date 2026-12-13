"""Threads vs processes vs sequential benchmark for the invoice parser.

Measures wall-clock time for the same CPU-bound parse-and-aggregate work
across sequential, ThreadPoolExecutor and ProcessPoolExecutor, varying the
pool size. Results are printed as a Markdown table and written to
``benchmarks/out/``.

Run:
    python benchmarks/benchmark_parse.py --sizes 10,50 --tasks 4 --repeat 3
"""

import argparse
import json
import os
import random
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from worker.processing import parse_invoice_csv  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent / "out"


def generate_blob(target_bytes, seed=0):
    """Build one valid CSV blob of roughly target_bytes."""
    rnd = random.Random(seed)
    vendors = [f"Vendor-{i:03d}" for i in range(500)]
    lines = ["vendor,amount,currency\n"]
    size = len(lines[0])
    while size < target_bytes:
        line = f"{rnd.choice(vendors)},{rnd.randrange(1, 100000) / 100:.2f},USD\n"
        lines.append(line)
        size += len(line)
    return "".join(lines).encode()


def make_workload(total_mb, tasks, seed=0):
    """Return `tasks` CSV blobs whose sizes sum to about total_mb."""
    per_task = max(1, (total_mb * 1024 * 1024) // tasks)
    return [generate_blob(per_task, seed=seed + i) for i in range(tasks)]


def time_call(fn, *args):
    start = time.perf_counter()
    fn(*args)
    return time.perf_counter() - start


def run_sequential(blobs):
    total = 0.0
    for blob in blobs:
        total += time_call(parse_invoice_csv, blob)
    return total


def run_threads(blobs, workers):
    with ThreadPoolExecutor(max_workers=workers) as pool:
        start = time.perf_counter()
        list(pool.map(parse_invoice_csv, blobs))
        return time.perf_counter() - start


def run_processes(blobs, workers):
    with ProcessPoolExecutor(max_workers=workers) as pool:
        start = time.perf_counter()
        list(pool.map(parse_invoice_csv, blobs))
        return time.perf_counter() - start


def best_of(repeat, fn, *args):
    return min(fn(*args) for _ in range(repeat))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", default="10,50", help="Comma-separated sizes in MB.")
    parser.add_argument("--tasks", type=int, default=4, help="Number of chunks (fixed work).")
    parser.add_argument(
        "--repeat", type=int, default=3, help="Runs per configuration (min is kept)."
    )
    parser.add_argument("--keep-csv", action="store_true", help="Write generated CSVs to out/.")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cpu = os.cpu_count() or 1
    worker_counts = sorted({1, 2, 4, cpu})
    sizes = [int(s) for s in args.sizes.split(",") if s.strip()]
    all_results = []

    print(f"CPU cores: {cpu} | tasks per run: {args.tasks} | repeat: {args.repeat}")
    for size in sizes:
        blobs = make_workload(size, args.tasks)
        total_bytes = sum(len(b) for b in blobs)
        if args.keep_csv:
            for i, blob in enumerate(blobs):
                (OUT_DIR / f"invoices-{size}mb-{i}.csv").write_bytes(blob)
        print(f"\n### {size} MB ({total_bytes / 1024 / 1024:.1f} MB, {args.tasks} chunks)")

        seq = best_of(args.repeat, run_sequential, blobs)
        all_results.append({"size_mb": size, "mode": "sequential", "workers": 1, "seconds": seq})
        print(f"  {'sequential':<12} workers=1   {seq:6.2f}s")

        for mode, fn in (("threads", run_threads), ("processes", run_processes)):
            # Warm start so the process pool import cost is not the headline.
            fn(blobs, 1)
            for workers in worker_counts:
                if workers > args.tasks:
                    continue
                seconds = best_of(args.repeat, fn, blobs, workers)
                all_results.append(
                    {"size_mb": size, "mode": mode, "workers": workers, "seconds": seconds}
                )
                print(f"  {mode:<12} workers={workers:<3} {seconds:6.2f}s")

    write_outputs(all_results, cpu, args.tasks)


def write_outputs(results, cpu, tasks):
    (OUT_DIR / "benchmark_results.json").write_text(
        json.dumps({"cpu_cores": cpu, "tasks": tasks, "results": results}, indent=2)
    )

    lines = [
        "# Multi-processing benchmark results",
        "",
        f"CPU cores: {cpu} · chunks per run: {tasks}",
        "",
        "| Size (MB) | Mode | Workers | Wall time (s) |",
        "| --- | --- | --- | --- |",
    ]
    for row in results:
        lines.append(
            f"| {row['size_mb']} | {row['mode']} | {row['workers']} | {row['seconds']:.2f} |"
        )
    lines.append("")
    (OUT_DIR / "benchmark_results.md").write_text("\n".join(lines))
    print(f"\nWrote {OUT_DIR / 'benchmark_results.md'} and .json")

    for size in sorted({r["size_mb"] for r in results}):
        seq = next(
            r["seconds"] for r in results if r["size_mb"] == size and r["mode"] == "sequential"
        )
        best_thread = min(
            r["seconds"] for r in results if r["size_mb"] == size and r["mode"] == "threads"
        )
        best_proc = min(
            r["seconds"] for r in results if r["size_mb"] == size and r["mode"] == "processes"
        )
        print(
            f"[{size} MB] sequential {seq:.2f}s | best threads {best_thread:.2f}s | "
            f"best processes {best_proc:.2f}s | median helper "
            f"{statistics.median([seq, best_thread, best_proc]):.2f}s"
        )


if __name__ == "__main__":
    main()
