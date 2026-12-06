# Submission Header: Problem 5 – Autonomous Portfolio Management System

> **Reading guide:** this file is the technical report required by the challenge. Extra material (more results, rules, API, run guide, limitations, future work) is in [`docs/SUPPLEMENT.md`](docs/SUPPLEMENT.md). Please read both.

- **Candidate Name:** Juhi Laxmikant Khaitan
- **Institution & Roll Identifier:** VIT Chennai | 23BRS1365
- **GitHub Repository Link:** https://github.com/JuhiK03/Warrant-Autonomous-Portfolio-Management
- **Target Commit Hash:** 8a42e2d3d01103977a9fd4c0a1e11711f4742a8e4eb307e4a193a4085926cba8

## 1. Problem Definition

Manage 50 client portfolios over 504 synthetic trading days with zero compliance breaches or unsuitable trades. The guarantee is defined precisely: **no executed trade violates a trade rule or creates or worsens a portfolio-limit breach.** Breaches caused by market moves or reclassification cannot be prevented by any pre-trade check, so they are separated from trade-caused ones, detected and cured.

## 2. Solution Approach with Use Case

1. A portfolio manager loads instruments, mandates, prices and events (`make run`).
2. Each day Sentinel reads earlier prices; Allocator and Rebalancer propose trades; Guardian proposes cures; Red Team submits hostile orders.
3. One deterministic kernel approves, resizes or refuses each order, with reasons.
4. Approved orders receive a single-use HMAC-SHA256 warrant; the ledger executes nothing else.
5. An independent auditor replays the ledger; the dashboard shows the certificate, refusals and a live dry-run gate.

**Trade-offs:** deterministic agents over LLMs (reproducible, less adaptive); hard gate over penalty optimisation (guarantees over returns); resizing over refusal (more fills, extra checks).

## 3. User Interface Design

Standard-library dashboard: overview, account selector, holdings, NAV history, executed trades, refusals, agent activity, compliance, audit status and a dry-run gate. It polls real JSON APIs; no values are fabricated.

## 4. System Architecture & Technical Approach

For state _s_, trade _t_ and limit _L_: admit _t_ only if all hard and suitability rules hold and, for every _L_, `L(s+t)` holds, or `L(s)` was already breached and exposure does not increase. By induction, trades never create or deepen a breach.

- Integer paise and basis points; limits compared by cross-multiplication, so no float boundary errors.
- Resizing binary-searches lot counts; the result is fully re-checked.
- Warrants bind order, day, price, fee, account version and nonce.
- Append-only SQLite with a SHA-256 hash chain.
- Python standard library only: nothing to resolve at build time.

## 5. Invariants, Concurrency & Edge Conditions

**Invariants:** no execution without a warrant; cash never negative; no shorts or leverage; no trade-caused breach; firm-wide volume capped at 10% of daily volume; warrants cannot be replayed, altered or reused next day; identical inputs give an identical ledger head.

**Concurrency:** execution re-checks and commits under one lock, consumes the warrant, and rolls back account and volume state on failure.

**Tested (57 tests):** malformed orders, unknown accounts and instruments, invalid mandates, missing prices, halts, restrictions, odd lots, mandate downgrades, churn, replay, tampering, 32 concurrent fills, random hostile orders, bad datasets.

## 6. Empirical Benchmarks & Performance Metrics

**Environment:** Windows, Python 3.13.5, [CPU / RAM]. Synthetic regime-switching market, 39 instruments, 10 bps fee, 5 bps slippage, 10% participation cap.

| Measure                                   | Result                                              |
| ----------------------------------------- | --------------------------------------------------- |
| Sample: trades / resized                  | 12,845 / 231                                        |
| Trade-caused breaches, balance mismatches | 0, 0                                                |
| Three unseen seeds                        | 43,395 trades, 13,151 attacks, 0 failures           |
| Docker                                    | build, health check and named-volume restart passed |

Scaling (seed 2100), simulation / audit: 50 accounts 5.97 s / 5.33 s; 100 accounts 9.90 s / 10.53 s; 500 accounts 54.43 s / 64.97 s.

## 7. Trade-Off Analysis & Scalability Limits

Deterministic rules favour safety over adaptive alpha; integer arithmetic favours correctness; copying holdings favours clarity over speed; full replay favours independence over incremental speed; SQLite favours simplicity over distribution.

**Bottlenecks at 10× (500 accounts):** audit time grows about 12× against about 9× for simulation, and shared liquidity contention rises. **Remediation:** incremental audit from signed checkpoints, partitioned ledgers, an external asymmetric signing service, block orders with pro-rata allocation. Multi-process warrant consumption is a known limitation.

## 8. AI Assistance Audit Log

**Tool:** Claude (Anthropic) generated the initial code, tests and documents.

**Flaw 1:** individually valid warrants could jointly exceed the firm liquidity cap, because shared volume was only counted at fill. A test reproduced it. Fix: atomic re-check and commit under a lock, plus duplicate-execution, 32-thread and rollback tests.

**Flaw 2:** a dashboard JavaScript name collision (`top`) halted the page script while Python tests passed. A real-browser run diagnosed it; the variable was renamed.
