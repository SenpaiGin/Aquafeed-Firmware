"""Durable identities and event outbox; physical ambiguity survives restart."""

from __future__ import annotations
import json
import sqlite3
import uuid
from pathlib import Path


class Journal:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS events(
          sequence_id TEXT NOT NULL, event_sequence INTEGER NOT NULL,
          body TEXT NOT NULL, acknowledged INTEGER NOT NULL DEFAULT 0,
          PRIMARY KEY(sequence_id,event_sequence));
        CREATE TABLE IF NOT EXISTS operations(
          sequence_id TEXT PRIMARY KEY, identity TEXT NOT NULL, state TEXT NOT NULL,
          start_intent INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS occurrences(
          schedule_id TEXT NOT NULL, local_date TEXT NOT NULL, state TEXT NOT NULL,
          PRIMARY KEY(schedule_id,local_date));
        CREATE TABLE IF NOT EXISTS samples(
          boot_id TEXT NOT NULL, sequence INTEGER NOT NULL, body TEXT NOT NULL,
          acknowledged INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(boot_id,sequence));
        CREATE TABLE IF NOT EXISTS live_counter(id INTEGER PRIMARY KEY CHECK(id=1), value INTEGER NOT NULL);
        INSERT OR IGNORE INTO live_counter(id,value) VALUES(1,0);
        CREATE TABLE IF NOT EXISTS sync_requests(
          request_id TEXT PRIMARY KEY, body TEXT NOT NULL,
          acknowledged INTEGER NOT NULL DEFAULT 0);
        """)
        # Each process incarnation gets a fresh boot identity; sequence remains
        # per-device and monotonic across restarts.
        self.boot_id = str(uuid.uuid4())
        self.db.execute("INSERT OR IGNORE INTO meta(key,value) VALUES('live_sequence','0')")
        legacy = self.db.execute("SELECT value FROM meta WHERE key='live_sequence'").fetchone()
        if legacy:
            self.db.execute("UPDATE live_counter SET value=MAX(value,?) WHERE id=1", (int(legacy[0]),))
        self.recover_uncertain()

    def recover_uncertain(self) -> None:
        # Never resume work after restart. Anything that crossed durable start intent
        # is physically ambiguous and stays locked for maintenance.
        self.db.execute("UPDATE operations SET state='unknown' WHERE state IN ('accepted','running') AND start_intent=1")
        self.db.execute("UPDATE operations SET state='not_started' WHERE state='accepted' AND start_intent=0")

    def reserve(self, sequence_id: str, identity: dict) -> bool:
        try:
            self.db.execute("INSERT INTO operations(sequence_id,identity,state) VALUES(?,?,'accepted')",
                            (sequence_id, json.dumps(identity, sort_keys=True, allow_nan=False)))
            return True
        except sqlite3.IntegrityError:
            row = self.db.execute("SELECT identity FROM operations WHERE sequence_id=?", (sequence_id,)).fetchone()
            if row and row[0] != json.dumps(identity, sort_keys=True, allow_nan=False):
                raise ValueError("sequence identity reused with different content")
            return False

    def mark_start_intent(self, sequence_id: str) -> None:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute("SELECT state FROM operations WHERE sequence_id=?", (sequence_id,)).fetchone()
            active = self.db.execute("SELECT 1 FROM operations WHERE state IN ('accepted','running','unknown') LIMIT 1").fetchone()
            if not row or row[0] != "accepted" or active is None:
                raise RuntimeError("operation is not reserved")
            self.db.execute("UPDATE operations SET state='running',start_intent=1 WHERE sequence_id=?", (sequence_id,))
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def append_event(self, sequence_id: str, event_sequence: int, event: dict) -> None:
        self.db.execute("INSERT INTO events(sequence_id,event_sequence,body) VALUES(?,?,?)",
                        (sequence_id, event_sequence, json.dumps(event, sort_keys=True, allow_nan=False)))

    def live_sequence(self) -> int:
        self.db.execute("UPDATE live_counter SET value=value+1 WHERE id=1")
        row = self.db.execute("SELECT value FROM live_counter WHERE id=1").fetchone()
        value = int(row[0])
        return value

    def append_sample(self, sequence: int, sample: dict) -> None:
        self.db.execute("INSERT INTO samples(boot_id,sequence,body) VALUES(?,?,?)",
                        (self.boot_id, sequence, json.dumps(sample, sort_keys=True, allow_nan=False)))

    def pending_samples(self, limit: int = 100) -> list[dict]:
        rows = self.db.execute("SELECT boot_id,sequence,body FROM samples WHERE acknowledged=0 ORDER BY rowid LIMIT ?", (limit,))
        return [{**json.loads(r["body"]), "boot_id": r["boot_id"], "sequence": r["sequence"]} for r in rows]

    def acknowledge_samples(self, identities: list[dict]) -> None:
        for identity in identities:
            self.db.execute("UPDATE samples SET acknowledged=1 WHERE boot_id=? AND sequence=?",
                            (identity["boot_id"], identity["sequence"]))

    def acknowledge_events(self, identities: list[dict]) -> None:
        for identity in identities:
            self.db.execute("UPDATE events SET acknowledged=1 WHERE sequence_id=? AND event_sequence=?",
                            (identity["sequence_id"], identity["event_sequence"]))

    def pending_events(self, limit: int = 100) -> list[dict]:
        rows = self.db.execute("SELECT body FROM events WHERE acknowledged=0 ORDER BY rowid LIMIT ?", (limit,))
        return [json.loads(r[0]) for r in rows]

    def enqueue_sync(self, body: dict) -> None:
        self.db.execute("INSERT INTO sync_requests(request_id,body) VALUES(?,?)",
                        (body["request_id"], json.dumps(body, sort_keys=True, allow_nan=False)))

    def pending_sync(self) -> dict | None:
        row = self.db.execute("SELECT body FROM sync_requests WHERE acknowledged=0 ORDER BY rowid LIMIT 1").fetchone()
        return json.loads(row[0]) if row else None

    def complete_sync(self, request_id: str) -> None:
        self.db.execute("UPDATE sync_requests SET acknowledged=1 WHERE request_id=?", (request_id,))
