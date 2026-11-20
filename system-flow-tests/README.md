# Dispersion firmware flows

`drop_feed.py` and `scatter_feed.py` are the two mode entry points. Hardware drivers are in `hardware/` and use BCM numbering from the AquaFeedPro Revision B wiring handoff:

`drop_feed_indi.py` and `scatter_feed_indi.py` are standalone flow-check variants that omit all HX711/load-cell access. They run the actuator sequence only and print `load_cell=not_used`. Their safety gate requires commissioning, a verified independent cutoff, verified stop behavior, and the explicit environment opt-in, but does not require load-cell calibration. No load-cell library or calibration file is read by these two variants.

`load_cell_test.py` is a separate, non-actuating HX711 monitor. It prints a median raw reading every 0.5 seconds by default. Pass `--calibration-file` with a JSON file containing numeric `zero_raw` and `counts_per_gram` fields to also display grams. Without calibration it labels weight as uncalibrated; it never tares automatically. It uses only BCM GPIO5 (DOUT) and GPIO6 (SCK), and does not initialize motors, the swing driver, or the blower relay.

| Function | BCM | Reference connection |
| --- | ---: | --- |
| Nozzle 1 motor IN1 | 18 | DRV8871 IN1; IN2 grounded |
| Nozzle 2 motor IN1 | 17 | DRV8871 IN1; IN2 grounded |
| Swing motor IN1 / IN2 | 22 / 23 | Third DRV8871 |
| Blower relay input | 24 | Relay IN |
| HX711 DOUT / SCK | 5 / 6 | Shared hopper load cell |

## Direct-drop sequence

Load commissioned settings and calibration, establish a stable scale reading, run only the selected nozzle for its configured bounded duration, stop it, wait for settling, and report the hopper mass change. Nozzle 1 and Nozzle 2 are never run concurrently. Since nozzle DRV8871 IN2 is grounded, setting PWM to zero coasts; it is not a positive brake or position guarantee.

## Scatter sequence

Perform the same pre-feed checks, then turn on the blower, run one selected nozzle, and alternate the swing motor direction after each configured `swing.maximum_travel_seconds` interval. On completion or a fault, stop the nozzle and swing and switch the blower off, then measure after settling. The swing position is not sensed, the interval is not proof of an angle or endpoint, and the program does not know or return to a home position.

The order, duty, duration, settling threshold, relay polarity, and timed swing interval are commissioning inputs; the example config leaves them unset. The code reports hopper mass change only. It does not treat a hopper decrease as proof that pellets reached the pond or as a dose accuracy claim.

## Safety gate and invocation

Importing the modules does not import `RPi.GPIO` or configure pins. Before any motor/relay GPIO initialization, both `commissioned: true` and `AQUAFEED_HARDWARE_ENABLE=YES_I_HAVE_VERIFIED_THE_WIRING` are required, along with verified cutoff and stop behavior; the load-cell flows additionally require calibration. Scatter no longer reads limit switches. Its timed swing interval must be measured for the installed mechanism; timing does not establish exact position or stop it at a mechanical endpoint. The GPIO drivers then set motor outputs low and use only BCM pins.

After filling a private copy of `hardware-config.example.json` with measured/approved values and installing the Pi-specific `RPi.GPIO` and HX711 packages:

```sh
cd system-flow-tests
AQUAFEED_HARDWARE_CONFIG=/etc/aquafeed/hardware.json \
AQUAFEED_HARDWARE_ENABLE=YES_I_HAVE_VERIFIED_THE_WIRING \
python3 drop_feed.py --nozzle 1 --run-seconds <approved-duration>
```

For scatter, use `python3 scatter_feed.py` with the same options. These commands actuate real hardware once the explicit gate is enabled. This code does not provide a remote command queue, persistent command journal, watchdog, or production service integration.

The independent variants accept the same `--nozzle`, `--run-seconds`, and `--config` arguments:

```sh
python3 drop_feed_indi.py --nozzle 1 --run-seconds <approved-duration>
python3 scatter_feed_indi.py --nozzle 1 --run-seconds <approved-duration>
```

For a live load-cell reading without running a feed cycle:

```sh
python3 load_cell_test.py
python3 load_cell_test.py --calibration-file /path/to/loadcell-calibration.json
```

They still actuate real hardware when enabled. The `*_indi.py` suffix means independent of load-cell measurement, not electrically isolated or safe to run concurrently with another feeder process. Scatter mode is open-loop timed motion and stops at its current swing position when the feed interval ends.
