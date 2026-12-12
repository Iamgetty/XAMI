"""Durable causal archive for ETF shares and explicit gold-futures contracts.

ETF and futures records retain their own quote units and metadata. They are
never coerced into the XAUUSD quote schema or stitched into continuous futures.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.intelligence.etf_sessions import ETFExchangeSession, ETFQuote
from app.intelligence.gold_futures_curve import GoldFutureContract, GoldFutureQuote


def _iso(value: datetime, name: str) -> str:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(timezone.utc)


class CrossMarketInstrumentArchive:
    """Append-only SQLite archive with hash verification and availability-time replay."""

    def __init__(self, path: str | Path, *, max_payload_bytes: int = 4 * 1024 * 1024) -> None:
        if isinstance(max_payload_bytes, bool) or not isinstance(max_payload_bytes, int) or max_payload_bytes < 1:
            raise ValueError("max_payload_bytes must be a positive integer")
        self.path = str(path)
        self.max_payload_bytes = max_payload_bytes
        with self._connect() as db:
            if str(db.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower() != "wal":
                raise RuntimeError("SQLite WAL mode is required")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS cross_market_instrument_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL CHECK(event_type IN ('etf','future')),
                    provider TEXT NOT NULL,
                    feed_id TEXT NOT NULL,
                    instrument TEXT NOT NULL,
                    contract_month TEXT NOT NULL DEFAULT '',
                    source_timestamp TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    normalized_json TEXT NOT NULL,
                    raw_payload BLOB NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    rights_status TEXT NOT NULL CHECK(rights_status IN ('research_approved','commercial_approved')),
                    rights_evidence_ref TEXT NOT NULL,
                    retention_expires_at TEXT,
                    UNIQUE(event_type,provider,feed_id,instrument,contract_month,source_timestamp)
                );
                CREATE INDEX IF NOT EXISTS idx_cross_market_replay
                  ON cross_market_instrument_events(event_type,source_timestamp,received_at,event_id);
                CREATE TRIGGER IF NOT EXISTS cross_market_no_update
                  BEFORE UPDATE ON cross_market_instrument_events
                  BEGIN SELECT RAISE(ABORT, 'cross_market_instrument_events is append-only'); END;
                CREATE TABLE IF NOT EXISTS cross_market_purge_guard (
                    id INTEGER PRIMARY KEY CHECK(id=1), active INTEGER NOT NULL CHECK(active IN (0,1))
                );
                INSERT OR IGNORE INTO cross_market_purge_guard(id,active) VALUES(1,0);
                CREATE TABLE IF NOT EXISTS cross_market_purge_log (
                    purge_id INTEGER PRIMARY KEY AUTOINCREMENT, event_id INTEGER NOT NULL,
                    purged_at TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
                    retention_expires_at TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS cross_market_purge_log_no_update
                  BEFORE UPDATE ON cross_market_purge_log
                  BEGIN SELECT RAISE(ABORT, 'cross_market_purge_log is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS cross_market_purge_log_no_delete
                  BEFORE DELETE ON cross_market_purge_log
                  BEGIN SELECT RAISE(ABORT, 'cross_market_purge_log is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS cross_market_no_delete
                  BEFORE DELETE ON cross_market_instrument_events
                  WHEN (SELECT active FROM cross_market_purge_guard WHERE id=1) != 1
                  BEGIN SELECT RAISE(ABORT, 'cross_market_instrument_events is append-only except audited retention purge'); END;
            """)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=30.0)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _append(self, *, event_type: str, provider: str, feed_id: str, instrument: str,
                contract_month: str, source_timestamp: datetime, received_at: datetime,
                normalized: dict, raw_payload: bytes, rights_status: str,
                rights_evidence_ref: str, retention_expires_at: datetime | None) -> int:
        if not isinstance(raw_payload, bytes) or not raw_payload:
            raise ValueError("raw_payload must contain original non-empty source bytes")
        if len(raw_payload) > self.max_payload_bytes:
            raise ValueError("raw_payload exceeds max_payload_bytes")
        if rights_status not in ("research_approved", "commercial_approved"):
            raise PermissionError("cross-market archive requires approved data rights")
        if not isinstance(rights_evidence_ref, str) or not rights_evidence_ref.strip():
            raise ValueError("rights_evidence_ref is required")
        source_iso = _iso(source_timestamp, "source_timestamp")
        received_iso = _iso(received_at, "received_at")
        expiry_iso = _iso(retention_expires_at, "retention_expires_at") if retention_expires_at else None
        body = json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        digest = hashlib.sha256(raw_payload).hexdigest()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT event_id,normalized_json,payload_sha256,received_at,rights_status,
                       rights_evidence_ref,retention_expires_at
                FROM cross_market_instrument_events
                WHERE event_type=? AND provider=? AND feed_id=? AND instrument=?
                  AND contract_month=? AND source_timestamp=?
            """, (event_type,provider,feed_id,instrument,contract_month,source_iso)).fetchone()
            if row:
                if (row["normalized_json"] != body or row["payload_sha256"] != digest
                    or row["received_at"] != received_iso or row["rights_status"] != rights_status
                    or row["rights_evidence_ref"] != rights_evidence_ref
                    or row["retention_expires_at"] != expiry_iso):
                    raise ValueError("source identity already exists with conflicting event data")
                return int(row["event_id"])
            cur = db.execute("""
                INSERT INTO cross_market_instrument_events
                (event_type,provider,feed_id,instrument,contract_month,source_timestamp,received_at,
                 normalized_json,raw_payload,payload_sha256,rights_status,rights_evidence_ref,retention_expires_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (event_type,provider,feed_id,instrument,contract_month,source_iso,received_iso,
                  body,sqlite3.Binary(raw_payload),digest,rights_status,rights_evidence_ref,expiry_iso))
            return int(cur.lastrowid)

    def append_etf(self, quote: ETFQuote, session: ETFExchangeSession, *,
                   raw_payload: bytes, retention_expires_at: datetime | None = None) -> int:
        if not isinstance(quote, ETFQuote) or not isinstance(session, ETFExchangeSession):
            raise TypeError("append_etf requires ETFQuote and ETFExchangeSession")
        if not (session.opens_at <= quote.source_timestamp < session.closes_at):
            raise ValueError("ETF quote timestamp must fall inside its declared exchange session")
        item = {
            "provider": quote.provider, "feed_id": quote.feed_id, "instrument": quote.instrument,
            "source_timestamp": _iso(quote.source_timestamp, "source_timestamp"),
            "received_at": _iso(quote.received_at, "received_at"),
            "bid": str(quote.bid), "ask": str(quote.ask), "currency": quote.currency,
            "quote_unit": quote.quote_unit, "adjustment_factor": str(quote.adjustment_factor),
            "adjustment_evidence_ref": quote.adjustment_evidence_ref,
            "rights_status": quote.rights_status, "rights_evidence_ref": quote.rights_evidence_ref,
            "session": {"session_id": session.session_id, "opens_at": _iso(session.opens_at, "opens_at"),
                        "closes_at": _iso(session.closes_at, "closes_at"),
                        "calendar_evidence_ref": session.calendar_evidence_ref},
        }
        return self._append(event_type="etf",provider=quote.provider,feed_id=quote.feed_id,
            instrument=quote.instrument,contract_month="",source_timestamp=quote.source_timestamp,
            received_at=quote.received_at,normalized=item,raw_payload=raw_payload,
            rights_status=quote.rights_status,rights_evidence_ref=quote.rights_evidence_ref,
            retention_expires_at=retention_expires_at)

    def append_future(self, quote: GoldFutureQuote, contract: GoldFutureContract, *,
                      raw_payload: bytes, retention_expires_at: datetime | None = None) -> int:
        if not isinstance(quote, GoldFutureQuote) or not isinstance(contract, GoldFutureContract):
            raise TypeError("append_future requires GoldFutureQuote and GoldFutureContract")
        if (quote.provider,quote.instrument,quote.contract_month,quote.currency,quote.quote_unit) != (
            contract.provider,contract.instrument,contract.contract_month,contract.currency,contract.quote_unit):
            raise ValueError("futures quote does not match exact registered contract metadata")
        item = {
            "provider": quote.provider, "instrument": quote.instrument,
            "contract_month": quote.contract_month,
            "source_timestamp": _iso(quote.source_timestamp, "source_timestamp"),
            "received_at": _iso(quote.received_at, "received_at"),
            "bid": str(quote.bid), "ask": str(quote.ask), "currency": quote.currency,
            "quote_unit": quote.quote_unit, "rights_status": quote.rights_status,
            "rights_evidence_ref": quote.rights_evidence_ref,
            "contract": {"last_trade_at": _iso(contract.last_trade_at, "last_trade_at"),
                         "first_notice_at": _iso(contract.first_notice_at, "first_notice_at")
                            if contract.first_notice_at else None,
                         "tick_size": str(contract.tick_size),
                         "metadata_evidence_ref": contract.metadata_evidence_ref},
        }
        return self._append(event_type="future",provider=quote.provider,feed_id=quote.instrument,
            instrument=quote.instrument,contract_month=quote.contract_month,
            source_timestamp=quote.source_timestamp,received_at=quote.received_at,
            normalized=item,raw_payload=raw_payload,rights_status=quote.rights_status,
            rights_evidence_ref=quote.rights_evidence_ref,retention_expires_at=retention_expires_at)

    def load_etf(self, *, event_time: datetime, availability_time: datetime,
                 max_rows: int = 100_000) -> tuple[tuple[ETFQuote, ...], tuple[ETFExchangeSession, ...]]:
        event_iso, available_iso = _iso(event_time,"event_time"), _iso(availability_time,"availability_time")
        if availability_time < event_time:
            raise ValueError("availability_time cannot precede event_time")
        if isinstance(max_rows,bool) or not isinstance(max_rows,int) or max_rows < 1:
            raise ValueError("max_rows must be a positive integer")
        with self._connect() as db:
            rows = db.execute("""SELECT normalized_json FROM cross_market_instrument_events
                WHERE event_type='etf' AND source_timestamp<=? AND received_at<=?
                ORDER BY provider,feed_id,instrument,source_timestamp,event_id LIMIT ?""",
                (event_iso,available_iso,max_rows+1)).fetchall()
        if len(rows)>max_rows:
            raise ValueError("ETF replay exceeds configured capacity")
        quotes=[]; sessions={}
        for row in rows:
            x=json.loads(row["normalized_json"]); s=x["session"]
            q=ETFQuote(provider=x["provider"],feed_id=x["feed_id"],instrument=x["instrument"],
                source_timestamp=_dt(x["source_timestamp"]),received_at=_dt(x["received_at"]),
                bid=x["bid"],ask=x["ask"],currency=x["currency"],quote_unit=x["quote_unit"],
                adjustment_factor=x["adjustment_factor"],adjustment_evidence_ref=x["adjustment_evidence_ref"],
                rights_status=x["rights_status"],rights_evidence_ref=x["rights_evidence_ref"],\n                session_id=s["session_id"])
            session=ETFExchangeSession(s["session_id"],_dt(s["opens_at"]),_dt(s["closes_at"]),s["calendar_evidence_ref"])
            quotes.append(q); sessions[(session.session_id,session.opens_at,session.closes_at)]=session
        return tuple(quotes),tuple(sorted(sessions.values(),key=lambda v:v.opens_at))

    def load_futures(self, *, event_time: datetime, availability_time: datetime,
                     max_rows: int = 100_000) -> tuple[tuple[GoldFutureQuote, ...], tuple[GoldFutureContract, ...]]:
        event_iso, available_iso = _iso(event_time,"event_time"), _iso(availability_time,"availability_time")
        if availability_time < event_time:
            raise ValueError("availability_time cannot precede event_time")
        if isinstance(max_rows,bool) or not isinstance(max_rows,int) or max_rows < 1:
            raise ValueError("max_rows must be a positive integer")
        with self._connect() as db:
            rows = db.execute("""SELECT normalized_json FROM cross_market_instrument_events
                WHERE event_type='future' AND source_timestamp<=? AND received_at<=?
                ORDER BY provider,instrument,contract_month,source_timestamp,event_id LIMIT ?""",
                (event_iso,available_iso,max_rows+1)).fetchall()
        if len(rows)>max_rows:
            raise ValueError("futures replay exceeds configured capacity")
        quotes=[]; contracts={}
        for row in rows:
            x=json.loads(row["normalized_json"]); c=x["contract"]
            q=GoldFutureQuote(provider=x["provider"],instrument=x["instrument"],
                contract_month=x["contract_month"],source_timestamp=_dt(x["source_timestamp"]),
                received_at=_dt(x["received_at"]),bid=x["bid"],ask=x["ask"],
                currency=x["currency"],quote_unit=x["quote_unit"],
                rights_status=x["rights_status"],rights_evidence_ref=x["rights_evidence_ref"])
            contract=GoldFutureContract(instrument=x["instrument"],contract_month=x["contract_month"],
                last_trade_at=_dt(c["last_trade_at"]),
                first_notice_at=_dt(c["first_notice_at"]) if c["first_notice_at"] else None,
                currency=x["currency"],quote_unit=x["quote_unit"],tick_size=c["tick_size"],
                provider=x["provider"],metadata_evidence_ref=c["metadata_evidence_ref"])
            key=(contract.provider,contract.instrument,contract.contract_month)
            prior=contracts.get(key)
            if prior is not None and prior != contract:
                raise ValueError("futures contract metadata changed within replay window")
            contracts[key]=contract; quotes.append(q)
        return tuple(quotes),tuple(sorted(contracts.values(),key=lambda c:(c.last_trade_at,c.provider,c.instrument,c.contract_month)))

    def verify_event(self, event_id: int) -> bool:
        with self._connect() as db:
            row=db.execute("SELECT raw_payload,payload_sha256 FROM cross_market_instrument_events WHERE event_id=?",
                           (event_id,)).fetchone()
        if row is None: raise KeyError(f"cross-market event not found: {event_id}")
        return hashlib.sha256(bytes(row["raw_payload"])).hexdigest()==row["payload_sha256"]

    def purge_expired(self, *, as_of: datetime) -> tuple[int,...]:
        now=_iso(as_of,"as_of"); removed=[]
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows=db.execute("""SELECT event_id,payload_sha256,retention_expires_at
                FROM cross_market_instrument_events WHERE retention_expires_at IS NOT NULL
                AND retention_expires_at<=? ORDER BY event_id""",(now,)).fetchall()
            db.execute("UPDATE cross_market_purge_guard SET active=1 WHERE id=1")
            try:
                for row in rows:
                    db.execute("DELETE FROM cross_market_instrument_events WHERE event_id=?",(row["event_id"],))
                    db.execute("""INSERT INTO cross_market_purge_log
                        (event_id,purged_at,payload_sha256,retention_expires_at) VALUES(?,?,?,?)""",
                        (row["event_id"],now,row["payload_sha256"],row["retention_expires_at"]))
                    removed.append(int(row["event_id"]))
            finally:
                db.execute("UPDATE cross_market_purge_guard SET active=0 WHERE id=1")
        return tuple(removed)

    def integrity_check(self) -> tuple[str,...]:
        with self._connect() as db:
            return tuple(str(row[0]) for row in db.execute("PRAGMA integrity_check").fetchall())
