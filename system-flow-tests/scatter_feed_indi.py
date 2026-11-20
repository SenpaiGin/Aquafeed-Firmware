"""Standalone timed scatter flow check without load-cell or limit-switch access."""

from __future__ import annotations

import argparse
import time

from hardware.blower import BlowerRelay
from hardware.config_values import positive
from hardware.dispensing_motor import DispensingMotor
from hardware.runtime import load_config, require_flow_test_enabled
from hardware.swing_motor import SwingMotor


def run(nozzle: int, run_seconds: float, config_path: str | None = None) -> None:
    config = load_config(config_path)
    require_flow_test_enabled(config)

    nozzle_config = config.get("nozzles", {}).get(str(nozzle), {})
    max_seconds = positive(nozzle_config, "maximum_run_seconds")
    if run_seconds <= 0 or run_seconds > max_seconds:
        raise ValueError(
            f"run_seconds must be positive and <= commissioned limit ({max_seconds:g})"
        )
    duty = positive(nozzle_config, "pwm_duty_percent", 100)

    swing_config = config.get("swing", {})
    travel_limit = positive(swing_config, "maximum_travel_seconds")
    swing_duty = positive(swing_config, "pwm_duty_percent", 100)
    swing = motor = blower = None
    try:
        swing = SwingMotor()
        motor = DispensingMotor(nozzle)
        blower = BlowerRelay(config.get("blower_relay_active_level"))

        started = time.monotonic()
        leg_started = started
        direction = "forward"
        try:
            blower.on()
            swing.drive(direction, swing_duty)
            motor.run(duty)

            while time.monotonic() - started < run_seconds:
                if time.monotonic() - leg_started >= travel_limit:
                    swing.stop()
                    time.sleep(0.15)
                    direction = "reverse" if direction == "forward" else "forward"
                    leg_started = time.monotonic()
                    swing.drive(direction, swing_duty)
                time.sleep(0.02)

            motor.stop()
            blower.off()
        finally:
            motor.stop()
            swing.stop()
            blower.off()

        print(f"mode=timed_scatter nozzle={nozzle} elapsed_seconds={time.monotonic() - started:.2f}")
        print("load_cell=not_used")
    finally:
        # Ensure each constructed device receives a stop/off and releases its pins.
        for device in (motor, swing, blower):
            if device is not None:
                device.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nozzle", type=int, choices=(1, 2), required=True)
    parser.add_argument("--run-seconds", type=float, required=True,
                        help="duration within the commissioned per-nozzle maximum")
    parser.add_argument("--config", help="hardware JSON (or AQUAFEED_HARDWARE_CONFIG)")
    args = parser.parse_args()
    run(args.nozzle, args.run_seconds, args.config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
