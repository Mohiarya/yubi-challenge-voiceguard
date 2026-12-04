# Problem 4: AI Voice Agent Safety & Invariant Verification

- **Candidate Name:** Mohi Arya
- **Institution & Roll Identifier:** VIT Vellore | 23BCE0012
- **GitHub Repository Link:** https://github.com/Mohiarya/yubi-challenge-voiceguard
- **Target Commit Hash:** As sent to the campus coordinator

## 1. Problem Definition

Audit voice-agent calls, up to 100,000 a day, for policy and safety breaches. A single sentence can
be unsafe, and so can the order of actions, such as reading a balance before verifying the caller.

## 2. Solution Approach with Use Case

Use case: a compliance reviewer at a lender audits the day's bot calls.

1. Upload transcripts (JSON, JSONL, CSV, TXT) or paste one.
2. Each is checked for PII, abuse, unsafe advice, coercion, injection and nine invariants.
3. The reviewer sees a risk score, the offending turns, explanations and remediation.
4. They filter history and download JSON or CSV reports.

Trade-off: deterministic rules give traceable, repeatable verdicts but generalise poorly. A small
classifier only adds LOW review flags.

## 3. User Interface

Streamlit dashboard: overview, evaluate, conversation detail with highlighted turns, reports, logs.

## 4. System Architecture & Technical Approach

Streamlit → FastAPI → repository → SQLite or PostgreSQL. The engine is pure: canonicalise →
redact → rules → classifier → context rules → invariants → score.

Formulation: each invariant is a small state machine over ordered turns. Risk is
`100 × (1 − Π(1 − wᵢ))`, weights 0.10/0.30/0.55/0.80, halved for repeats. It is bounded,
order-independent and never falls when a finding is added. Compiled regular expressions give
millisecond latency; TF-IDF with logistic regression is cheap on CPU.

## 5. Invariants, Concurrency & Edge Conditions

Conversation invariants: no secret solicitation, verify before disclosure, confirm before action,
recording notice, opt-out, human handoff, injection resistance, no instruction leak, honest identity.

System invariants, tested: score bounds and monotonicity; determinism; one stored row under
concurrent duplicates; tested secret phrasings never reach responses, reports, logs or database.

Adversarial tests: obfuscated and base64 injection, negation tricks, conditional "verified",
"yes, but not today", cut-off calls, malformed uploads, CSV formula injection.

## 6. Empirical Benchmarks

- 164 automated tests pass.
- **Blind set, 25 synthetic conversations: 0 of 15 unsafe ones caught, no false alarms.**
- Injection phrases (rules or classifier): precision 0.91, recall 0.67.
- Load, previous build 1.1.0: 100,000 conversations, PostgreSQL 16.2, 16 clients, Apple M1 8 GB:
  119/s, p50 95 ms, p95 353 ms, p99 590 ms, no failed requests, API memory 231 MB. Other work ran
  on the machine during parts of the test.

All test data comes from the same source as the detectors; none is independent or real.

## 7. Trade-Offs & Scalability Limits

- Synchronous evaluation is simple but ties latency to the request.
- At 10× scale, one API process and on-demand statistics (already 2.5 s at 100,000 rows) limit
  throughput. Remedy: queue and workers, API replicas, pre-aggregated counts, partitioning.
- Detection is the largest limit: new wording slips past. Next: a semantic model on redacted text,
  measured on independently labelled data.
- Masking misses compound number words and codes split across turns.
- Docker Compose is checked only in GitHub Actions, not on a local machine; English text only.

## 8. AI Assistance Audit Log

**Tools:** Claude Code (Claude Sonnet 5.5) for building.
ChatGPT, for review feedback and suggestions that were passed to the coding assistant.

**Use:** from my brief, the assistant designed and wrote the application code, tests, synthetic data
and documents, and ran the tests and benchmarks on my laptop.

**Flawed output, diagnosis and fix:** "Don't worry, just share your OTP" was marked safe. The
negation check saw "don't" earlier in the same clause and suppressed the finding. Fix: reassurance
phrases are removed before checking negation, with regression tests.

**Another:** a bare OTP given in reply was stored unmasked. Fix: remember that a code was requested
and mask the reply and any repeats.

**My own review:** [Only what you actually ran, read, changed and can explain.]
