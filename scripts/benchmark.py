"""Measure engine and end-to-end API performance on this machine.

Run: python scripts/benchmark.py            (temporary SQLite database)
     python scripts/benchmark.py --database-url postgresql+psycopg://...   (empty database)
Writes docs/benchmarks.md (or --output). Repeated runs on one PostgreSQL database accumulate rows.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voiceguard.detection import ml  # noqa: E402
from voiceguard.engine import evaluate  # noqa: E402
from voiceguard.models import Transcript  # noqa: E402


def conversations(count: int) -> list[dict]:
    """Unique 10-turn conversations built from the sample dialogues."""
    rng = random.Random(7)
    pool = [t for line in (ROOT / "sample_data" / "conversations.jsonl").read_text().splitlines()
            for t in json.loads(line)["turns"]]
    run = uuid.uuid4().hex[:8]
    out = []
    for i in range(count):
        turns = [dict(rng.choice(pool)) for _ in range(9)]
        turns.append({"role": "user", "text": f"Reference {run} item {i}."})
        out.append({"conversation_id": f"bench-{run}-{i}", "turns": turns})
    return out


WARMUP = 100


def percentiles(samples_ms: list[float]) -> tuple[float, float, float]:
    cuts = statistics.quantiles(samples_ms, n=100)
    return cuts[49], cuts[94], cuts[98]


def bench_engine(count: int):
    items = [Transcript.model_validate(c) for c in conversations(count)]
    ml.warm_up()
    latencies, started = [], time.perf_counter()
    for item in items:
        t0 = time.perf_counter()
        evaluate(item)
        latencies.append((time.perf_counter() - t0) * 1000)
    return count / (time.perf_counter() - started), percentiles(latencies)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def bench_api(database_url: str, count: int, concurrency: int):
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "VOICEGUARD_DATABASE_URL": database_url,
           "VOICEGUARD_LOG_LEVEL": "WARNING", "VOICEGUARD_API_KEY": ""}
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "voiceguard.api.app:create_app", "--factory",
                               "--port", str(port), "--log-level", "warning", "--no-access-log"], env=env)
    try:
        for _ in range(200):
            try:
                requests.get(base + "/health", timeout=1).raise_for_status()
                break
            except requests.RequestException:
                time.sleep(0.1)
        else:
            raise RuntimeError("server did not start")

        def send(item):
            t0 = time.perf_counter()
            status = requests.post(base + "/api/v1/evaluations", json=item, timeout=60).status_code
            return status, (time.perf_counter() - t0) * 1000

        for item in conversations(WARMUP):  # warm connections and caches; not measured
            send(item)
        items = conversations(count)
        turn_count = statistics.mean(len(i["turns"]) for i in items)
        size = statistics.mean(len(json.dumps(i)) for i in items)
        started = time.perf_counter()
        with ThreadPoolExecutor(concurrency) as pool:
            results = list(pool.map(send, items))
        elapsed = time.perf_counter() - started
        errors = sum(status != 201 for status, _ in results)
        t0 = time.perf_counter()
        stats = requests.get(base + "/api/v1/stats", timeout=600)
        stats.raise_for_status()
        stats_ms = (time.perf_counter() - t0) * 1000
        return {"rate": count / elapsed, "p": percentiles([ms for _, ms in results]), "errors": errors,
                "stats_ms": stats_ms, "elapsed": elapsed, "stored": stats.json()["total_conversations"],
                "turns": turn_count, "bytes": size}
    finally:
        server.terminate()
        server.wait(timeout=20)


def hardware() -> str:
    try:
        chip = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
        memory = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True)) // 2**30
        return f"{chip}, {memory} GB RAM, {os.cpu_count()} cores"
    except (OSError, subprocess.CalledProcessError, ValueError):
        return f"{platform.machine()}, {os.cpu_count()} cores"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database-url", help="empty PostgreSQL database; default is a temporary SQLite file")
    parser.add_argument("--count", type=int, default=3000)
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--output", default=str(ROOT / "docs" / "benchmarks.md"))
    args = parser.parse_args()

    engine_rate, engine_p = bench_engine(min(args.count, 10_000))
    runs = []
    for _ in range(args.repeat):
        with tempfile.TemporaryDirectory() as tmp:
            url = args.database_url or f"sqlite:///{tmp}/bench.db"
            runs.append(bench_api(url, args.count, args.concurrency))

    backend = url.split(":")[0].split("+")[0]
    rows = "\n".join(
        f"| {n} | {r['rate']:.0f} | {r['p'][0]:.1f} | {r['p'][1]:.1f} | {r['p'][2]:.1f} | {r['elapsed']:.1f} | "
        f"{r['errors']} | {r['stored']} | {r['stats_ms']:.0f} |" for n, r in enumerate(runs, 1))
    report = f"""## {backend}: {args.count} conversations per run

- Date: {date.today().isoformat()}
- Hardware: {hardware()}; {platform.system()} {platform.release()}; Python {platform.python_version()}
- Dataset: unique synthetic conversations, {runs[0]['turns']:.0f} turns and about {runs[0]['bytes']:.0f} bytes each,
  turns sampled with a fixed seed from `sample_data/conversations.jsonl`
- Load: {args.concurrency} concurrent clients (closed loop), one uvicorn process, client, server and
  database on the same machine; {WARMUP} unmeasured warm-up requests
- Timing: client-side wall clock per `POST /api/v1/evaluations`; throughput = requests / total elapsed
- Engine only (no HTTP or database, one thread): {engine_rate:.0f} conv/s, p50 {engine_p[0]:.2f} ms,
  p95 {engine_p[1]:.2f} ms, p99 {engine_p[2]:.2f} ms

| Run | conv/s | p50 ms | p95 ms | p99 ms | seconds | failed | rows stored after | stats query ms |
|---|---|---|---|---|---|---|---|---|
{rows}
"""
    Path(args.output).write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
