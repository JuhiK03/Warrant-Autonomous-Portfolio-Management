"""Append-only, hash-chained SQLite ledger and the only code that mutates accounts."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from dataclasses import asdict

from .domain import BUY, Account
from .kernel import Kernel, Warrant

ZERO = "0" * 64


def chain(prev: str, kind: str, day: int, payload: str) -> str:
    return hashlib.sha256(f"{prev}|{kind}|{day}|{payload}".encode()).hexdigest()


class Ledger:
    def __init__(self, path: str = ":memory:"):
        self.lock = threading.RLock()
        try:
            self.db = sqlite3.connect(path, check_same_thread=False)
            self.db.execute("PRAGMA foreign_keys = ON")
            self.db.execute("PRAGMA busy_timeout = 5000")
            self.db.execute("CREATE TABLE IF NOT EXISTS schema_meta("
                            "key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            self.db.execute("CREATE TABLE IF NOT EXISTS log("
                            "seq INTEGER PRIMARY KEY, kind TEXT NOT NULL,"
                            "day INTEGER NOT NULL, payload TEXT NOT NULL, hash TEXT NOT NULL)")
            columns = {row[1] for row in self.db.execute("PRAGMA table_info(log)")}
            required = {"seq", "kind", "day", "payload", "hash"}
            if not required.issubset(columns):
                raise sqlite3.DatabaseError("existing ledger has an incompatible log schema")
            self.db.execute("INSERT OR REPLACE INTO schema_meta(key, value) "
                            "VALUES ('schema_version', '1')")
            self.db.commit()
        except sqlite3.Error as exc:
            raise sqlite3.DatabaseError(f"cannot initialize ledger at {path!r}: {exc}") from exc
        self.head = self._read_head()

    def _read_head(self) -> str:
        row = self.db.execute(
            "SELECT hash FROM log ORDER BY seq DESC LIMIT 1").fetchone()
        return row[0] if row else ZERO

    def close(self) -> None:
        with self.lock:
            self.db.close()

    def append(self, kind: str, day: int, payload: dict) -> None:
        with self.lock:
            try:
                self.db.execute("BEGIN IMMEDIATE")
                self.head = self._read_head()
                self._append_unchecked(kind, day, payload)
                self.db.commit()
            except sqlite3.Error:
                self.db.rollback()
                raise

    def _append_unchecked(self, kind: str, day: int, payload: dict) -> None:
        text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        digest = chain(self.head, kind, day, text)
        self.db.execute(
            "INSERT INTO log(kind, day, payload, hash) VALUES (?,?,?,?)",
            (kind, day, text, digest))
        self.head = digest

    def execute(self, kernel: Kernel, acct: Account, w: Warrant) -> None:
        with kernel.lock:
            with self.lock:
                try:
                    self.db.execute("BEGIN IMMEDIATE")
                    if not kernel.verify(acct, w):
                        raise PermissionError("invalid, stale or replayed warrant")
                    if kernel.violations(acct, w.order):
                        raise PermissionError("warrant no longer admissible")

                    snapshot = (
                        acct.cash, dict(acct.holdings),
                        list(acct.buys), dict(acct.traded_today), acct.version)
                    iid = w.order.instrument
                    old_volume = kernel.volume.get(iid, 0)
                    old_head = self._read_head()
                    self.head = old_head
                    try:
                        self._apply_unchecked(kernel, acct, w)
                        self.db.commit()
                    except BaseException:
                        self.db.rollback()
                        acct.cash, acct.holdings, acct.buys, acct.traded_today, acct.version = snapshot
                        if old_volume:
                            kernel.volume[iid] = old_volume
                        else:
                            kernel.volume.pop(iid, None)
                        kernel.unconsume(w)
                        self.head = old_head
                        raise
                    kernel.consume(w)
                except PermissionError:
                    self.db.rollback()
                    raise
                except sqlite3.Error as exc:
                    self.db.rollback()
                    raise sqlite3.DatabaseError(f"ledger execution failed: {exc}") from exc

    def apply(self, kernel: Kernel, acct: Account, w: Warrant) -> None:
        """State transition. Called without verification only by the ungated ablation."""
        with self.lock:
            snapshot = (
                acct.cash, dict(acct.holdings),
                list(acct.buys), dict(acct.traded_today), acct.version)
            iid = w.order.instrument
            old_volume = kernel.volume.get(iid, 0)
            old_head = self._read_head()
            try:
                self.db.execute("BEGIN IMMEDIATE")
                self.head = old_head
                self._apply_unchecked(kernel, acct, w)
                self.db.commit()
            except BaseException:
                self.db.rollback()
                acct.cash, acct.holdings, acct.buys, acct.traded_today, acct.version = snapshot
                if old_volume:
                    kernel.volume[iid] = old_volume
                else:
                    kernel.volume.pop(iid, None)
                self.head = old_head
                raise

    def _apply_unchecked(self, kernel: Kernel, acct: Account, w: Warrant) -> None:
        o = w.order
        sign = 1 if o.side == BUY else -1
        acct.cash -= sign * w.price * o.qty + w.fee
        qty = acct.holdings.get(o.instrument, 0) + sign * o.qty
        if qty:
            acct.holdings[o.instrument] = qty
        else:
            acct.holdings.pop(o.instrument, None)
        if o.side == BUY:
            acct.buys.append((w.day, w.price * o.qty))
        acct.traded_today[o.instrument] = o.side
        acct.version += 1
        kernel.record_fill(w)
        self._append_unchecked("TRADE", w.day, {
            **asdict(o),
            "price": w.price,
            "fee": w.fee,
            "warrant_day": w.day,
            "account_version": w.account_version,
            "warrant_nonce": w.nonce,
        })
