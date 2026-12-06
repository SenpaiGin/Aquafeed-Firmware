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
    required = ("independent_cutoff_verified", "stop_behavior_verified")
    missing = [key for key in required if profile.get(key) is not True]
    if missing:
        raise SafetyError("physical safety evidence is missing: " + ", ".join(missing))

    dispersion = config.get("dispersion")
    if not isinstance(dispersion, dict):
        raise SafetyError("local dispersion settings are missing")
    modes = dispersion.get("mode_by_nozzle")
    if not isinstance(modes, dict) or any(modes.get(str(n)) not in ("direct_drop", "scatter") for n in (1, 2)):
        raise SafetyError("configure a local direct_drop or scatter mode for both nozzles")
    duties = dispersion.get("motor_pwm_duty_percent")
    limits = dispersion.get("maximum_actuation_seconds")
    for n in ("1", "2"):
        duty = duties.get(n) if isinstance(duties, dict) else None
        maximum = limits.get(n) if isinstance(limits, dict) else None
        if isinstance(duty, bool) or not isinstance(duty, (int, float)) or not math.isfinite(duty) or not 0 < duty <= 100:
            raise SafetyError(f"nozzle {n} motor PWM duty is not commissioned")
        if isinstance(maximum, bool) or not isinstance(maximum, (int, float)) or not math.isfinite(maximum) or maximum <= 0:
            raise SafetyError(f"nozzle {n} maximum actuation time is not commissioned")
    if dispersion.get("blower_relay_active_level") not in ("HIGH", "LOW"):
        raise SafetyError("blower relay active level is not commissioned")
    if "scatter" in modes.values():
        swing = dispersion.get("swing")
        if not isinstance(swing, dict) or swing.get("timed_open_loop_verified") is not True:
            raise SafetyError("scatter mode needs an owner-verified timed open-loop swing profile")
        for key in ("pwm_duty_percent", "maximum_travel_seconds"):
            value = swing.get(key)
            maximum = 100 if key == "pwm_duty_percent" else None
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0 or (maximum and value > maximum):
                raise SafetyError(f"scatter swing {key} is not commissioned")
    for key in ("settle_tolerance_g", "maximum_settling_seconds"):
        value = dispersion.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise SafetyError(f"dispersion {key} is not commissioned")
    window = dispersion.get("settle_window_samples")
    if type(window) is not int or window < 3:
        raise SafetyError("dispersion settle_window_samples must be at least 3")


def actuator_permission(config: dict) -> bool:
    try:
        validate_commissioning(config)
    except SafetyError:
        return False
    return config.get("gpio_enabled") is True
