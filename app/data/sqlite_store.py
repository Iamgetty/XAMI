import sqlite3
from pathlib import Path
from typing import Iterator

from app.models import Tick


class SQLiteTickStore:
    """Local research store; one provider stream per query/replay."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self):
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS xauusd_ticks (
                    source TEXT NOT NULL,
                    symbol TEXT NOT NULL CHECK (symbol = 'XAUUSD'),
                    timestamp TEXT NOT NULL,
                    bid REAL NOT NULL CHECK (bid > 0),
                    ask REAL NOT NULL CHECK (ask >= bid),
                    PRIMARY KEY (source, timestamp, bid, ask)
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_xauusd_ticks_source_time
                ON xauusd_ticks(source, timestamp)
            """)

    def insert_many(self, ticks: list[Tick]) -> int:
        if any(t.symbol != "XAUUSD" for t in ticks):
            raise ValueError("Only XAUUSD ticks may be stored")
        rows = [
            (t.source, t.symbol, t.timestamp.isoformat(), t.bid, t.ask)
            for t in ticks
        ]
        with self._connect() as db:
            before = db.total_changes
            db.executemany("""
                INSERT OR IGNORE INTO xauusd_ticks(source, symbol, timestamp, bid, ask)
                VALUES (?, ?, ?, ?, ?)
            """, rows)
            return db.total_changes - before

    def iter_ticks(self, source: str) -> Iterator[Tick]:
        with self._connect() as db:
            cursor = db.execute("""
                SELECT source, symbol, timestamp, bid, ask
                FROM xauusd_ticks
                WHERE source = ?
                ORDER BY timestamp ASC
            """, (source,))
            rows = cursor.fetchall()
        for row in rows:
            yield Tick(
                source=row["source"], symbol=row["symbol"],
                timestamp=row["timestamp"], bid=row["bid"], ask=row["ask"],
            )

    def count(self, source: str | None = None) -> int:
        with self._connect() as db:
            if source is None:
                return db.execute("SELECT COUNT(*) FROM xauusd_ticks").fetchone()[0]
            return db.execute(
                "SELECT COUNT(*) FROM xauusd_ticks WHERE source = ?", (source,)
            ).fetchone()[0]
