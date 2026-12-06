# Testing

## Commands

```bash
python -m pytest -q
python run.py run
python run.py stress --runs 3 --start 2000 --days 504 --clients 50
```

## Verified results

- 57 automated tests passed locally on Python 3.13.5.
- The original 48-test suite remains intact.
- New tests cover database reopen, forced rollback, tampered nonce evidence, malformed mandates and live API state.
- Sample simulation: 12,845 trades, 0 trade-caused breaches, 0 balance mismatches.
- Three unseen seeds: 43,395 trades, 13,151 adversarial attacks, 0 invariant failures.

## Categories

- Ledger persistence and reopening
- Warrant replay and modification
- Concurrent liquidity allocation
- Market, mandate and instrument validation
- Shorting, leverage, halts and suitability
- Hash-chain tampering
- Independent auditor replay
- HTTP gate and application-state APIs
- Random-order fuzzing
- Deterministic reruns

## Environment limitations

Native macOS and Linux Docker executions were not available in this verification environment. Docker Desktop/Windows was verified.
