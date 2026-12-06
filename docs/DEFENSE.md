# Technical Defense

## Why agents cannot execute

Direct agent execution would make every agent a trust boundary. The kernel centralizes mandates, suitability and liquidity so a malfunctioning or hostile agent can only propose.

## Why deterministic compliance matters

Compliance decisions must be reproducible. Integer paise and basis points prevent float rounding from changing financial boundaries.

## Warrants

Warrants bind order parameters, trading day, price, fee, account version and nonce, signed with HMAC-SHA256. Execution verifies the signature and rechecks every rule under a lock.

## Atomic execution

The ledger and account transition use a kernel lock and SQLite transaction. Failure restores account state, firm fill volume and ledger head.

## Hash chain

Every record references the previous digest. The independent auditor checks kind, day and payload in sequence.

## Independent replay

The auditor has no imports from engine, kernel or agents. It reconstructs holdings and rederives breaches and balances from ledger rows.

## SQLite

SQLite is suitable for a transactional, dependency-free local ledger. It is not a distributed execution database.

## Trade-offs and scaling

Holding-state copying favors clarity over throughput. Full replay favors independence over incremental performance. Production scaling would use partitioned ledgers, incremental audits and an external signing service.
