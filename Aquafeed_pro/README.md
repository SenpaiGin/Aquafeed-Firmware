# AquaFeedPro Raspberry Pi firmware

This firmware integrates monitoring and manual feed-command execution for the current Revision B hardware. GPIO uses BCM numbering. It reads the shared hopper load cell (HX711 on GPIO5/6), reads dissolved oxygen from the YINMIK BLE-9100 (service FF01 / characteristic FF02), journals telemetry and feed events in SQLite, and exchanges them through the authenticated `/device-api/v2/sync` route. It never writes database tables directly.

The attached thesis is system context. Where its proposal-era servo, ultrasonic sensor, and other components differ from the current hardware handoff, this firmware follows the latter: direct-drop motors on GPIO18/17, swing motor on GPIO22/23, blower relay input on GPIO24, and one shared HX711. The schematic pin map is a reference and must match the installed wiring.

## What is included

- `aquafeed/hardware.py`: BLE-9100 DO frame decoder and BLE reader, calibrated HX711 adapter, hardware boundaries.
- `aquafeed/motors.py`: lazy BCM GPIO motor and relay outputs using the pins above.
- `aquafeed/feeding.py`: validates, journals and deduplicates authenticated manual feed commands before calling the hardware driver.
- `aquafeed/journal.py`: durable local sample/event journal and identity counters.
- `aquafeed/telemetry.py` and `client.py`: protocol 2.7.0 request construction, authenticated sync, and exact-identity acknowledgement checks.
- `dry_run_firmware/`: terminal-driven dispersion test runner. It accepts an operator-entered hopper weight and then runs the selected protected drop/scatter hardware test using `system-flow-tests/`. It does not read the load cell, connect to Bluetooth, or send data to the database; it can energize motors and the blower relay.
- `config.example.json`: non-secret configuration template.

## Run the hardware firmware

Install this directory on the Pi, create a private config from `config.example.json`, create the data directory, and put the machine credential in a separate file readable only by the service account (`chmod 600`). The Pi requires the HX711 Python library selected for the installed board, `RPi.GPIO`, and the pinned Bleak dependency in `requirements.txt`. Configure the BLE-9100's exact advertised name or address before enabling its reader.

Run interactively from the project directory:

```sh
export AQUAFEED_CONFIG=/etc/aquafeed/config.json
python3 -m aquafeed
```

The process starts with actuation disabled. With `gpio_enabled: false`, it does not initialize motor or relay pins. It samples the sensors, saves each sample locally, and attempts backend sync when project settings, capability revision, and the private device credential are present. Missing or invalid readings are sent with a quality state and `null`, never as fabricated zero values. Samples and feed events remain locally journaled when sync is unavailable. Manual feed commands are deduplicated by sequence identity and run nozzle 1 before nozzle 2. Each nozzle's dispersion mode is selected from the local `dispersion.mode_by_nozzle` setting; the current Supabase command contains nozzle and dose but no dispersion-mode field. The default clock quality is `invalid`; only set `synced`/`rtc`/`uncertain` and uncertainty after the Pi clock source is established.

The load-cell calibration JSON must contain numeric `zero_raw`, numeric nonzero `counts_per_gram`, and a positive integer `revision`. `load_cell_stability_tolerance_g` and `feed_capacity_g` must come from the assembled system's measurements; until both exist, the Pi may show a local gram reading, but it will not mark feed inventory valid in cloud telemetry. Set `bluetooth_sensor.calibration_verified` to true only after the BLE reading has been compared with the BLE-9100 display and its calibration has been confirmed.

## Run the dispersion test runner

```sh
cd dry_run_firmware
export AQUAFEED_DROP_CONFIG=/home/pi/Firmware/system-flow-tests/hardware-config.local.json
export AQUAFEED_SCATTER_CONFIG=/home/pi/Firmware/system-flow-tests/hardware-config.scatter.local.json
export AQUAFEED_HARDWARE_ENABLE=YES_I_HAVE_VERIFIED_THE_WIRING
python3 dry_run.py
```

Enter a hopper weight, dispersion mode, nozzle, and run duration. This invokes the existing protected hardware test scripts; the selected motors can run. For scatter mode, use the commissioned scatter config path. This tool does not use the entered weight to calculate or measure the dose.

## Commissioning boundary

The dispersion test programs informed the output pin mapping and actuator sequence. Production manual feed execution is implemented but remains fail-closed until the local profile is fully commissioned. It requires an owner-approved capability profile, calibrated/stable load cell, approved per-nozzle gram bounds and max actuation times, verified independent cutoff and stop behavior, relay polarity, PWM bounds, settling settings, and a trusted clock. Scatter uses timed open-loop swing motion because the installed build has no swing switch; set `dispersion.swing.timed_open_loop_verified` only after the mechanism's travel and safe stop behavior have been measured. Timed motion does not confirm an angle or home position. Do not mark commissioning values true just to enable GPIO.

The 2025 thesis proposal also describes a servo-controlled outlet, ultrasonic level sensor, RTC, and solar power. Those parts are not in the current Revision B wiring/tested controller. This firmware follows the newer wiring handoff: two DC dispensing motors, a DC swing motor, relay-controlled blower, shared HX711, and the later-confirmed Bluetooth DO meter. It does not read an ultrasonic sensor, control solar charging, or execute time-based schedules; no RTC/holdover source has been commissioned. The thesis does not specify BCM GPIO pin numbers; the supplied wiring map is the source for pin assignments. The two documents describe different design revisions, so the thesis's prototype claims and component test results are not treated as evidence for this build.

The BLE frame decoder was recovered from the DO app's companion protocol module and an independent BLE-9100 integration; no live meter frame has been validated on this Pi. Compare readings against the meter display and confirm calibration before relying on database DO telemetry. The firmware uses only DO mg/L and BLE connectivity; it does not send temperature, saturation, ORP, or battery measurements.

This firmware executes authenticated manual gram-dose commands only; fixed-portion doses, local schedules, desired-configuration application, physical pairing, the device wait/wake endpoint, and maintenance lockout resolution are not implemented. It uploads execution events on the next sync after the feed cycle, so the app will not receive live running progress during the motor cycle. The cloud schema has no dispersion-mode field, so the mode mapping is local and the current database history cannot distinguish drop from scatter. Low DO remains monitoring data, not an automatic feeding rule. Do not install a Supabase service-role key on the Pi; use the device's revocable machine credential only.
