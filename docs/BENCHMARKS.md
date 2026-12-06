# Benchmarks

Environment:

- Windows
- Python 3.13.5
- Docker Desktop with Docker Engine
- Named Docker volume `warrant-verify-data`

## Sample

| Measure | Result |
|---|---|
| Accounts / days | 50 / 504 |
| Trades | 12,845 |
| Resized | 231 |
| Rejected | 910 |
| Adversarial approved | 0 |
| Trade breaches | 0 |
| Balance mismatches | 0 |

## Unseen seeds

Three seeds at 504 days and 50 accounts:

- 43,395 trades
- 13,151 adversarial proposals
- 0 invariant failures

## Account scaling

Measured locally with seed 2100 and 504 trading days:

| Accounts | Simulation | Audit | Trades | Refused |
|---:|---:|---:|---:|---:|
| 50 | 5.971 s | 5.328 s | 16,998 | 678 |
| 100 | 9.896 s | 10.533 s | 39,134 | 4,315 |
| 500 | 54.430 s | 64.965 s | 212,620 | 145,252 |

No compliance breaches were found in these runs.

## Docker

Image build succeeded. Container startup exposed `/health` and dashboard APIs successfully. The container was healthy and survived restart with the named-volume SQLite ledger.
