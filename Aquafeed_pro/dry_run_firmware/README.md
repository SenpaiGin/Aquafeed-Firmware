# Dry-run firmware

This is now a terminal-driven **hardware flow test runner**, not a software-only dry run. It calls the existing protected scripts in `system-flow-tests/`, which use the schematic BCM pins. Set both required environment variables and run it from this directory:

```bash
export AQUAFEED_DROP_CONFIG=/home/pi/Firmware/system-flow-tests/hardware-config.local.json
export AQUAFEED_SCATTER_CONFIG=/home/pi/Firmware/system-flow-tests/hardware-config.scatter.local.json
export AQUAFEED_HARDWARE_ENABLE=YES_I_HAVE_VERIFIED_THE_WIRING
python3 dry_run.py
```

Use the commissioned path for each method (or set `AQUAFEED_HARDWARE_CONFIG` to one common file). For each run, enter a positive hopper weight, choose `1` for drop feed or `2` for scatter feed, choose nozzle `1` or `2`, then enter a run duration. The selected test script enforces the commissioned maximum duration and hardware opt-in checks.

The entered weight is only an operator-supplied value; it is not read from the load cell and does not determine dose or duration. A positive duration can energize real motors and, for scatter mode, the swing motor and blower relay. Do not run this unless the wiring and work area are verified. Blank input or Ctrl+C before the duration exits without starting a cycle. The program does not connect to Bluetooth or the database.
