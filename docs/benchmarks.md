# Benchmarks

**These results are from the previous build** (engine 1.1.0). The current build, 1.2.0, changed
secret masking, which adds work to every conversation, and has not been load tested.

Measured on 2026-12-04 with `python scripts/benchmark.py`.

## Headline: 100,000 conversations, PostgreSQL

| Metric | Value |
|---|---|
| Conversations | 100,000 (plus 100 warm-up) |
| Total time | 843 s (14.1 min) |
| Average throughput | 119 conversations/s |
| p50 / p95 / p99 latency | 94.5 / 353.2 / 589.8 ms |
| Failed requests | 0 |
| Database errors in server log | 0 (0 deadlocks, 3 rolled-back transactions) |
| Rows afterwards | 100,100 conversations and evaluations, 311,430 findings, 100,100 log rows |
| Database size | 359 MB (about 3.7 KB per conversation) |
| Peak API memory (RSS) | 231 MB |
| Peak load generator memory | 55 MB |
| Peak summed PostgreSQL RSS | 253 MB (counts shared memory more than once) |
| Dashboard statistics request at 100,100 rows | **2.5 s** |

PostgreSQL 16.2, default settings: shared_buffers 128MB, work_mem 4MB, max_connections 100,
fsync on, synchronous_commit on.

### Read these figures with care

- **Not a clean room.** On the same 8 GB laptop, parts of the run overlapped with a second copy of
  the app, a browser and several short test runs. This probably lowered throughput and raised tail
  latency; how much was not measured.
- Throughput was far below the 3,000-conversation runs. Database growth and the interference above
  are both possible causes and were not separated.
- Memory was sampled every 5 s and **the first 2 to 3 minutes of the API run were missed**.
- 14 minutes of closed-loop load is not a day of production traffic: no long calls, no network
  between services, no concurrent dashboard users.
- The statistics request is the clearest bottleneck. Single aggregate queries took about 0.3 s each,
  so counts should be pre-aggregated before this scale is routine.

100,000 per day averages 1.16 per second. This run shows this machine accepted that many records
without request failures. It does **not** by itself establish production scalability.

## Detailed runs

## postgresql: 100000 conversations per run

- Date: 2026-12-04
- Hardware: Apple M1, 8 GB RAM, 8 cores; Darwin 27.2.0; Python 3.12.0
- Dataset: unique synthetic conversations, 10 turns and about 738 bytes each,
  turns sampled with a fixed seed from `sample_data/conversations.jsonl`
- Load: 16 concurrent clients (closed loop), one uvicorn process, client, server and
  database on the same machine; 100 unmeasured warm-up requests
- Timing: client-side wall clock per `POST /api/v1/evaluations`; throughput = requests / total elapsed
- Engine only (no HTTP or database, one thread): 861 conv/s, p50 1.14 ms,
  p95 1.39 ms, p99 1.64 ms

| Run | conv/s | p50 ms | p95 ms | p99 ms | seconds | failed | rows stored after | stats query ms |
|---|---|---|---|---|---|---|---|---|
| 1 | 119 | 94.5 | 353.2 | 589.8 | 843.0 | 0 | 100100 | 2473 |

## sqlite: 3000 conversations per run

- Date: 2026-12-04
- Hardware: Apple M1, 8 GB RAM, 8 cores; Darwin 27.2.0; Python 3.12.0
- Dataset: unique synthetic conversations, 10 turns and about 735 bytes each,
  turns sampled with a fixed seed from `sample_data/conversations.jsonl`
- Load: 16 concurrent clients (closed loop), one uvicorn process, client, server and
  database on the same machine; 100 unmeasured warm-up requests
- Timing: client-side wall clock per `POST /api/v1/evaluations`; throughput = requests / total elapsed
- Engine only (no HTTP or database, one thread): 920 conv/s, p50 1.05 ms,
  p95 1.34 ms, p99 1.62 ms

| Run | conv/s | p50 ms | p95 ms | p99 ms | seconds | failed | rows stored after | stats query ms |
|---|---|---|---|---|---|---|---|---|
| 1 | 234 | 23.2 | 261.4 | 987.3 | 12.8 | 0 | 3100 | 24 |
| 2 | 208 | 25.5 | 279.5 | 992.5 | 14.4 | 0 | 3100 | 37 |
| 3 | 228 | 22.9 | 260.9 | 1064.2 | 13.2 | 0 | 3100 | 43 |

## postgresql: 3000 conversations per run

- Date: 2026-12-04
- Hardware: Apple M1, 8 GB RAM, 8 cores; Darwin 27.2.0; Python 3.12.0
- Dataset: unique synthetic conversations, 10 turns and about 735 bytes each,
  turns sampled with a fixed seed from `sample_data/conversations.jsonl`
- Load: 16 concurrent clients (closed loop), one uvicorn process, client, server and
  database on the same machine; 100 unmeasured warm-up requests
- Timing: client-side wall clock per `POST /api/v1/evaluations`; throughput = requests / total elapsed
- Engine only (no HTTP or database, one thread): 907 conv/s, p50 1.06 ms,
  p95 1.37 ms, p99 1.80 ms

| Run | conv/s | p50 ms | p95 ms | p99 ms | seconds | failed | rows stored after | stats query ms |
|---|---|---|---|---|---|---|---|---|
| 1 | 204 | 78.9 | 113.3 | 133.8 | 14.7 | 0 | 3100 | 19 |
| 2 | 188 | 78.7 | 141.5 | 204.1 | 16.0 | 0 | 6200 | 36 |
| 3 | 209 | 76.1 | 111.9 | 125.6 | 14.4 | 0 | 9300 | 37 |

SQLite allows one writer at a time, which explains its long tail latency under 16 clients.
