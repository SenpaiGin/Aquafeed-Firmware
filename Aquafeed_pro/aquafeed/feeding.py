"""Admission and durable execution for authenticated manual feed commands."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import time
import uuid
from .hardware import FeedStartExpired


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("command timestamp must include a timezone")
    return parsed.astimezone(timezone.utc)


def _append_event(journal, command: dict, target: dict, step_index: int,
                  event_type: str, quality: str, measured: float | None = None,
                  reason: str | None = None, time_quality: str = "invalid") -> None:
    device_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    if time_quality == "invalid":
        device_at = None
    event = {
        "event_sequence": journal.next_event_sequence(command["sequence_id"]),
        "event_type": event_type,
        "outcome_status": event_type,
        "source": "manual",
        "device_at": device_at,
        "time_quality": time_quality,
        "command_id": command["command_id"],
        "schedule_id": None,
        "configuration_revision": None,
        "occurrence_local_date": None,
        "requested_dose": target["dose"],
        "estimated_dispensed_g": None,
        "measured_dispensed_g": measured,
        "measurement_quality": quality,
        "reason_code": reason,
        "maintenance_resolution": None,
        "lockout_cleared": False,
        "sequence_id": command["sequence_id"],
        "nozzle_number": target["nozzle_number"],
        "step_index": step_index,
    }
    journal.append_event(command["sequence_id"], event["event_sequence"], event)


def _validate_targets(command: dict, config: dict, journal=None) -> None:
    targets = command.get("targets")
    if not isinstance(targets, list) or not 1 <= len(targets) <= 2:
        raise ValueError("command must contain one or two targets")
    nozzles = [item.get("nozzle_number") for item in targets if isinstance(item, dict)]
    if len(nozzles) != len(targets) or nozzles not in ([1], [2], [1, 2]):
        raise ValueError("command targets must select one nozzle or nozzle 1 then nozzle 2")
    profile = config.get("physical_profile")
    if not isinstance(profile, dict) or profile.get("approved_by_owner") is not True:
        raise ValueError("owner-approved physical profile is missing")
    if command.get("capabilities_revision") != config.get("capabilities_revision"):
        raise ValueError("command capability revision does not match the installed profile")
    modes = config.get("dispersion", {}).get("mode_by_nozzle", {})
    for item in targets:
        dose = item.get("dose")
        if not isinstance(dose, dict) or dose.get("mode") != "grams":
            raise ValueError("only calibrated gram doses are enabled")
        amount = dose.get("amount_g")
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or amount <= 0:
            raise ValueError("command dose must be finite and positive")
        nozzle = str(item["nozzle_number"])
        caps = profile.get("nozzles", {}).get(nozzle, {})
        if not isinstance(caps, dict) or caps.get("enabled") is not True or "grams" not in caps.get("dose_modes", []):
            raise ValueError(f"nozzle {nozzle} gram feeding is not approved")
        if modes.get(nozzle) not in ("direct_drop", "scatter"):
            raise ValueError(f"nozzle {nozzle} dispersion mode is not configured locally")
        minimum, maximum, step = caps.get("min_dose_g"), caps.get("max_dose_g"), caps.get("dose_step_g")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0
               for v in (minimum, maximum, step)):
            raise ValueError(f"nozzle {nozzle} dose limits are not commissioned")
        max_ms = caps.get("max_actuation_ms")
        if type(max_ms) is not int or max_ms <= 0:
            raise ValueError(f"nozzle {nozzle} maximum actuation time is not approved")
        cooldown_ms = caps.get("minimum_cooldown_ms")
        if type(cooldown_ms) is not int or cooldown_ms < 0:
            raise ValueError(f"nozzle {nozzle} minimum cooldown is not approved")
        if caps.get("measured_dispensed_g") is not True:
            raise ValueError(f"nozzle {nozzle} measured-dispense capability is not validated")
        local_max = config.get("dispersion", {}).get("maximum_actuation_seconds", {}).get(nozzle)
        if (isinstance(local_max, bool) or not isinstance(local_max, (int, float))
                or not math.isfinite(local_max) or local_max <= 0 or local_max * 1000 > max_ms):
            raise ValueError(f"nozzle {nozzle} local actuation limit exceeds or omits the approved profile")
        if amount < minimum or amount > maximum:
            raise ValueError(f"nozzle {nozzle} dose is outside its approved range")
        steps = (float(amount) - float(minimum)) / float(step)
        if not math.isclose(steps, round(steps), rel_tol=0, abs_tol=1e-7):
            raise ValueError(f"nozzle {nozzle} dose does not match the approved increment")
        last = journal.last_completed_event(int(nozzle)) if journal else None
        if last:
            if last.get("device_at") is None:
                raise ValueError(f"nozzle {nozzle} cooldown cannot be evaluated without a trusted prior completion time")
            elapsed_ms = (datetime.now(timezone.utc) - _utc(last["device_at"])).total_seconds() * 1000
            if elapsed_ms < cooldown_ms:
                raise ValueError(f"nozzle {nozzle} is still within its approved cooldown")
    if nozzles == [1, 2]:
        grace = command.get("scheduler_wake_grace_ms")
        if type(grace) is not int or grace < 0:
            raise ValueError("Both requires a valid nozzle-2 start grace")


def process_manual_command(command: dict, _sync_request_id: str, config: dict,
                           journal, actuators, sensors) -> bool:
    """Persist and execute a new manual sequence once; return true when it made a durable decision."""
    if not isinstance(command, dict) or command.get("command_type") != "feed":
        return False
    for key in ("command_id", "sequence_id", "device_id", "request_id", "idempotency_key"):
        uuid.UUID(str(command.get(key, "")))
    # The sync response request_id correlates this HTTP exchange. The command's
    # request_id is the separate app-to-backend request that created the command.
    if command["device_id"] != config.get("device_id"):
        raise ValueError("command device identity does not match this feeder")
    if command.get("status") not in ("queued", "accepted"):
        raise ValueError("command is not in an executable state")
    if command.get("safety_lockout") is True:
        raise ValueError("cloud reports an unresolved safety lockout")

    targets = command.get("targets")
    if not isinstance(targets, list) or not 1 <= len(targets) <= 2:
        raise ValueError("command must contain one or two targets")
    nozzles = [item.get("nozzle_number") for item in targets if isinstance(item, dict)]
    if len(nozzles) != len(targets) or nozzles not in ([1], [2], [1, 2]):
        raise ValueError("command target order is invalid")
    identity = {key: command[key] for key in (
        "command_id", "sequence_id", "device_id", "request_id", "idempotency_key",
        "targets", "capabilities_revision", "created_at", "start_before")}
    identity["scheduler_wake_grace_ms"] = command.get("scheduler_wake_grace_ms")
    if not journal.reserve(command["sequence_id"], identity):
        # Replayed delivery returns existing evidence through the normal outbox and
        # must never energize a second time.
        return False

    clock = config.get("clock", {})
    time_quality = clock.get("quality", "invalid")
    if time_quality not in ("synced", "rtc", "uncertain"):
        time_quality = "invalid"
    uncertainty = clock.get("uncertainty_ms")
    max_uncertainty = (config.get("physical_profile") or {}).get("max_clock_uncertainty_ms")
    if (type(uncertainty) is not int or uncertainty < 0 or type(max_uncertainty) is not int
            or max_uncertainty < 0 or uncertainty > max_uncertainty):
        time_quality = "invalid"

    try:
        _validate_targets(command, config, journal)
        now = datetime.now(timezone.utc)
        if time_quality == "invalid":
            raise ValueError("trusted device time is unavailable")
        start_before = _utc(command["start_before"])
        if now >= start_before:
            _append_event(journal, command, targets[0], 1, "expired", "unavailable",
                          reason="START_DEADLINE_PASSED", time_quality=time_quality)
            for index, target in enumerate(targets[1:], start=2):
                _append_event(journal, command, target, index, "not_started", "unavailable",
                              reason="PRIOR_STEP_EXPIRED", time_quality=time_quality)
            journal.finish_operation(command["sequence_id"], "expired")
            return True
        first_step_deadline = time.monotonic() + (start_before - now).total_seconds()
        if not actuators.enabled:
            raise ValueError("actuator GPIO is disabled by the local commissioning profile")
        if sensors.load_cell is None or sensors.load_cell.calibration is None:
            raise ValueError("calibrated load cell is unavailable")
        dispersion = config.get("dispersion", {})
        total = sum(float(target["dose"]["amount_g"]) for target in targets)
        available = actuators._settled_weight(sensors.load_cell, dispersion)
        if available < total:
            raise ValueError("measured hopper stock is below the total requested dose")
    except Exception as exc:
        for index, target in enumerate(targets, start=1):
            _append_event(journal, command, target, index, "rejected", "error",
                          reason="LOCAL_ADMISSION_REJECTED", time_quality=time_quality)
        journal.finish_operation(command["sequence_id"], "rejected")
        print(f"AquaFeedPro: feed command rejected ({type(exc).__name__}): {exc}")
        return True

    for index, target in enumerate(targets, start=1):
        _append_event(journal, command, target, index, "accepted", "unavailable", time_quality=time_quality)

    outcome = "completed"
    second_step_deadline = None
    for index, target in enumerate(targets, start=1):
        step_deadline = first_step_deadline if index == 1 else second_step_deadline
        if index == 2 and (step_deadline is None or time.monotonic() >= step_deadline):
            _append_event(journal, command, target, index, "not_started", "unavailable",
                          reason="NOZZLE_2_START_GRACE_EXPIRED", time_quality=time_quality)
            outcome = "failed"
            break
        start_committed = False

        def mark_start() -> None:
            nonlocal start_committed
            if index == 1:
                journal.mark_start_intent(command["sequence_id"])
            _append_event(journal, command, target, index, "running", "unavailable",
                          time_quality=time_quality)
            start_committed = True

        try:
            result = actuators.execute([target], sensors.load_cell, step_deadline, mark_start)[0]
            _append_event(journal, command, target, index, "completed", "valid",
                          measured=result["measured_dispensed_g"], time_quality=time_quality)
            if index == 1 and len(targets) == 2:
                second_step_deadline = time.monotonic() + command["scheduler_wake_grace_ms"] / 1000.0
        except FeedStartExpired:
            _append_event(journal, command, target, index,
                          "expired" if index == 1 else "not_started", "unavailable",
                          reason="FEED_START_DEADLINE_EXPIRED", time_quality=time_quality)
            for later_index, later in enumerate(targets[index:], start=index + 1):
                _append_event(journal, command, later, later_index, "not_started", "unavailable",
                              reason="PRIOR_STEP_NOT_STARTED", time_quality=time_quality)
            journal.finish_operation(command["sequence_id"], "expired" if index == 1 else "failed")
            return True
        except Exception as exc:
            # A failure after durable start intent is physically ambiguous. Before
            # that point, the step is known not to have energized an actuator.
            started = start_committed
            terminal_event = "unknown" if started else ("rejected" if index == 1 else "not_started")
            _append_event(journal, command, target, index, terminal_event,
                          "error" if started or index == 1 else "unavailable",
                          reason="ACTUATION_OUTCOME_UNKNOWN" if started else "LOCAL_PRESTART_FAILURE",
                          time_quality=time_quality)
            for later_index, later in enumerate(targets[index:], start=index + 1):
                _append_event(journal, command, later, later_index, "not_started", "unavailable",
                              reason="PRIOR_STEP_OUTCOME_UNKNOWN" if started else "PRIOR_STEP_NOT_STARTED",
                              time_quality=time_quality)
            journal.finish_operation(command["sequence_id"], "unknown" if started else "failed")
            print(f"AquaFeedPro: feed sequence stopped ({type(exc).__name__}); no retry will be attempted")
            return True

    journal.finish_operation(command["sequence_id"], outcome)
    return True
