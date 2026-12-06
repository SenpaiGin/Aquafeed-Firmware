"""Interactive terminal runner for real drop/scatter hardware flow checks."""

from __future__ import annotations

import math
import os
from pathlib import Path
import sys
from datetime import datetime, timezone


def prompt_choice(prompt: str, choices: set[str]) -> str | None:
    while True:
        try:
            value = input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            print("\nDry run stopped.")
            return None
        if not value:
            return None
        if value in choices:
            return value
        print("Choose one of: " + ", ".join(sorted(choices)))


def run_dispersion(method: str, nozzle: str, run_seconds: float, config_path: str) -> None:
    """Call the existing gated hardware flow check using the Revision B BCM pins."""
    tests_dir = Path(__file__).resolve().parents[2] / "system-flow-tests"
    if not tests_dir.is_dir():
        raise RuntimeError(f"Cannot find hardware flow tests directory: {tests_dir}")
    tests_path = str(tests_dir)
    if tests_path not in sys.path:
        sys.path.insert(0, tests_path)

    method_name = "drop feed" if method == "1" else "scatter feed"
    print(f"\nHARDWARE FLOW: {method_name}, nozzle {nozzle}, {run_seconds:g} seconds")
    print("The selected motor hardware will energize if the commissioning gates pass.")
    if method == "1":
        from drop_feed_indi import run as run_drop_feed
        run_drop_feed(int(nozzle), run_seconds, config_path)
    else:
        from scatter_feed_indi import run as run_scatter_feed
        run_scatter_feed(int(nozzle), run_seconds, config_path)


def prompt_positive_duration() -> float | None:
    while True:
        try:
            raw = input("Hardware run duration in seconds: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nTest stopped before hardware was activated.")
            return None
        if not raw:
            return None
        try:
            value = float(raw)
            if not math.isfinite(value) or value <= 0:
                raise ValueError
            return value
        except ValueError:
            print("Enter a finite duration greater than zero.")


def main() -> int:
    common_config = os.environ.get("AQUAFEED_HARDWARE_CONFIG")
    drop_config = os.environ.get("AQUAFEED_DROP_CONFIG", common_config)
    scatter_config = os.environ.get("AQUAFEED_SCATTER_CONFIG", common_config)
    print("AquaFeedPro interactive dispersion flow runner")
    print("This program CAN energize the feeder hardware; it is not a software-only dry run.")
    print("It uses the protected system-flow-tests scripts and their BCM GPIO pin map.")
    print("The entered hopper weight is informational and does not control dose or duration.")
    if not drop_config and not scatter_config:
        print("Set AQUAFEED_DROP_CONFIG and AQUAFEED_SCATTER_CONFIG to commissioned hardware JSON files.")
        return 2
    if os.environ.get("AQUAFEED_HARDWARE_ENABLE") != "YES_I_HAVE_VERIFIED_THE_WIRING":
        print("Hardware opt-in is missing. Set AQUAFEED_HARDWARE_ENABLE only after verifying wiring and cutoff.")
        return 2
    while True:
        try:
            raw = input("Simulated feed remaining (g): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nDry run stopped.")
            return 0
        if not raw:
            print("Dry run stopped.")
            return 0
        try:
            weight = float(raw)
            if not math.isfinite(weight) or weight < 0:
                raise ValueError
        except ValueError:
            print("Enter a finite, non-negative number of grams.")
            continue

        measured_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        simulated_sample = {
            "simulation": True,
            "measured_at": measured_at,
            "feed_remaining_g": weight,
            "feed_quality": "simulated",
        }
        print(f"Simulated load-cell reading: {weight:.1f} g")
        print("Sample preview (local only):")
        for key, value in simulated_sample.items():
            print(f"  {key}: {value}")

        method = prompt_choice("Dispersion method (1 = drop feed, 2 = scatter feed): ", {"1", "2"})
        if method is None:
            print("Dry run stopped.")
            return 0
        config_path = drop_config if method == "1" else scatter_config
        if not config_path or not Path(config_path).is_file():
            print("No readable config path is set for that dispersion method; hardware was not started.")
            continue
        nozzle = prompt_choice("Nozzle (1 or 2): ", {"1", "2"})
        if nozzle is None:
            print("Dry run stopped.")
            return 0
        run_seconds = prompt_positive_duration()
        if run_seconds is None:
            print("Test stopped before hardware was activated.")
            return 0

        if weight <= 0:
            print("Hardware run skipped: simulated hopper weight must be greater than zero.")
            continue
        print("Doing process... waiting for the dispersion flow to finish.", flush=True)
        try:
            run_dispersion(method, nozzle, run_seconds, config_path)
            print("Dispersion process finished.", flush=True)
        except Exception as exc:
            print(f"Hardware flow did not complete ({type(exc).__name__}): {exc}")
            print("The failed flow has stopped; returning to the weight prompt.", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
