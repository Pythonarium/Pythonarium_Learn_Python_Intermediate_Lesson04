"""
Pythonarium — Intermediate Python (Lesson 4)
Generators & itertools Deep Dive: Real Big-File Log Analyzer Lab

Run this script in the same folder as server_logs_sample.txt:
    python3 log_analyzer_generators.py

Requires Python 3.10+ (tested on Python 3.11.2). Zero external dependencies!
"""

from pathlib import Path
import itertools
import time
import tracemalloc

LOG_FILE = Path(__file__).parent / "server_logs_sample.txt"


# ─────────────────────────────────────────────────────────────
# STAGE 1: Lazy file reader (yields ONE line at a time)
# ─────────────────────────────────────────────────────────────
def read_lines(path: Path):
    """Yield stripped lines lazily so the entire file is never loaded into RAM."""
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            yield line.strip()


# ─────────────────────────────────────────────────────────────
# STAGE 2: Lazy parser (converts one raw string => one dict)
# ─────────────────────────────────────────────────────────────
def parse_log(lines):
    """Turn each pipe-separated log line into a structured dictionary on demand."""
    for line in lines:
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 7:
            continue
        ts, level, user_id, endpoint, status_raw, ms_raw, message = parts
        yield {
            "timestamp": ts,
            "level": level,
            "user_id": user_id,
            "endpoint": endpoint,
            "status": int(status_raw.replace("status=", "")),
            "ms": int(ms_raw.replace("ms", "")),
            "message": message,
        }


# ─────────────────────────────────────────────────────────────
# STAGE 3: Lazy filter (keeps only matching severity level)
# ─────────────────────────────────────────────────────────────
def filter_level(records, target_level: str):
    """Yield only records whose severity matches target_level (e.g. 'ERROR')."""
    for rec in records:
        if rec["level"] == target_level:
            yield rec


def measure_eager_vs_lazy(path: Path):
    """Compare real peak RAM (tracemalloc) for eager readlines() vs lazy streaming."""
    # Eager: loads EVERY line into a giant Python list in RAM
    tracemalloc.start()
    t0 = time.perf_counter()
    with path.open("r", encoding="utf-8") as f:
        all_lines = f.readlines()
    eager_errors = sum(1 for line in all_lines if "| ERROR" in line)
    eager_time = time.perf_counter() - t0
    _, eager_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    del all_lines  # release memory before running lazy benchmark

    # Lazy: keeps only ONE line in memory at a time!
    tracemalloc.start()
    t0 = time.perf_counter()
    stream = filter_level(parse_log(read_lines(path)), "ERROR")
    lazy_errors = sum(1 for _ in stream)
    lazy_time = time.perf_counter() - t0
    _, lazy_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    return {
        "eager_errors": eager_errors,
        "eager_peak_mb": eager_peak / (1024 * 1024),
        "eager_time_s": eager_time,
        "lazy_errors": lazy_errors,
        "lazy_peak_kb": lazy_peak / 1024,
        "lazy_time_s": lazy_time,
    }


def main():
    if not LOG_FILE.exists():
        print(f"Missing {LOG_FILE.name}! Place it next to this script and re-run.")
        return

    file_mb = LOG_FILE.stat().st_size / (1024 * 1024)
    total_lines = sum(1 for _ in read_lines(LOG_FILE))
    print("=" * 64)
    print("PYTHONARIUM LESSON 4 — GENERATORS & ITERTOOLS BIG-FILE LAB")
    print("=" * 64)
    print(f"File: {LOG_FILE.name}  ({file_mb:.2f} MB  |  {total_lines:,} lines)")

    # 1) Eager vs Lazy memory benchmark with tracemalloc
    stats = measure_eager_vs_lazy(LOG_FILE)
    print("\n[1] EAGER LIST vs LAZY GENERATOR (tracemalloc peak RAM)")
    print(f"  Eager f.readlines(): {stats['eager_errors']:,} ERRORs | "
          f"Peak RAM: {stats['eager_peak_mb']:.2f} MB | {stats['eager_time_s']:.3f}s")
    print(f"  Lazy generator:      {stats['lazy_errors']:,} ERRORs | "
          f"Peak RAM: {stats['lazy_peak_kb']:.2f} KB | {stats['lazy_time_s']:.3f}s")

    # 2) itertools.islice() + itertools.count() — grab first 5 ERRORs immediately!
    print("\n[2] FIRST 5 ERRORs (itertools.islice + itertools.count)")
    errors_stream = filter_level(parse_log(read_lines(LOG_FILE)), "ERROR")
    for num, rec in zip(itertools.count(1), itertools.islice(errors_stream, 5)):
        print(f"  #{num} {rec['timestamp']} | {rec['endpoint']} | {rec['ms']}ms | {rec['message']}")

    # 3) itertools.chain() — stitch two separate lazy streams without copying!
    print("\n[3] COMBINED ALERT STREAM (itertools.chain: first 2 ERROR + first 2 CRITICAL)")
    first_2_err = itertools.islice(filter_level(parse_log(read_lines(LOG_FILE)), "ERROR"), 2)
    first_2_crit = itertools.islice(filter_level(parse_log(read_lines(LOG_FILE)), "CRITICAL"), 2)
    for rec in itertools.chain(first_2_err, first_2_crit):
        print(f"  [{rec['level']:<8}] {rec['timestamp']} | {rec['endpoint']} | {rec['ms']}ms")

    # 4) itertools.dropwhile() & itertools.takewhile()
    print("\n[4] dropwhile / takewhile (first 3 consecutive INFO rows after skipping first non-INFO)")
    sample_levels = [r["level"] for r in itertools.islice(parse_log(read_lines(LOG_FILE)), 30)]
    after_first_info = itertools.dropwhile(lambda lvl: lvl == "INFO", sample_levels)
    next_non_info = list(itertools.takewhile(lambda lvl: lvl != "INFO", after_first_info))
    print(f"  First non-INFO burst in opening 30 lines: {next_non_info}")

    # 5) itertools.groupby() — MUST sort by key first!
    print("\n[5] GROUPED COUNTS BY LEVEL (sorted + itertools.groupby on first 20,000 lines)")
    subset = (r["level"] for r in itertools.islice(parse_log(read_lines(LOG_FILE)), 20_000))
    for level, group in itertools.groupby(sorted(subset)):
        print(f"  {level:<8}: {sum(1 for _ in group):,} entries")

    # 6) itertools.zip_longest() — contrast to zip(..., strict=True)
    print("\n[6] BONUS: itertools.zip_longest(..., fillvalue='N/A')")
    endpoints = ["/users", "/orders", "/checkout"]
    owners = ["Team Core", "Team Billing"]
    print(f"  {list(itertools.zip_longest(endpoints, owners, fillvalue='N/A'))}")

    # 7) Mini Challenge Preview: requests slower than 500ms
    print("\n[7] MINI CHALLENGE HINT: slow requests (ms > 500)")
    slow_stream = (r for r in parse_log(read_lines(LOG_FILE)) if r["ms"] > 500)
    first_3_slow = list(itertools.islice(slow_stream, 3))
    for rec in first_3_slow:
        print(f"  {rec['timestamp']} | {rec['level']:<8} | {rec['endpoint']} | {rec['ms']}ms")


if __name__ == "__main__":
    main()