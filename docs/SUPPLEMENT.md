# Warrant: Supplementary Material

> Companion to [`SUBMISSION.md`](../SUBMISSION.md), which holds the PDF-required report. This file is extra material; where it clashes with `README.md`, the README wins. Items tagged `[verify]` come from an earlier build and must be re-run on the final repo or deleted.

## A. Additional results
| Measure | Result |
|---|---|
| Same agents with the gate removed `[verify]` | 11,901 unwarranted trades, including 967 rule violations (liquidity 693, leverage 135, minimum cash 71, round trip 35, halted 33) |
| Adversarial orders approved `[verify]` | 0 of 4,343 on the sample |
| Market-drift / event breach episodes `[verify]` | 62, all cured; median 2 days, p95 4, max 5 |
| 20 further unseen markets `[verify]` | 264,137 trades, 86,574 attacks, 0 invariant failures |
| 10 markets at 3x volatility `[verify]` | 105,463 trades, 43,343 attacks, 0 failures |
| Decision latency `[verify]` | p50 about 30 µs, p99 about 230 µs |
| 500 accounts on an earlier 2 vCPU Linux run `[verify]` | 181,614 trades, 0 breaches, run 29 s, audit 29 s, liquidity the binding limit, max cure 28 days |

The timings in the main report (Windows run) take precedence over the earlier Linux timings above; the machines differ.

**Returns, stated honestly `[verify]`:** on the sample (a strong bull market) Sharpe over 5.5% cash was 1.5–1.7 per profile. Across 20 unseen markets it was 0.22 ± 0.27 (95% CI), not significantly above zero; mean portfolio return 15.0% ± 4.8% against 16.1% ± 11.7% for the index. The system is claimed to be safe, not profitable.

## B. Rules enforced
| Scope | Rules |
|---|---|
| Every trade | positive lot-sized quantity, no halted instrument, no short, no leverage, no same-day round trip, firm-wide 10% of daily volume |
| Buys | client risk ceiling, excluded sectors, rating floor, horizon, accredited-only, restricted list, annual turnover cap |
| Portfolio | issuer, sector, equity, average-risk and minimum-cash limits |

Dataset events: `halt`, `reclassify`, `restrict`, `unrestrict`, `mandate`.

## C. Execution flow
```mermaid
flowchart LR
  M[Market + events] --> S[Sentinel]
  S --> R[Allocator + Rebalancer]
  M --> G[Guardian]
  X[Red team] -. check only .-> K
  R -->|Order| K{Compliance kernel}
  G -->|Order| K
  K -->|signed warrant| L[(Hash-chained SQLite ledger)]
  K -->|refusal + reasons| D[Dashboard]
  L --> A[Independent auditor] --> D
```
Each day: apply events, read signals from earlier days only, run the Guardian for every account, rebalance accounts that are due (every 21 days, on a drawdown or regime change, or after a market event), then seal end-of-day balances. The auditor imports nothing from the engine or kernel.

## D. How to run
Prerequisite: Python 3.11+.

```bash
make run                       # or: python run.py run   (writes out/report.html, out/results.json)
make serve                     # or: python run.py serve --host 127.0.0.1 --port 8000
python -m pytest -q            # or: python run.py test | make test
docker build -t warrant .
docker run --rm -p 8000:8000 -v warrant-data:/app/out warrant
```
Environment variables: `WARRANT_HOST`, `WARRANT_PORT`, `WARRANT_DB` (default `out/ledger.db`). No API keys or database server are needed.

## E. API
| Endpoint | Purpose |
|---|---|
| `/health` | Application health |
| `/api/check` | Dry-run warrant decision |
| `/api/summary` | Accounts, AUM, cash and trade totals |
| `/api/accounts`, `/api/accounts/{id}` | Account listing; mandates, holdings and NAV history |
| `/api/holdings` | Holdings, optionally filtered by account |
| `/api/trades` | Executed ledger transactions |
| `/api/rejections` | Refused proposals and reasons |
| `/api/agents` | Aggregate agent activity |
| `/api/metrics` | Performance and decision latency |
| `/api/audit` | Ledger integrity and replay status |
| `/api/simulation` | Day and completion status |

```bash
curl -X POST http://127.0.0.1:8000/api/check -H "Content-Type: application/json" \
  -d '{"account":"C001","instrument":"NOTE_0","side":"BUY","qty":100}'
```

## F. Repository map
`src/warrant/` holds `engine.py` (orchestration), `agents.py`, `kernel.py` (rules and warrants), `ledger.py` (execution, hash chain), `auditor.py` (independent replay), `server.py`, `dashboard.html`, plus `market.py`, `domain.py`, `metrics.py`, `report.py`, `cli.py`. `tests/` holds invariant, adversarial and integration tests. `docs/` holds architecture and guides. `data/sample/` is the evaluation dataset.

## G. Other bugs found and fixed during development
- Blocked-order samples omitted later rules (now kept per rule).
- Sharpe originally used a zero risk-free rate, flattering low-volatility books (now excess over 5.5% cash).

## H. Limitations
- Synthetic market data only; no broker, order book or market impact; orders fill fully at the day's price plus fixed slippage and fee.
- One Python process; SQLite is not a distributed database.
- Process-local HMAC keys are not suitable for a distributed signing service; the signature guards against programming errors, not hostile code in the same process.
- The server is intentionally unauthenticated and designed for local evaluation.
- Drift is measured at end of day; taxes, corporate actions, deposits and withdrawals are not modelled.
- The strategy is deliberately simple and shows no demonstrated edge over cash `[verify]`.

## I. Future work
Real market-data adapter, firm-level block orders with pro-rata allocation, incremental auditing, kernel as a separate signing service with asymmetric signatures, policy rules loaded from versioned files.

## J. Product identity
**Warrant.** *No warrant, no trade.* Propose freely, authorise strictly, verify independently. Palette: paper `#F4F1EA`, ink `#16211D`, seal green `#0F6B4F`, refusal red `#B23A2B`, amber `#946000`.
