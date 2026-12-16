import json
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fundterm.db.schema import migrate

# Record kinds that invalidate_company marks stale, keyed by CIK or by ticker.
CIK_KINDS = ("company", "segments", "insiders", "insiders_form4_v1")
TICKER_KINDS = (
    "prices",
    "prices_max",
    "analysts",
    "valuation_market",
    "quarterly_statements_v1",
    "quarterly_ratios_v2",
    "ownership_market",
    "ownership_yahoo_v1",
)
TICKER_KIND_PREFIX = "news:"

# Upper bound for the serialized payload text kept in memory (characters).
RECORD_CACHE_BUDGET = 256 * 1024 * 1024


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
        # DuckDB point reads of `records.payload` slow down from ~1 ms to ~80 ms per query
        # once any payload has been written in the process, and stay slow until restart.
        # Keep serialized rows in memory so repeated reads skip DuckDB. Values are stored as
        # JSON text and decoded on every get, so callers can never mutate a shared object.
        self._records: OrderedDict[tuple[str, str], tuple[str, str, float] | None] = OrderedDict()
        self._records_size = 0

    def close(self) -> None:
        with self._lock:
            self._records.clear()
            self._records_size = 0
            self._connection.close()

    def _remember(self, kind: str, key: str, row: tuple[str, str, float] | None) -> None:
        """Store a row (or a known miss) in the record cache. Caller holds the lock."""
        previous = self._records.pop((kind, key), None)
        if previous is not None:
            self._records_size -= len(previous[0])
        if row is not None and len(row[0]) > RECORD_CACHE_BUDGET // 4:
            return
        self._records[(kind, key)] = row
        if row is not None:
            self._records_size += len(row[0])
        while self._records_size > RECORD_CACHE_BUDGET and self._records:
            _, evicted = self._records.popitem(last=False)
            if evicted is not None:
                self._records_size -= len(evicted[0])

    def _row(self, kind: str, key: str) -> tuple[str, str, float] | None:
        with self._lock:
            if (kind, key) in self._records:
                self._records.move_to_end((kind, key))
                return self._records[(kind, key)]
            row = self._connection.execute(
                "SELECT payload, source, fetched_at FROM records WHERE kind = ? AND key = ?",
                [kind, key],
            ).fetchone()
            cached = (row[0], row[1], row[2]) if row else None
            self._remember(kind, key, cached)
            return cached

    def get(
        self, kind: str, key: str, *, ttl: float = float("inf"), now: float | None = None
    ) -> Cached | None:
        row = self._row(kind, key)
        if row is None:
            return None
        return Cached(
            json.loads(row[0]), row[1], row[2], (time.time() if now is None else now) - row[2] < ttl
        )

    def exists(self, kind: str, key: str) -> bool:
        return self._row(kind, key) is not None

    def invalidate_company(self, cik: str, ticker: str) -> None:
        """Mark cached records for a company stale so the next read refreshes them."""
        kinds = ", ".join(f"'{kind}'" for kind in CIK_KINDS)
        ticker_kinds = ", ".join(f"'{kind}'" for kind in TICKER_KINDS)
        with self._lock:
            self._connection.execute(
                "UPDATE records SET fetched_at = 0 "
                f"WHERE (key = ? AND kind IN ({kinds})) "
                f"OR (key = ? AND (kind IN ({ticker_kinds}) OR kind LIKE '{TICKER_KIND_PREFIX}%'))",
                [cik, ticker],
            )
            for (kind, key), row in list(self._records.items()):
                if row is not None and (
                    (key == cik and kind in CIK_KINDS)
                    or (
                        key == ticker
                        and (kind in TICKER_KINDS or kind.startswith(TICKER_KIND_PREFIX))
                    )
                ):
                    self._records[(kind, key)] = (row[0], row[1], 0.0)

    def put(
        self, kind: str, key: str, value: Any, source: str, *, now: float | None = None
    ) -> None:
        serialized = json.dumps(value)
        fetched_at = time.time() if now is None else now
        with self._lock:
            self._connection.execute(
                "INSERT OR REPLACE INTO records VALUES (?, ?, ?, ?, ?)",
                [kind, key, serialized, source, fetched_at],
            )
            self._remember(kind, key, (serialized, source, fetched_at))

    def chart_templates(self) -> list[dict]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT payload FROM records WHERE kind = 'chart_template' ORDER BY key"
            ).fetchall()
        return [json.loads(payload) for (payload,) in rows]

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

    def save_consensus(
        self, ticker: str, fetched_at: float, observed_on: str, payload: dict
    ) -> None:
        serialized = json.dumps(payload)
        with self._lock:
            self._connection.execute(
                "INSERT INTO consensus_snapshots VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
                [ticker, fetched_at, observed_on, serialized],
            )

    def consensus_snapshots(self, ticker: str) -> list[dict]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT observed_on, payload FROM consensus_snapshots "
                "WHERE ticker = ? ORDER BY fetched_at",
                [ticker],
            ).fetchall()
        return [{**json.loads(payload), "date": day} for day, payload in rows]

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

    def save_kpi(
        self,
        cik: str,
        name: str,
        period: str,
        value: float | None,
        unit: str,
        status: str,
        document: str,
        quote: str,
        start_offset: int | None,
        end_offset: int | None,
        model: str,
        prompt_version: str,
        now: float | None = None,
    ) -> None:
        with self._lock:
            self._connection.execute(
                "INSERT OR REPLACE INTO kpi_values VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'KPI', ?)",
                [
                    cik,
                    name,
                    period,
                    value,
                    unit,
                    status,
                    document,
                    quote,
                    start_offset,
                    end_offset,
                    model,
                    prompt_version,
                    time.time() if now is None else now,
                ],
            )

    def kpi_values(self, cik: str) -> list[dict]:
        with self._lock:
            cursor = self._connection.execute(
                "SELECT k.cik, name, period, value, unit, status, document, quote, "
                "start_offset, end_offset, model, prompt_version, "
                "json_extract_string(doc.payload, '$.url') AS document_url, "
                "CASE WHEN json_extract_string(doc.payload, '$.period') = k.period "
                "THEN json_extract_string(doc.payload, '$.period_end') END AS period_end "
                "FROM kpi_values k LEFT JOIN records doc "
                "ON doc.kind = 'kpi_document' AND doc.key = k.cik || ':' || k.document "
                "WHERE k.cik = ? ORDER BY name, period",
                [cik],
            )
            columns = [column[0] for column in cursor.description]
            return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]

    def kpi_documents(self, cik: str) -> dict[str, dict]:
        """Every stored extraction document for an issuer, keyed by accession."""
        with self._lock:
            rows = self._connection.execute(
                "SELECT key, payload FROM records WHERE kind = 'kpi_document' AND key LIKE ?",
                [f"{cik}:%"],
            ).fetchall()
        return {key.split(":", 1)[1]: json.loads(payload) for key, payload in rows}

    def kpi_list(self, cik: str) -> list[dict] | None:
        cached = self.get("kpi_list", cik)
        return cached.value if cached is not None else None

    def save_kpi_list(self, cik: str, entries: list[dict], now: float | None = None) -> None:
        self.put("kpi_list", cik, entries, "local", now=now)

    def xbrl_value(self, cik: str, metric: str, period: str) -> float | None:
        """The SEC figure for one metric and quarter, for the 0.5 % cross-check."""
        cached = self.get("company", cik)
        if cached is None:
            return None
        for row in cached.value.get("financials", {}).get("values", []):
            if (
                row.get("metric") == metric
                and row.get("period") == "quarter"
                and row.get("fiscal_year") is not None
                and f"{row['fiscal_year']}-Q{row.get('fiscal_quarter')}" == period
            ):
                return float(row["value"])
        return None
