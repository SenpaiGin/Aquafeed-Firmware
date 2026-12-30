# AquaFeedPro Raspberry Pi firmware

This is the prototype device agent for the Revision B feeder. It reads the shared hopper load cell, controls the two dispensing motors, swing motor and blower relay behind commissioning gates, journals evidence locally in SQLite, and communicates with Supabase through the authenticated `device-api` Edge Function. It never connects to PostgreSQL directly and never uses a Supabase service-role key.

## Supabase connection

The December 15 developer handoff records the development project as `giilhohmrytpgyeyysir` (`Thesis Project`), with migration `20261214000000` and deployed `app-api` v13, `device-api` v10 and `push-sender` v3. The `device-api` handler authenticates the feeder's machine credential; `verify_jwt=false` at the gateway does not make the handler unauthenticated. Those are handoff observations, not a live check performed by this firmware.

Supabase CLI is an operator/development tool. It does not run on the feeder to upload data. At runtime this firmware sends HTTPS requests to:

```text
https://giilhohmrytpgyeyysir.supabase.co/functions/v1/device-api/v2/sync
https://giilhohmrytpgyeyysir.supabase.co/functions/v1/device-api/v2/wait
```

The firmware sends the project publishable key in `apikey` and the device's own revocable machine credential in `Authorization: Bearer ...`. It uses protocol major 2 and correlates every response to the exact request ID. The sync route writes accepted observations and events through the backend transaction; there are no direct table writes from the Pi.

### Operator setup

1. Use Supabase CLI from the backend checkout to confirm the target:

   ```sh
   supabase projects list
   supabase functions list --remote=giilhohmrytpgyeyysir
   ```

   The firmware directory itself does not need a CLI project link. A CLI link is for backend development and migration/function operations; it does not provision the physical feeder.

2. Copy `supabase.env.example` to `/etc/aquafeed/supabase.env`, replace the placeholder with the project's **publishable** key, and set mode `0600`, owned by the `aquafeed` service account. Alternatively, place the URL/key in the private firmware config. Never put a service-role key, database password, or CLI personal access token on the Pi. The file contains placeholders and is not usable until you fill in the publishable key.

3. Copy `config.example.json` to `/etc/aquafeed/config.json`. Replace `device_id` (`REPLACE_WITH_OWNER_VERIFIED_PHYSICAL_DEVICE_UUID`) with the physical feeder's owner-confirmed UUID, and replace `capabilities_revision` (`0`) with its owner-approved positive integer. The physical device must have its own `is_simulated=false` record and owner-issued machine credential. The device API identifies sync traffic from that credential; a UUID is not sent in the sync URL or request. Never reuse a simulator identity or credential. The backend owner must provide the reviewed physical provisioning procedure and deliver the credential securely. See [credentials and provisioning](credentials-and-provisioning.md) for each value and where it belongs.

4. Use `device-credential.example` only as a format reference. Put the owner-issued machine credential in `/etc/aquafeed/device-credential`, owned by `aquafeed:aquafeed`, mode `0600`. On this checkout, `device-credential.local` is ignored and can hold a private local value. Do not overwrite or rotate an existing credential unless the backend owner explicitly issues a replacement. Never commit the filled file or paste it into shell history, logs or chat. The application phone login is separate and must not be put in this file.

5. Install the private runtime config from `config.example.json`, leaving GPIO disabled. Start interactively first:

   ```sh
   export AQUAFEED_CONFIG=/etc/aquafeed/config.json
   # Fill these from supabase.env; do not put secrets directly in shell history.
   set -a
   . /etc/aquafeed/supabase.env
   set +a
   python3 -m aquafeed
   ```

   The service unit reads `/etc/aquafeed/supabase.env`. The first physical connection should be an idle sync with invalid clock and unavailable/un-calibrated sensors. No GPIO movement is expected while `gpio_enabled` is false.

The handoff does not include the physical feeder's machine credential, capability revision or approved profile, so this firmware has **not** yet authenticated a real feeder or uploaded real readings. A publishable key alone is not enough. The app's device name/password grants phone access and does not authenticate the Pi. For telemetry-only sync, local `device_id` may be blank; commands remain held and commissioning remains disabled until a valid local UUID is installed. Sync still requires a positive owner-approved capability revision and active machine credential.

## Runtime behavior

- Startup acquires an exclusive lock for the SQLite journal before opening hardware, recovers interrupted operations as failed/unknown without resuming them, and leaves outputs disabled unless the complete local commissioning gate passes.
- The BCM pin defaults follow the handoff drawing: dispensing motors GPIO18 and GPIO17, swing GPIO22/23, blower relay GPIO24, HX711 DOUT GPIO5 and SCK GPIO6. The actual installed wiring still needs physical confirmation.
- The journal stores immutable telemetry/event records, request bodies awaiting ACK, a monotonic device sample counter, applied configuration and the wait watermark. A lost response replays the same body and identities.
- With `independent_telemetry_v1: true`, sync uses the contract 2.8 independent metric DTO, bounded batches of 100 metric observations, exact metric acknowledgements and the oxygen reporting interval. This local flag only selects the wire format; the backend must independently have provisioned `independent_telemetry_v1=true`. Keep it false until the physical profile is confirmed. Otherwise the runtime uses the retained legacy combined DTO.
- The wait worker uses a separate HTTPS request and connection to `/wait`; it only wakes sync. A 404 disables wait and timed sync continues. The wake response never supplies trusted time or a command.
- A returned desired snapshot is persisted only if it has no schedules, because local schedule timing and restart recovery are not implemented. Unsupported schedules are rejected while the previous applied snapshot is retained.
- Manual gram-dose commands are deduplicated and processed in nozzle order. Drop/scatter mode is configured locally per nozzle because the backend command contract has no dispersion-mode field. Actuation stays disabled until the owner-approved capability profile, HX711 calibration, stable weight bounds, motor/relay behavior and independent cutoff evidence are complete.
- Load-cell calibration is loaded explicitly; the firmware never tares automatically. Missing calibration/capacity/stability information yields unavailable or uncalibrated feed telemetry.
- The DO model/protocol is unknown in the latest handoff. The earlier BLE-9100 GATT UUID and frame decoder assumptions have been removed. DO currently reports unavailable rather than fabricating a value. Add the BLE reader only after the actual instrument, protocol, units, calibration and fresh-reading rules are verified.

## Install and run

Install the HX711 package matching the board/driver, `RPi.GPIO` from the Raspberry Pi OS packages, and Python dependencies listed in `requirements.txt`. Set the local config and private credential paths, then:

```sh
python3 -m aquafeed
```

For service installation, review `systemd/aquafeed.service`; it assumes the package is installed under `/opt/aquafeed/current` and the service account can write only to `/var/lib/aquafeed`.

`dry_run_firmware/` is a separate terminal-driven hardware-flow runner using the protected system-flow test modules. It asks for a test weight and dispersion method, but can energize motors and the relay. It is not the production service and does not send telemetry to Supabase.

## Prototype completion boundary

The phone signs in with its device name and password; the Pi uses a separate private machine credential. The handoff requires no physical pairing button, camera, QR label or temporary code display.

The handoff still leaves physical-device provisioning, the BLE instrument protocol, actual wiring verification, approved calibration/capability limits, independent motor cutoff and stop evidence, trusted RTC/holdover, local scheduling, and unknown-operation maintenance resolution outstanding. Manual gram feeding remains behind the commissioning gate; this firmware does not enable GPIO or claim physical acceptance until those inputs are approved and verified. Local schedules remain rejected until durable offline execution, clock handling, collision admission and restart behavior are implemented. The current backend route documents manual maintenance acknowledgment support, but this firmware does not yet expose a protected operator workflow for it; scheduled unknown recovery remains a backend integration gap.

Inventory telemetry now treats the configured hopper capacity as a validity bound. Negative or over-capacity readings are reported with null weight/percentage/calibration fields and an error quality; they are not clamped into a plausible percentage. A missing capacity or calibration revision remains uncalibrated.
