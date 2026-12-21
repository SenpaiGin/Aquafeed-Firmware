"""Durable identities and event outbox; physical ambiguity survives restart."""

from __future__ import annotations
import json
import fcntl
import os
import sqlite3
import uuid
from pathlib import Path


class Journal:
    def __init__(self, path: str):
        directory = Path(path).parent
        directory.mkdir(parents=True, exist_ok=True)
        self.lock_file = open(directory / "agent.lock", "a+", encoding="utf-8")
        os.chmod(directory / "agent.lock", 0o600)
        try:
            fcntl.flock(self.lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.lock_file.close()
            raise RuntimeError("another AquaFeedPro process owns this device journal") from None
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
        CREATE TABLE IF NOT EXISTS metrics(
          metric TEXT NOT NULL CHECK(metric IN ('do','feed')),
          boot_id TEXT NOT NULL, sequence INTEGER NOT NULL, body TEXT NOT NULL,
          acknowledged INTEGER NOT NULL DEFAULT 0,
          PRIMARY KEY(metric,boot_id,sequence));
        CREATE TABLE IF NOT EXISTS live_counter(id INTEGER PRIMARY KEY CHECK(id=1), value INTEGER NOT NULL);
        INSERT OR IGNORE INTO live_counter(id,value) VALUES(1,0);
        CREATE TABLE IF NOT EXISTS sync_requests(
          request_id TEXT PRIMARY KEY, body TEXT NOT NULL,
          acknowledged INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS configuration(
          id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL,
          state TEXT NOT NULL);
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
        # Never resume work after restart. A durable running event is conservatively
        # unknown; accepted steps without a running event are known not to have
        # energized outputs because the event is committed before GPIO starts.
        rows = self.db.execute(
            "SELECT sequence_id,identity,state,start_intent FROM operations "
            "WHERE state IN ('accepted','running')"
        ).fetchall()
        for operation in rows:
            sequence_id = operation["sequence_id"]
            identity = json.loads(operation["identity"])
            targets = identity.get("targets", [])
            existing = self.db.execute(
                "SELECT body FROM events WHERE sequence_id=? ORDER BY event_sequence",
                (sequence_id,),
            ).fetchall()
            by_step = {}
            for row in existing:
                event = json.loads(row["body"])
                by_step[event["step_index"]] = event

            new_events = []
            has_unknown = False
            all_complete = len(targets) > 0
            next_event_sequence = self.next_event_sequence(sequence_id)
            for step_index, target in enumerate(targets, start=1):
                previous = by_step.get(step_index)
                previous_status = previous.get("event_type") if previous else None
                if previous_status == "completed":
                    continue
                all_complete = False
                if previous_status in ("failed", "rejected", "expired", "unknown", "not_started", "skipped"):
                    has_unknown |= previous_status == "unknown"
                    continue
                was_running = previous_status == "running"
                event_type = "unknown" if was_running else "not_started"
                reason = "REBOOT_DURING_FEED" if was_running else "REBOOT_BEFORE_START"
                if was_running:
                    has_unknown = True
                event = {
                    "sequence_id": sequence_id,
                    "event_sequence": next_event_sequence,
                    "event_type": event_type,
                    "outcome_status": event_type,
                    "source": "manual",
                    "device_at": None,
                    "time_quality": "invalid",
                    "command_id": identity["command_id"],
                    "schedule_id": None,
                    "configuration_revision": None,
                    "occurrence_local_date": None,
                    "requested_dose": target["dose"],
                    "estimated_dispensed_g": None,
                    "measured_dispensed_g": None,
                    "measurement_quality": "unavailable",
                    "reason_code": reason,
                    "maintenance_resolution": None,
                    "lockout_cleared": False,
                    "nozzle_number": target["nozzle_number"],
                    "step_index": step_index,
                }
                new_events.append(event)
                next_event_sequence += 1

            for event in new_events:
                self.append_event(sequence_id, event["event_sequence"], event)
            terminal_state = "completed" if all_complete else "unknown" if has_unknown else "failed"
            self.db.execute(
                "UPDATE operations SET state=? WHERE sequence_id=?",
                (terminal_state, sequence_id),
            )

    def reserve(self, sequence_id: str, identity: dict) -> bool:
        encoded = json.dumps(identity, sort_keys=True, allow_nan=False)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute("SELECT identity FROM operations WHERE sequence_id=?", (sequence_id,)).fetchone()
            if row:
                if row[0] != encoded:
                    raise ValueError("sequence identity reused with different content")
                self.db.execute("COMMIT")
                return False
            for prior in self.db.execute("SELECT sequence_id,identity FROM operations"):
                prior_identity = json.loads(prior["identity"])
                same_command = identity.get("command_id") is not None and (
                    prior_identity.get("command_id") == identity.get("command_id")
                )
                same_key = identity.get("idempotency_key") is not None and (
                    prior_identity.get("idempotency_key") == identity.get("idempotency_key")
                )
                if same_command or same_key:
                    raise ValueError("command or idempotency identity was already used by another sequence")
            active = self.db.execute(
                "SELECT sequence_id FROM operations WHERE state IN ('accepted','running','unknown') LIMIT 1"
            ).fetchone()
            if active:
                raise RuntimeError("another feed sequence is active or requires maintenance")
            self.db.execute("INSERT INTO operations(sequence_id,identity,state) VALUES(?,?,'accepted')",
                            (sequence_id, encoded))
            self.db.execute("COMMIT")
            return True
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def operation_state(self, sequence_id: str) -> str | None:
        row = self.db.execute("SELECT state FROM operations WHERE sequence_id=?", (sequence_id,)).fetchone()
        return str(row[0]) if row else None

    def finish_operation(self, sequence_id: str, state: str) -> None:
        if state not in ("completed", "failed", "unknown", "rejected", "expired"):
            raise ValueError("invalid terminal operation state")
        self.db.execute("UPDATE operations SET state=? WHERE sequence_id=?", (state, sequence_id))

    def next_event_sequence(self, sequence_id: str) -> int:
        row = self.db.execute(
            "SELECT COALESCE(MAX(event_sequence),0)+1 FROM events WHERE sequence_id=?",
            (sequence_id,),
        ).fetchone()
        return int(row[0])

    def last_completed_event(self, nozzle_number: int) -> dict | None:
        rows = self.db.execute("SELECT body FROM events ORDER BY rowid DESC")
        for row in rows:
            event = json.loads(row[0])
            if event.get("nozzle_number") == nozzle_number and event.get("event_type") == "completed":
                return event
        return None

    def mark_start_intent(self, sequence_id: str) -> None:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute("SELECT state FROM operations WHERE sequence_id=?", (sequence_id,)).fetchone()
            active = self.db.execute("SELECT sequence_id FROM operations WHERE state IN ('accepted','running','unknown') LIMIT 1").fetchone()
            if not row or row[0] != "accepted" or not active or active[0] != sequence_id:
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

    def current_live_sequence(self) -> int:
        row = self.db.execute("SELECT value FROM live_counter WHERE id=1").fetchone()
        return int(row[0])

    def save_configuration(self, snapshot: dict, state: dict) -> None:
        self.db.execute(
            "INSERT INTO configuration(id,body,state) VALUES(1,?,?) "
            "ON CONFLICT(id) DO UPDATE SET body=excluded.body,state=excluded.state",
            (json.dumps(snapshot, sort_keys=True, allow_nan=False),
             json.dumps(state, sort_keys=True, allow_nan=False)))

    def load_configuration(self) -> tuple[dict | None, dict]:
        row = self.db.execute("SELECT body,state FROM configuration WHERE id=1").fetchone()
        if row is None:
            return None, {"applied_revision": None, "last_attempt_revision": None,
                          "last_attempt_status": None, "error_code": None}
        return json.loads(row["body"]), json.loads(row["state"])

    def get_meta(self, key: str) -> str | None:
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return str(row[0]) if row is not None else None

    def set_meta(self, key: str, value: str) -> None:
        self.db.execute("INSERT INTO meta(key,value) VALUES(?,?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def append_sample(self, sequence: int, sample: dict) -> None:
        self.db.execute("INSERT INTO samples(boot_id,sequence,body) VALUES(?,?,?)",
                        (self.boot_id, sequence, json.dumps(sample, sort_keys=True, allow_nan=False)))

    def append_metric(self, metric: str, sequence: int, body: dict) -> None:
        if metric not in ("do", "feed"):
            raise ValueError("metric must be do or feed")
        self.db.execute(
            "INSERT INTO metrics(metric,boot_id,sequence,body) VALUES(?,?,?,?)",
            (metric, self.boot_id, sequence, json.dumps(body, sort_keys=True, allow_nan=False)),
        )

    def pending_metrics(self, limit: int = 100) -> list[dict]:
        rows = self.db.execute(
            "SELECT metric,boot_id,sequence,body FROM metrics WHERE acknowledged=0 "
            "ORDER BY sequence, CASE metric WHEN 'do' THEN 0 ELSE 1 END LIMIT ?", (limit,))
        return [{**json.loads(row["body"]), "metric": row["metric"],
                 "boot_id": row["boot_id"], "sequence": row["sequence"]} for row in rows]

    def acknowledge_metrics(self, identities: list[dict]) -> None:
        for identity in identities:
            self.db.execute(
                "UPDATE metrics SET acknowledged=1 WHERE metric=? AND boot_id=? AND sequence=?",
                (identity["metric"], identity["boot_id"], identity["sequence"]))

    def latest_metric(self, metric: str) -> dict | None:
        row = self.db.execute(
            "SELECT metric,boot_id,sequence,body FROM metrics WHERE metric=? "
            "ORDER BY rowid DESC LIMIT 1", (metric,)).fetchone()
        if row is None:
            return None
        return {**json.loads(row["body"]), "metric": row["metric"],
                "boot_id": row["boot_id"], "sequence": row["sequence"]}

    def metric_sequence_pending(self, sequence: int) -> dict:
        result = {}
        for metric in ("do", "feed"):
            row = self.db.execute(
                "SELECT metric,boot_id,sequence,body FROM metrics "
                "WHERE metric=? AND boot_id=? AND sequence=? AND acknowledged=0",
                (metric, self.boot_id, sequence)).fetchone()
            if row is not None:
                result[metric] = {**json.loads(row["body"]), "metric": row["metric"],
                                  "boot_id": row["boot_id"], "sequence": row["sequence"]}
        return result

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

    def close(self) -> None:
        try:
            self.db.close()
        finally:
            try:
                fcntl.flock(self.lock_file.fileno(), fcntl.LOCK_UN)
            finally:
                self.lock_file.close()
