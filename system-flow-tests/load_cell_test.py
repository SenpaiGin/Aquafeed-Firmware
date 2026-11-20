"""Read and display HX711 load-cell readings without actuating feeder hardware."""

from __future__ import annotations

import argparse
import json
import math
import os
import time
from pathlib import Path
from statistics import median

from hardware import pins


def load_calibration(path: str | None) -> tuple[float, float] | None:
    if path is None:
        return None

    calibration_path = Path(path)
    try:
        data = json.loads(calibration_path.read_text(encoding="utf-8"))
        zero_raw = float(data["zero_raw"])
        counts_per_gram = float(data["counts_per_gram"])
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            f"Cannot load calibration from {calibration_path}; expected numeric "
            "zero_raw and counts_per_gram values"
        ) from exc

    if not math.isfinite(zero_raw) or not math.isfinite(counts_per_gram):
        raise ValueError("Calibration values must be finite numbers")
    if counts_per_gram == 0:
        raise ValueError("counts_per_gram must not be zero")
    return zero_raw, counts_per_gram


def positive_float(value: str) -> float:
    try:
        result = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not math.isfinite(result) or result <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return result


def sample_count(value: str) -> int:
    try:
        result = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if result < 3:
        raise argparse.ArgumentTypeError("must be at least 3")
    return result


def run(calibration_file: str | None, samples: int, interval: float) -> None:
    calibration = load_calibration(calibration_file)

    try:
        import RPi.GPIO as GPIO
    except ImportError as exc:
        raise RuntimeError("RPi.GPIO is available only on the Raspberry Pi runtime") from exc
    try:
        from hx711 import HX711
    except ImportError as exc:
        raise RuntimeError("Install the HX711 library selected for this Raspberry Pi") from exc

    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    hx = None
    try:
        hx = HX711(
            dout_pin=pins.HX711_DOUT,
            pd_sck_pin=pins.HX711_SCK,
            channel="A",
            gain=128,
        )
        hx.reset()

        print("Load-cell monitor started; no feeder actuators are initialized.")
        print(f"HX711 pins: BCM GPIO{pins.HX711_DOUT} (DOUT), GPIO{pins.HX711_SCK} (SCK)")
        if calibration is None:
            print("No calibration loaded: showing raw counts; weight is uncalibrated.")
            print("Press Ctrl+C to stop. No automatic tare is performed.")
        else:
            print(f"Calibration: {calibration_file}")
            print("Press Ctrl+C to stop. No automatic tare is performed.")

        while True:
            timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
            try:
                raw_values = hx.get_raw_data(samples)
                if not raw_values:
                    raise RuntimeError("HX711 returned no samples")
                raw = float(median(raw_values))
                if not math.isfinite(raw):
                    raise RuntimeError("HX711 returned a non-finite reading")

                if calibration is None:
                    output = f"{timestamp}  raw_counts={raw:.0f}  weight_g=uncalibrated"
                else:
                    zero_raw, counts_per_gram = calibration
                    weight_g = (raw - zero_raw) / counts_per_gram
                    if not math.isfinite(weight_g):
                        raise RuntimeError("calculated weight is non-finite")
                    output = f"{timestamp}  raw_counts={raw:.0f}  weight_g={weight_g:.1f}"
                print(output, flush=True)
            except Exception as exc:
                print(f"{timestamp}  read_error={type(exc).__name__}: {exc}", flush=True)

            time.sleep(interval)
    finally:
        # The HX711 library uses only these input/clock GPIOs in this utility.
        GPIO.cleanup([pins.HX711_DOUT, pins.HX711_SCK])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--calibration-file",
        default=os.environ.get("AQUAFEED_LOAD_CELL_CALIBRATION"),
        help="JSON containing zero_raw and counts_per_gram; omit for raw-only readings",
    )
    parser.add_argument("--samples", type=sample_count, default=5,
                        help="raw samples combined by median for each displayed reading (default: 5)")
    parser.add_argument("--interval", type=positive_float, default=0.5,
                        help="seconds between displayed readings (default: 0.5)")
    args = parser.parse_args()

    try:
        run(args.calibration_file, args.samples, args.interval)
    except KeyboardInterrupt:
        print("\nLoad-cell monitor stopped.")
    except (RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
