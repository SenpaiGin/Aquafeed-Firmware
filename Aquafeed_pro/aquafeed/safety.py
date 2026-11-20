"""Fail-closed commissioning gates shared by startup and command admission."""

from __future__ import annotations

import json
import math
from pathlib import Path
import uuid


class SafetyError(RuntimeError):
    pass


def validate_commissioning(config: dict) -> None:
    if config.get("protocol_major") != 2:
        raise SafetyError("only protocol major 2 is supported")
    try:
        uuid.UUID(str(config.get("device_id", "")))
    except (ValueError, TypeError, AttributeError):
        raise SafetyError("physical device UUID is not configured")
    if config.get("commissioned") is not True:
        raise SafetyError("physical commissioning is incomplete")
    profile = config.get("physical_profile")
    if not isinstance(profile, dict) or profile.get("approved_by_owner") is not True:
        raise SafetyError("owner-approved physical capability profile is missing")
    revision = config.get("capabilities_revision")
    if type(revision) is not int or revision < 1:
        raise SafetyError("owner-approved capabilities revision is missing")
    calibration_path = config.get("calibration_file")
    if not calibration_path:
        raise SafetyError("load-cell calibration is not configured")
    try:
        calibration = json.loads(Path(calibration_path).read_text(encoding="utf-8"))
        zero = float(calibration["zero_raw"])
        scale = float(calibration["counts_per_gram"])
        revision = calibration["revision"]
        if not math.isfinite(zero) or not math.isfinite(scale) or scale == 0 or type(revision) is not int or revision < 1:
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        raise SafetyError("load-cell calibration file is missing or invalid") from None
    tolerance = config.get("load_cell_stability_tolerance_g")
    if not isinstance(tolerance, (int, float)) or isinstance(tolerance, bool) or not math.isfinite(tolerance) or tolerance <= 0:
        raise SafetyError("load-cell stability tolerance is not commissioned")
    required = ("independent_cutoff_verified", "position_feedback_verified", "stop_behavior_verified")
    missing = [key for key in required if profile.get(key) is not True]
    if missing:
        raise SafetyError("physical safety evidence is missing: " + ", ".join(missing))


def actuator_permission(config: dict) -> bool:
    try:
        validate_commissioning(config)
    except SafetyError:
        return False
    return config.get("gpio_enabled") is True
