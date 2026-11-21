import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fundterm.db.schema import migrate


@dataclass(frozen=True)
class Cached:
    value: Any
    source: str
    fetched_at: float
    fresh: bool


class Repository:
    def __init__(self, path: Path) -> None:
        import duckdb

        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = duckdb.connect(str(path))
        self.version = migrate(self._connection)

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def get(
        self, kind: str, key: str, *, ttl: float = float("inf"), now: float | None = None
    ) -> Cached | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT payload, source, fetched_at FROM records WHERE kind = ? AND key = ?",
                [kind, key],
            ).fetchone()
        if not row:
            return None
        return Cached(
            json.loads(row[0]), row[1], row[2], (time.time() if now is None else now) - row[2] < ttl
        )

    def exists(self, kind: str, key: str) -> bool:
        with self._lock:
            row = self._connection.execute(
                "SELECT 1 FROM records WHERE kind = ? AND key = ?", [kind, key]
            ).fetchone()
        return row is not None

    def put(
        self, kind: str, key: str, value: Any, source: str, *, now: float | None = None
    ) -> None:
        with self._lock:
            self._connection.execute(
                "INSERT OR REPLACE INTO records VALUES (?, ?, ?, ?, ?)",
                [kind, key, json.dumps(value), source, time.time() if now is None else now],
            )

    def set_watchlist(self, ticker: str, present: bool) -> None:
        with self._lock:
            if present:
                self._connection.execute(
                    "INSERT INTO watchlist VALUES (?, 'local', ?) ON CONFLICT DO NOTHING",
                    [ticker, time.time()],
                )
            else:
                self._connection.execute("DELETE FROM watchlist WHERE ticker = ?", [ticker])

    def watchlist(self) -> list[str]:
        with self._lock:
            return [
                row[0]
                for row in self._connection.execute(
                    "SELECT ticker FROM watchlist ORDER BY ticker"
                ).fetchall()
            ]

    def save_facts(self, cik: str, data: dict, *, now: float | None = None) -> None:
        rows = []
        fetched = time.time() if now is None else now
        for namespace, concepts in data.get("facts", {}).items():
            for tag, concept in concepts.items():
                for unit, facts in concept.get("units", {}).items():
                    for fact in facts:
                        rows.append(
                            [
                                cik,
                                namespace,
                                tag,
                                unit,
                                fact.get("start", ""),
                                fact["end"],
                                fact.get("accn", ""),
                                fact.get("filed", ""),
                                json.dumps(fact),
                                "SEC",
                                fetched,
                            ]
                        )
        if not rows:
            return
        with self._lock:
            self._connection.execute("BEGIN TRANSACTION")
            try:
                self._connection.execute(
                    "INSERT INTO fact_history SELECT unnest(?), unnest(?), unnest(?), "
                    "unnest(?), unnest(?), unnest(?), unnest(?), unnest(?), unnest(?), "
                    "unnest(?), unnest(?) "
                    "ON CONFLICT DO NOTHING",
                    [list(column) for column in zip(*rows, strict=True)],
                )
                self._connection.execute("COMMIT")
            except BaseException:
                self._connection.execute("ROLLBACK")
                raise
