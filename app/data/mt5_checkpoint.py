"""Atomic local SQLite checkpoints for MT5 collector state.

The caller controls commit timing: save only after downstream processing has
successfully committed. This store is not a distributed coordination service.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any


class MT5CheckpointStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS mt5_collector_checkpoints (
                    feed_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    state_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (feed_id, symbol)
                )
            """)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def save(self, *, feed_id: str, symbol: str, state: dict[str, Any]) -> None:
        if not feed_id or symbol != "XAUUSD":
            raise ValueError("checkpoint requires a feed id and exact XAUUSD symbol")
        payload = json.dumps(state, sort_keys=True, separators=(",", ":"), allow_nan=False)
        with self._connect() as db:
            with db:
                db.execute("""
                    INSERT INTO mt5_collector_checkpoints(feed_id, symbol, state_json)
                    VALUES (?, ?, ?)
                    ON CONFLICT(feed_id, symbol) DO UPDATE SET
                        state_json=excluded.state_json,
                        updated_at=CURRENT_TIMESTAMP
                """, (feed_id, symbol, payload))

    def load(self, *, feed_id: str, symbol: str = "XAUUSD") -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute("""
                SELECT state_json FROM mt5_collector_checkpoints
                WHERE feed_id=? AND symbol=?
            """, (feed_id, symbol)).fetchone()
        if row is None:
            return None
        state = json.loads(row[0])
        if not isinstance(state, dict):
            raise ValueError("checkpoint payload must be a JSON object")
        return state
