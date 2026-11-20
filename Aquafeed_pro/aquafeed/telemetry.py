"""Build and synchronize immutable v2 telemetry records."""

from __future__ import annotations

from datetime import datetime, timezone
import math
import uuid


def sample_payload(config: dict, journal, feed, do_reading, calibration_revision: int | None) -> tuple[int, dict]:
    sequence = journal.live_sequence()
    clock = config.get("clock", {})
    quality = clock.get("quality", "invalid")
    if quality not in ("synced", "rtc", "uncertain", "invalid"):
        quality = "invalid"
    uncertainty = clock.get("uncertainty_ms")
    if quality != "invalid" and (type(uncertainty) is not int or uncertainty < 0):
        quality = "invalid"
    measured_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z") if quality != "invalid" else None

    capacity = config.get("feed_capacity_g")
    capacity_valid = isinstance(capacity, (int, float)) and not isinstance(capacity, bool) and math.isfinite(capacity) and capacity > 0
    feed_valid = feed.quality == "valid" and feed.value is not None and math.isfinite(feed.value) and capacity_valid
    feed_percent = None
    if feed_valid:
        feed_percent = min(100.0, max(0.0, float(feed.value) * 100.0 / float(capacity)))
    # Calibration identity comes from the loaded calibration file, never a guessed value.
    calibration_revision = calibration_revision if feed_valid else None
    do_valid = do_reading.quality == "valid" and do_reading.value is not None and math.isfinite(do_reading.value)
    sample = {
        "measured_at": measured_at,
        "time_quality": quality,
        "do_mg_l": float(do_reading.value) if do_valid else None,
        "do_quality": "valid" if do_valid else do_reading.quality if do_reading.quality in ("unavailable", "uncalibrated", "error") else "error",
        "feed_remaining_g": max(0.0, float(feed.value)) if feed_valid else None,
        "feed_percent": feed_percent,
        "feed_quality": "valid" if feed_valid else feed.quality if feed.quality in ("unavailable", "uncalibrated", "error") else "unavailable",
        "calibration_revision": calibration_revision,
    }
    if sample["calibration_revision"] is not None and (type(sample["calibration_revision"]) is not int or sample["calibration_revision"] < 1):
        sample["calibration_revision"] = None
    sample["sequence"] = sequence
    journal.append_sample(sequence, sample)
    return sequence, sample


def sync_payload(config: dict, journal, latest: dict) -> dict:
    revision = config.get("capabilities_revision")
    if type(revision) is not int or revision < 1:
        raise ValueError("capabilities_revision must be an owner-approved positive integer")
    pending = journal.pending_samples(100)
    current_key = (journal.boot_id, latest["sequence"])
    backlog = [record for record in pending if (record["boot_id"], record["sequence"]) != current_key][:99]
    uncertainty = config.get("clock", {}).get("uncertainty_ms")
    if latest["time_quality"] == "invalid":
        uncertainty = None
    elif type(uncertainty) is not int or uncertainty < 0:
        raise ValueError("non-invalid clock quality requires a measured uncertainty_ms")
    return {
        "protocol_major": 2,
        "request_id": str(uuid.uuid4()),
        "boot_id": journal.boot_id,
        "live_sequence": latest["sequence"],
        "firmware_version": str(config.get("firmware_version", "0.1.0")),
        "capabilities_revision": revision,
        "clock": {"quality": latest["time_quality"], "uncertainty_ms": uncertainty},
        "actuator": {"state": "idle", "active_sequence_id": None, "fault_code": None},
        "configuration": {"applied_revision": None, "last_attempt_revision": None,
                           "last_attempt_status": None, "error_code": None},
        "latest_sample": latest,
        "backlog_samples": backlog,
        "events": journal.pending_events(100),
    }


def apply_acknowledgements(journal, response: dict, sent: dict) -> None:
    if response.get("protocol_major") != 2 or response.get("request_id") != sent["request_id"]:
        raise ValueError("device API response protocol or request ID does not match")
    sample_ids = {(sent["boot_id"], sent["live_sequence"])}
    sample_ids.update((entry["boot_id"], entry["sequence"]) for entry in sent["backlog_samples"])
    acknowledgements = response.get("acknowledged_samples")
    if not isinstance(acknowledgements, list):
        raise ValueError("device API response omitted sample acknowledgements")
    accepted_samples = []
    for item in acknowledgements:
        identity = (item.get("boot_id"), item.get("sequence"))
        if identity not in sample_ids:
            raise ValueError("device API acknowledged a sample that was not sent")
        accepted_samples.append({"boot_id": identity[0], "sequence": identity[1]})
    event_ids = {(e["sequence_id"], e["event_sequence"]) for e in sent["events"]}
    event_acks = response.get("acknowledged_events")
    if not isinstance(event_acks, list):
        raise ValueError("device API response omitted event acknowledgements")
    accepted_events = []
    for item in event_acks:
        identity = (item.get("sequence_id"), item.get("event_sequence"))
        if identity not in event_ids:
            raise ValueError("device API acknowledged an event that was not sent")
        accepted_events.append({"sequence_id": identity[0], "event_sequence": identity[1]})
    journal.acknowledge_samples(accepted_samples)
    journal.acknowledge_events(accepted_events)
