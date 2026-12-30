"""Build and synchronize immutable v2 telemetry records."""

from __future__ import annotations

from datetime import datetime, timezone
import math
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


VALID_OXYGEN_INTERVALS = (15, 30, 60, 3600, 7200, 14400, 28800)


def sample_payload(config: dict, journal, feed, do_reading, calibration_revision: int | None,
                   sequence: int | None = None) -> tuple[int, dict]:
    sequence = journal.live_sequence() if sequence is None else sequence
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
    revision_valid = type(calibration_revision) is int and calibration_revision > 0
    feed_numeric = (feed.value is not None and not isinstance(feed.value, bool)
                    and isinstance(feed.value, (int, float)) and math.isfinite(feed.value))
    # Capacity is a physical bound, not a display range. A value outside it
    # indicates a bad calibration, tare, or configured capacity and must never
    # be silently converted into a plausible 0–100% reading.
    feed_in_range = (feed_numeric and capacity_valid
                     and 0 <= float(feed.value) <= float(capacity))
    feed_valid = (feed.quality == "valid" and feed_in_range and revision_valid)
    feed_percent = None
    if feed_valid:
        feed_percent = float(feed.value) * 100.0 / float(capacity)
    # Calibration identity comes from the loaded calibration file, never a guessed value.
    calibration_revision = calibration_revision if feed_valid else None
    do_valid = (do_reading.quality == "valid" and do_reading.value is not None
                and not isinstance(do_reading.value, bool) and isinstance(do_reading.value, (int, float))
                and math.isfinite(do_reading.value) and do_reading.value >= 0)
    sample = {
        "measured_at": measured_at,
        "time_quality": quality,
        "do_mg_l": float(do_reading.value) if do_valid else None,
        "do_quality": "valid" if do_valid else do_reading.quality if do_reading.quality in ("unavailable", "uncalibrated", "error") else "error",
        "feed_remaining_g": max(0.0, float(feed.value)) if feed_valid else None,
        "feed_percent": feed_percent,
        "feed_quality": (
            "valid" if feed_valid
            else "error" if (feed.quality == "valid" and
                              (not feed_numeric or (capacity_valid and
                               not 0 <= float(feed.value) <= float(capacity))))
            else "uncalibrated" if feed.quality == "valid"
            else feed.quality if feed.quality in ("unavailable", "uncalibrated", "error")
            else "unavailable"
        ),
        "calibration_revision": calibration_revision,
    }
    if sample["calibration_revision"] is not None and (type(sample["calibration_revision"]) is not int or sample["calibration_revision"] < 1):
        sample["calibration_revision"] = None
    sample["sequence"] = sequence
    journal.append_sample(sequence, sample)
    return sequence, sample


def metric_observation(config: dict, journal, metric: str, reading, sequence: int,
                       calibration_revision: int | None = None) -> dict:
    """Persist one immutable 2.8 independent metric observation."""
    clock = config.get("clock", {})
    time_quality = clock.get("quality", "invalid")
    uncertainty = clock.get("uncertainty_ms")
    if time_quality not in ("synced", "rtc", "uncertain") or type(uncertainty) is not int or uncertainty < 0:
        time_quality = "invalid"
    captured = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    # Do not label wall time trustworthy unless the configured clock source is.
    measured_at = captured if time_quality != "invalid" else None
    captured_at = captured if time_quality != "invalid" else None
    value = reading.value
    quality = reading.quality if reading.quality in ("valid", "unavailable", "uncalibrated", "error") else "error"
    if quality == "valid" and (value is None or isinstance(value, bool)
                                or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0):
        quality, value = "error", None
    body = {
        "measured_at": measured_at,
        "captured_at": captured_at,
        "time_quality": time_quality,
        "quality": quality,
        "do_mg_l": None,
        "feed_remaining_g": None,
        "feed_percent": None,
        "calibration_revision": None,
    }
    if metric == "do":
        body["do_mg_l"] = float(value) if quality == "valid" else None
    elif metric == "feed":
        capacity = config.get("feed_capacity_g")
        capacity_ok = (isinstance(capacity, (int, float)) and not isinstance(capacity, bool)
                       and math.isfinite(capacity) and capacity > 0)
        revision_ok = type(calibration_revision) is int and calibration_revision > 0
        value_in_range = capacity_ok and 0 <= float(value) <= float(capacity) if quality == "valid" else False
        if quality == "valid" and value_in_range and revision_ok:
            body["feed_remaining_g"] = float(value)
            body["feed_percent"] = float(value) * 100.0 / float(capacity)
            body["calibration_revision"] = calibration_revision
        else:
            body["quality"] = ("error" if quality == "valid" and capacity_ok and not value_in_range
                               else "uncalibrated" if quality == "valid" else quality)
    else:
        raise ValueError("metric must be do or feed")
    journal.append_metric(metric, sequence, body)
    return {**body, "metric": metric, "boot_id": journal.boot_id, "sequence": sequence}


def metric_sync_payload(config: dict, journal, current: dict[str, dict]) -> dict:
    revision = config.get("capabilities_revision")
    if type(revision) is not int or revision < 1:
        raise ValueError("capabilities_revision must be an owner-approved positive integer")
    _config_snapshot, config_state = journal.load_configuration()
    oxygen_interval = config_state.get("oxygen_report_interval_seconds")
    if oxygen_interval is not None and (type(oxygen_interval) is not int or oxygen_interval not in VALID_OXYGEN_INTERVALS):
        raise ValueError("oxygen_report_interval_seconds is not supported by contract 2.8")
    live = {metric: current.get(metric) for metric in ("do", "feed")}
    live_ids = {(entry["metric"], entry["boot_id"], entry["sequence"])
                for entry in live.values() if entry is not None}
    backlog = []
    for entry in journal.pending_metrics(100):
        identity = (entry["metric"], entry["boot_id"], entry["sequence"])
        if identity in live_ids:
            continue
        if len(backlog) + len(live_ids) >= 100:
            break
        backlog.append(entry)
    clock = config.get("clock", {})
    clock_quality = clock.get("quality", "invalid")
    clock_uncertainty = clock.get("uncertainty_ms")
    if (clock_quality not in ("synced", "rtc", "uncertain")
            or type(clock_uncertainty) is not int or clock_uncertainty < 0):
        clock_quality, clock_uncertainty = "invalid", None
    request = {
        "protocol_major": 2,
        "request_id": str(uuid.uuid4()),
        "boot_id": journal.boot_id,
        "live_sequence": max((entry["sequence"] for entry in live.values() if entry is not None), default=journal.current_live_sequence()),
        "firmware_version": str(config.get("firmware_version", "0.1.0")),
        "capabilities_revision": revision,
        "clock": {"quality": clock_quality, "uncertainty_ms": clock_uncertainty},
        "actuator": {"state": "idle", "fault_code": None, "active_sequence_id": None},
        "configuration": {
            "applied_revision": config_state.get("applied_revision"),
            "last_attempt_revision": config_state.get("last_attempt_revision"),
            "last_attempt_status": config_state.get("last_attempt_status"),
            "error_code": config_state.get("error_code"),
            "oxygen_report_interval_seconds": oxygen_interval,
        },
        "latest_sample": None,
        "backlog_samples": [],
        "events": journal.pending_events(100),
        "metric_telemetry": {"live": live, "backlog": backlog},
    }
    encoded = json.dumps(request, separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(encoded) > 262144:
        raise ValueError("sync payload exceeds the contract's 262144-byte limit")
    return request


def apply_desired_configuration(journal, snapshot: dict) -> bool:
    """Persist only snapshots whose behavior this prototype can actually apply.

    Local schedules are deliberately rejected until trusted-time scheduling and
    restart recovery are implemented. A rejected snapshot never replaces the
    last applied configuration.
    """
    if not isinstance(snapshot, dict):
        raise ValueError("desired configuration is not an object")
    required = {"revision", "based_on_revision", "timezone", "monitoring_limits",
                "low_feed_threshold_pct", "schedules"}
    if not required.issubset(snapshot):
        raise ValueError("desired configuration is missing required contract fields")
    snapshot = dict(snapshot)
    snapshot.setdefault("oxygen_report_interval_seconds", None)
    revision, based_on = snapshot.get("revision"), snapshot.get("based_on_revision")
    if (type(revision) is not int or not 1 <= revision <= 9007199254740991
            or type(based_on) is not int or not 0 <= based_on <= 9007199254740991):
        raise ValueError("desired configuration revision fields are invalid")
    prior, state = journal.load_configuration()
    applied = state.get("applied_revision")
    if (type(revision) is int and revision == applied and prior == snapshot):
        return True
    status = "rejected"
    error_code = "VALIDATION_FAILED"
    # Keep the validation explicit; avoid Python's mixed and/or precedence traps.
    threshold = snapshot.get("low_feed_threshold_pct")
    limits = snapshot.get("monitoring_limits")
    interval = snapshot.get("oxygen_report_interval_seconds")
    try:
        ZoneInfo(snapshot.get("timezone", ""))
        timezone_valid = True
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        timezone_valid = False
    numbers_valid = (threshold is None or (isinstance(threshold, (int, float)) and not isinstance(threshold, bool)
                                            and math.isfinite(threshold) and 0 <= threshold <= 100))
    limits_valid = (isinstance(limits, dict) and set(limits) == {"do_low_mg_l", "do_high_mg_l"}
                    and all(v is None or (isinstance(v, (int, float)) and not isinstance(v, bool)
                                          and math.isfinite(v) and v >= 0) for v in limits.values()))
    if limits_valid and limits["do_low_mg_l"] is not None and limits["do_high_mg_l"] is not None:
        limits_valid = limits["do_low_mg_l"] <= limits["do_high_mg_l"]
    interval_valid = interval is None or (type(interval) is int and interval in VALID_OXYGEN_INTERVALS)
    base_valid = (type(revision) is int and revision > 0 and type(based_on) is int and based_on >= 0
                  and based_on == (applied or 0) and isinstance(snapshot.get("schedules"), list)
                  and timezone_valid and numbers_valid and limits_valid and interval_valid)
    if base_valid and not snapshot["schedules"]:
        status, error_code = "applied", None
        state = {"applied_revision": revision, "last_attempt_revision": revision,
                 "last_attempt_status": "applied", "error_code": None,
                 "oxygen_report_interval_seconds": interval}
        journal.save_configuration(snapshot, state)
        return True
    if based_on != (applied or 0):
        error_code = "CONFIG_CONFLICT"
    if base_valid and snapshot["schedules"]:
        # There is no safe local scheduler/recovery path yet.
        error_code = "VALIDATION_FAILED"
    state = {"applied_revision": applied, "last_attempt_revision": revision,
             "last_attempt_status": status, "error_code": error_code,
             "oxygen_report_interval_seconds": (prior or {}).get("oxygen_report_interval_seconds")}
    journal.save_configuration(prior or {}, state)
    return False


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
    _snapshot, config_state = journal.load_configuration()
    request = {
        "protocol_major": 2,
        "request_id": str(uuid.uuid4()),
        "boot_id": journal.boot_id,
        "live_sequence": latest["sequence"],
        "firmware_version": str(config.get("firmware_version", "0.1.0")),
        "capabilities_revision": revision,
        "clock": {"quality": latest["time_quality"], "uncertainty_ms": uncertainty},
        "actuator": {"state": "idle", "active_sequence_id": None, "fault_code": None},
        "configuration": {"applied_revision": config_state.get("applied_revision"),
                           "last_attempt_revision": config_state.get("last_attempt_revision"),
                           "last_attempt_status": config_state.get("last_attempt_status"),
                           "error_code": config_state.get("error_code")},
        "latest_sample": latest,
        "backlog_samples": backlog,
        "events": journal.pending_events(100),
    }
    if len(json.dumps(request, separators=(",", ":"), allow_nan=False).encode("utf-8")) > 262144:
        raise ValueError("sync payload exceeds the contract's 262144-byte limit")
    return request


def apply_acknowledgements(journal, response: dict, sent: dict) -> None:
    if response.get("protocol_major") != 2 or response.get("request_id") != sent["request_id"]:
        raise ValueError("device API response protocol or request ID does not match")
    try:
        server_time = datetime.fromisoformat(str(response.get("server_time", "")).replace("Z", "+00:00"))
        if server_time.tzinfo is None:
            raise ValueError
    except ValueError:
        raise ValueError("device API response server_time is missing or invalid") from None
    if ("desired_configuration" not in response or "command" not in response
            or type(response.get("next_sync_after_ms")) is not int
            or response["next_sync_after_ms"] <= 0):
        raise ValueError("device API response is missing required response fields")
    accepted_samples = []
    accepted_metrics = []
    if "metric_telemetry" in sent:
        if response.get("acknowledged_samples") != []:
            raise ValueError("metric-mode response must contain an empty acknowledged_samples array")
        metric_ids = set()
        telemetry = sent["metric_telemetry"]
        for entry in list(telemetry["live"].values()) + telemetry["backlog"]:
            if entry is not None:
                metric_ids.add((entry["metric"], entry["boot_id"], entry["sequence"]))
        acknowledgements = response.get("acknowledged_metrics")
        if not isinstance(acknowledgements, list):
            raise ValueError("device API response omitted metric acknowledgements")
        seen_metrics = set()
        for item in acknowledgements:
            if not isinstance(item, dict):
                raise ValueError("metric acknowledgement is malformed")
            identity = (item.get("metric"), item.get("boot_id"), item.get("sequence"))
            if identity not in metric_ids or identity in seen_metrics:
                raise ValueError("device API acknowledged an unknown or duplicate metric")
            seen_metrics.add(identity)
            accepted_metrics.append({"metric": identity[0], "boot_id": identity[1], "sequence": identity[2]})
    else:
        sample_ids = {(sent["boot_id"], sent["live_sequence"])}
        sample_ids.update((entry["boot_id"], entry["sequence"]) for entry in sent["backlog_samples"])
        acknowledgements = response.get("acknowledged_samples")
        if not isinstance(acknowledgements, list):
            raise ValueError("device API response omitted sample acknowledgements")
        seen_samples = set()
        for item in acknowledgements:
            identity = (item.get("boot_id"), item.get("sequence"))
            if identity not in sample_ids or identity in seen_samples:
                raise ValueError("device API acknowledged an unknown or duplicate sample")
            seen_samples.add(identity)
            accepted_samples.append({"boot_id": identity[0], "sequence": identity[1]})
    event_ids = {(e["sequence_id"], e["event_sequence"]) for e in sent["events"]}
    event_acks = response.get("acknowledged_events")
    if not isinstance(event_acks, list):
        raise ValueError("device API response omitted event acknowledgements")
    accepted_events = []
    seen_events = set()
    for item in event_acks:
        identity = (item.get("sequence_id"), item.get("event_sequence"))
        if identity not in event_ids or identity in seen_events:
            raise ValueError("device API acknowledged an unknown or duplicate event")
        seen_events.add(identity)
        accepted_events.append({"sequence_id": identity[0], "event_sequence": identity[1]})
    journal.acknowledge_samples(accepted_samples)
    journal.acknowledge_metrics(accepted_metrics)
    journal.acknowledge_events(accepted_events)
