"""Terminal-only load-cell simulator; never initializes GPIO or contacts the API."""

from __future__ import annotations

import math
import sys
from datetime import datetime, timezone


def main() -> int:
    print("AquaFeedPro dry run: no GPIO, Bluetooth, motors, relay, or database connection.")
    print("Enter the weight that a calibrated load cell would report; Ctrl+C or blank exits.")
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


if __name__ == "__main__":
    raise SystemExit(main())
