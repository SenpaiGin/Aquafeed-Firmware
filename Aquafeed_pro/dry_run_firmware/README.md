# Dry-run firmware

Run `python3 dry_run.py` from this directory. Enter a non-negative weight in grams each time the prompt appears. The script displays the entered value as a simulated scale reading and a local sample preview.

This program is deliberately isolated from the real hardware path: it imports no project hardware drivers, initializes no GPIO, scans no Bluetooth devices, and makes no network/database requests. Blank input or Ctrl+C exits.
