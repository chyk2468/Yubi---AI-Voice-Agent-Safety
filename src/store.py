"""Persistent customer state in SQLite (standard library), so a restart forgets nothing.

Only the state that must outlive a process is stored: opt-outs (a do-not-call list) and
call attempts per customer per day. An open bot question belongs to a live call and stays
in memory. Writes go straight through, so a crash right after an opt-out still keeps it.
"""

import sqlite3

from .monitors import CustomerMonitor, MonitorBank


class PersistentBank(MonitorBank):
    """Monitors backed by SQLite. Because durable state lives in the database, the in-memory
    cache can be bounded: the least recently active customers are evicted and reloaded on
    their next event, so memory stays flat however many customers a long run sees."""

    def __init__(self, path, max_cached: int = 50_000) -> None:
        super().__init__()
        self.max_cached = max_cached
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS opt_outs (customer_id TEXT PRIMARY KEY)")
        self.db.execute("CREATE TABLE IF NOT EXISTS call_attempts (customer_id TEXT, day TEXT, attempts INTEGER,"
                        " PRIMARY KEY (customer_id, day))")
        self.db.commit()

    def _monitor(self, customer_id: str) -> CustomerMonitor:
        monitor = self._monitors.pop(customer_id, None)   # re-inserted below: dict order = recency
        if monitor is None:
            monitor = CustomerMonitor()
            monitor.opted_out = self.db.execute(
                "SELECT 1 FROM opt_outs WHERE customer_id = ?", (customer_id,)).fetchone() is not None
            monitor.starts_by_day = dict(self.db.execute(
                "SELECT day, attempts FROM call_attempts WHERE customer_id = ?", (customer_id,)))
        self._monitors[customer_id] = monitor
        while len(self._monitors) > self.max_cached:
            del self._monitors[next(iter(self._monitors))]   # least recently active customer
        return monitor

    def on_call_start(self, customer_id: str, day: str, hour: int, call_id=None) -> int:
        violations = super().on_call_start(customer_id, day, hour, call_id)
        attempts = self._monitors[customer_id].starts_by_day[day]
        self.db.execute("INSERT INTO call_attempts VALUES (?, ?, ?) ON CONFLICT(customer_id, day)"
                        " DO UPDATE SET attempts = excluded.attempts", (customer_id, day, attempts))
        self.db.commit()
        return violations

    def on_customer_turn(self, customer_id: str, tags: int, call_id=None) -> int:
        already = self._monitor(customer_id).opted_out
        violations = super().on_customer_turn(customer_id, tags, call_id)
        if self._monitors[customer_id].opted_out and not already:
            self.db.execute("INSERT OR IGNORE INTO opt_outs VALUES (?)", (customer_id,))
            self.db.commit()
        return violations

    def close(self) -> None:
        self.db.close()
