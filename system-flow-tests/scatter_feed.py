"""Timed scatter flow: blower and one nozzle run while swing direction alternates."""

from __future__ import annotations
import argparse
import time
from hardware.blower import BlowerRelay
from hardware.dispensing_motor import DispensingMotor
from hardware.flow_support import positive, prepare, report, settled_weight
from hardware.swing_motor import SwingMotor


def run(nozzle: int, run_seconds: float, config_path: str | None = None) -> None:
    config, scale, before = prepare(config_path)
    motor = swing = blower = None
    try:
        nozzle_config = config.get("nozzles", {}).get(str(nozzle), {})
        max_seconds = positive(nozzle_config, "maximum_run_seconds")
        if run_seconds <= 0 or run_seconds > max_seconds:
            raise ValueError(f"run_seconds must be positive and <= commissioned limit ({max_seconds:g})")
        duty = positive(nozzle_config, "pwm_duty_percent", 100)
        swing_config = config.get("swing", {})
        travel_limit = positive(swing_config, "maximum_travel_seconds")
        swing_duty = positive(swing_config, "pwm_duty_percent", 100)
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
                now = time.monotonic()
                if now - leg_started >= travel_limit:
                    swing.stop()
                    time.sleep(0.15)
                    direction = "reverse" if direction == "forward" else "forward"
                    leg_started = time.monotonic()
                    swing.drive(direction, swing_duty)
                time.sleep(0.02)
            motor.stop()
            blower.off()
        finally:
            # Stop feed first, then motion and air. A stop command coasts the DRV8871.
            motor.stop()
            swing.stop()
            blower.off()

        time.sleep(positive(config, "post_feed_settle_delay_seconds"))
        after = settled_weight(scale, config)
        print(f"mode=timed_scatter nozzle={nozzle}")
        report(before, after)
    finally:
        for device in (motor, swing, blower):
            if device is not None:
                device.close()
        scale.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nozzle", type=int, choices=(1, 2), required=True)
    parser.add_argument("--run-seconds", type=float, required=True,
                        help="duration within the commissioned per-nozzle maximum")
    parser.add_argument("--config", help="commissioned hardware JSON (or AQUAFEED_HARDWARE_CONFIG)")
    args = parser.parse_args()
    run(args.nozzle, args.run_seconds, args.config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

