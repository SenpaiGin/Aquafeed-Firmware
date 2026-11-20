# AquaFeedPro Raspberry Pi firmware

This firmware is the integrated monitoring foundation for the current Revision B hardware. GPIO uses BCM numbering. It reads the shared hopper load cell (HX711 on GPIO5/6), reads dissolved oxygen from the YINMIK BLE-9100 (service FF01 / characteristic FF02), journals telemetry in SQLite, and submits it through the authenticated `/device-api/v2/sync` route. It never writes database tables directly.

The attached thesis is system context. Where its proposal-era servo, ultrasonic sensor, and other components differ from the current hardware handoff, this firmware follows the latter: direct-drop motors on GPIO18/17, swing motor on GPIO22/23, blower relay input on GPIO24, and one shared HX711. The schematic pin map is a reference and must match the installed wiring.

## What is included

- `aquafeed/hardware.py`: BLE-9100 DO frame decoder and BLE reader, calibrated HX711 adapter, hardware boundaries.
- `aquafeed/motors.py`: lazy BCM GPIO motor and relay outputs using the pins above.
- `aquafeed/journal.py`: durable local sample/event journal and identity counters.
- `aquafeed/telemetry.py` and `client.py`: protocol 2.7.0 request construction, authenticated sync, and exact-identity acknowledgement checks.
- `dry_run_firmware/`: terminal-input load-cell simulator. It does not initialize GPIO, connect to Bluetooth, or send simulated data to the database.
- `config.example.json`: non-secret configuration template.

## Run the hardware firmware

Install this directory on the Pi, create a private config from `config.example.json`, create the data directory, and put the machine credential in a separate file readable only by the service account (`chmod 600`). The Pi requires the HX711 Python library selected for the installed board, `RPi.GPIO`, and the pinned Bleak dependency in `requirements.txt`. Configure the BLE-9100's exact advertised name or address before enabling its reader.

Run interactively from the project directory:

```sh
export AQUAFEED_CONFIG=/etc/aquafeed/config.json
python3 -m aquafeed
```

The process starts with actuation disabled. With `gpio_enabled: false`, it does not initialize motor or relay pins. It samples the sensors, saves each sample locally, and attempts backend sync when project settings, capability revision, and the private device credential are present. Missing or invalid readings are sent with a quality state and `null`, never as fabricated zero values. Samples remain locally journaled when sync is unavailable. The default clock quality is `invalid`; only set `synced`/`rtc`/`uncertain` and uncertainty after the Pi clock source is established.

The load-cell calibration JSON must contain numeric `zero_raw`, numeric nonzero `counts_per_gram`, and a positive integer `revision`. `load_cell_stability_tolerance_g` and `feed_capacity_g` must come from the assembled system's measurements; until both exist, the Pi may show a local gram reading, but it will not mark feed inventory valid in cloud telemetry. Set `bluetooth_sensor.calibration_verified` to true only after the BLE reading has been compared with the BLE-9100 display and its calibration has been confirmed.

## Run the load-cell simulator

```sh
cd dry_run_firmware
python3 dry_run.py
```

Enter the feed weight in grams at the prompt. The displayed sample is synthetic and local only. It cannot turn on the feeder or create database telemetry.

## Commissioning boundary

The dispersion test programs informed the output pin mapping and sequence. The production command executor intentionally does not run feed commands yet. The physical handoff requires a commissioned, approved dose/settling profile, calibrated scale, verified independent cutoff/stop behavior, and swing position feedback. The installed build has no swing switch, and the test programs use timed open-loop swing motion; timing alone does not confirm a safe endpoint or convert motor runtime into grams. Do not mark those requirements true just to enable GPIO. Until they are resolved, dispersion hardware is not authorized by this firmware.

The BLE frame decoder was recovered from the DO app's companion protocol module and an independent BLE-9100 integration; no live meter frame has been validated on this Pi. Compare readings against the meter display and confirm calibration before relying on database DO telemetry. The firmware uses only DO mg/L and BLE connectivity; it does not send temperature, saturation, ORP, or battery measurements.

No schedules, remote feed command execution, pairing presentation, or biological DO interlock are implemented in this firmware version. Low DO remains monitoring data, not an automatic feeding rule. Do not install a Supabase service-role key on the Pi; use the device's revocable machine credential only.
