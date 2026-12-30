# Credentials and provisioning values

This guide separates the values used by the Raspberry Pi from the values used by the phone app. The example files contain placeholders only. Do not treat them as provisioned credentials.

## The exact fields to fill

| File | Field now shown | Replace it with |
| --- | --- | --- |
| `/etc/aquafeed/config.json` (copy of `config.example.json`) | `device_id: "REPLACE_WITH_OWNER_VERIFIED_PHYSICAL_DEVICE_UUID"` | The UUID the backend owner assigned to this physical feeder. It must match its `public.devices.device_id`. |
| `/etc/aquafeed/config.json` | `capabilities_revision: 0` | The positive integer the backend/hardware owner approved for this feeder. `0` is an unconfigured marker and will not pass the runtime's positive-revision check. |
| `/etc/aquafeed/supabase.env` (copy of `supabase.env.example`) | `AQUAFEED_SUPABASE_URL` | The HTTPS URL for the Supabase project. The example currently names the Thesis Project; verify it is the intended project. |
| `/etc/aquafeed/supabase.env` | `AQUAFEED_SUPABASE_PUBLISHABLE_KEY=REPLACE_WITH_SUPABASE_PUBLISHABLE_KEY` | The project's publishable key from Supabase API settings. Do not use a secret/service-role key. |
| `/etc/aquafeed/device-credential` | `replace-with-owner-issued-revocable-machine-credential` in `device-credential.example` | The exact machine credential privately issued by the backend owner after it is provisioned for this UUID. Keep it one line, mode `0600`. |

`physical_profile`, load-cell calibration, and the remaining motor/safety settings in `config.json` are also required before enabling GPIO. Their numeric values must come from the approved physical profile and measurements; do not guess them. The template leaves commissioning and GPIO disabled.

## Raspberry Pi values

| Placeholder / setting | What to put there | Where it is used |
| --- | --- | --- |
| `device_id` in `/etc/aquafeed/config.json` | The owner-verified UUID for this physical feeder, from its `public.devices` row | Local command identity checks and commissioning. The device API authenticates sync from the machine credential, not this UUID. |
| `capabilities_revision` in `/etc/aquafeed/config.json` | The positive integer approved for this physical feeder | Included in sync and checked against commands and the local profile. Do not guess or copy a simulator revision. |
| `physical_profile` and the other commissioning values in `/etc/aquafeed/config.json` | The matching owner-approved wiring, dose, motor, inventory and safety limits | Local validation and GPIO commissioning. Keep GPIO disabled until the physical limits and stop behavior are verified. |
| `AQUAFEED_SUPABASE_URL` in `/etc/aquafeed/supabase.env` | The project's HTTPS Supabase URL | Base URL for outbound device API requests. |
| `AQUAFEED_SUPABASE_PUBLISHABLE_KEY` in `/etc/aquafeed/supabase.env` | The project's publishable key | Sent as the `apikey` header. This is public project configuration, not authentication by itself. |
| Contents of `/etc/aquafeed/device-credential` | The unique, active machine credential delivered by the backend owner for this physical UUID | Sent as the device API bearer credential. The server stores and checks its verifier in `private.device_credentials`. |

`device-credential.example` shows the one-line file shape. Do not edit or commit that example with a real value. After the owner/backend maintainer provisions the physical device and securely issues its credential, place the value in the private runtime file. Install it with owner `aquafeed`, group `aquafeed`, and mode `0600`. Never commit or share the filled file. The firmware reads the credential path from `credential_file` or `AQUAFEED_DEVICE_CREDENTIAL_FILE`.

The checked-in `config.example.json` marks the UUID with `REPLACE_WITH_OWNER_VERIFIED_PHYSICAL_DEVICE_UUID`, sets `capabilities_revision` to `0`, and keeps commissioning disabled on purpose. Replace both markers in a private copy only with values confirmed for the physical unit. The simulator UUIDs and simulator credentials are not valid substitutions.

## Phone app sign-in values

The phone login is configured separately by a trusted operator after the physical machine credential is active. The operator assigns a unique device name and password to the same verified physical UUID and stores only the login verifier in `private.device_logins`. The phone user enters the name/password in **Settings → Feeders → Add**. The app uses its installation session to request access; the Pi never uses these values.

The current app accepts a name of 3–40 ASCII letters, digits, `_` or `-`, beginning with a letter or digit. The password is 16–64 characters from letters, digits, `_` or `-`; the handoff's operator procedure generates 18 random bytes encoded as base64url. Keep the password in the owner's approved password-sharing method. Do not put it in the Pi's `.env`, runtime config, credential file, logs, or this repository.

## Provisioning is still an owner/backend action

The handoff's `provision-d2-devices.mjs` utility is restricted to the two simulator fixtures. It is not a physical-device provisioning tool. Before this firmware can connect as real hardware, the owner/backend maintainer must provide or verify all of the following:

1. A dedicated physical `public.devices` row with the correct UUID, `is_simulated=false`, and approved capability revision/profile.
2. An active machine credential bound to that UUID in `private.device_credentials`, securely delivered to the Pi.
3. The physical login name/password setup for phone access, if app sign-in is needed.
4. The matching local firmware config, calibration, and hardware safety approvals.

Do not flip a simulator record to physical, reuse a simulator UUID or credential, or use a service-role key on the Pi to work around missing provisioning. The project URL and publishable key placeholders alone cannot activate a device.
