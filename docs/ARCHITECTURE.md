# Architecture

## Execution flow

`World -> Agents -> Kernel -> Warrant -> Ledger -> Auditor`

Agents create `Order` objects only. The kernel is the sole warrant issuer. The ledger is the only mutator and rechecks validity under its kernel lock. The auditor reads only ledger rows and replay state.

## Data model

Money is integer paise and limits are integer basis points. The account, mandate and instrument domains are dataclasses. SQLite stores append-only JSON payload rows and a SHA-256 chain.

## Persistence

`Ledger` creates missing tables without dropping existing tables. It reads the latest hash from `log`, commits appends in transactions and rolls back account, volume and head state on failure. Reopening a database preserves history.

## Warrant lifecycle

A warrant binds:

- Order parameters
- Trading day
- Execution price and fee
- Account version
- A unique nonce
- HMAC-SHA256 signature

Execution verifies signature, day, account identity and version, then rechecks compliance while locking both kernel and ledger state. Consumption is in-process; replayed duplicate executions are rejected.

## Independent audit

The auditor replays transactions, verifies sequence hashes, rederives rules and compares recorded end-of-day balances. It imports no engine, kernel or agent module.

## API and dashboard

The standard-library HTTP server exposes real result state. The dashboard polls JSON endpoints and has account, trade, agent, audit and pre-trade gate views.

## Scaling

The current design favors correctness and clarity. Holdings checks copy account state. SQLite serializes execution through a process lock. Production scaling would require an external signing service, partitioned ledgers or block-order allocation.
