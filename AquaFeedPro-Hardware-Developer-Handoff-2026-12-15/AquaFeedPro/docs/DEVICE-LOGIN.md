# Device sign-in and simulator setup

In Settings → Feeders → Add, enter the device name and its private password, then tap **Connect device**. The dashboard opens for that feeder. Repeat to add another feeder or phone. Names ignore case. Passwords are case-sensitive. You can edit the shared display name and location later without changing the login.

## Current project

The December 14 deployment already configured the two simulator logins. For a phone test, obtain the password privately from the owner. Skip provisioning and rotation. Keep any existing simulator process running.

| Sign-in name | Dashboard label at handoff | Simulator |
| --- | --- | --- |
| AquaFeed-001 | Dev 1 | UUID beginning 2222, revision 6, independent telemetry |
| AquaFeed-002 | Device 2 | UUID beginning 3333, revision 5, combined telemetry |

The simulator login confirms access. Verify the last authenticated contact separately. The owner verified the first simulator syncing. The second simulator requires its own machine credential and journal to run.

## Rollout for a new environment

Coordinate the database migration `20261214000000_device_login.sql`, updated `app-api` and `device-api` functions (including the shared verifier), simulator provisioning and mobile release. Existing phone memberships remain active. Old app versions cannot add feeders after this change. Outstanding challenges are discarded. Back up the database before rollout. Restoring QR support would require a coordinated backend and client rollback.

Run these commands at the repository root with Node 24. Use the configured development project only. Set SUPABASE_URL and the server-only SUPABASE_SECRET_KEY or SUPABASE_SERVICE_ROLE_KEY in a private operator terminal. Keep server keys out of the mobile app and the simulator runtime.

For **already provisioned simulators**, run the following once. No machine credentials change.

```powershell
node supabase/scripts/provision-d2-devices.mjs logins
```

For a **new simulator installation**, use `provision` instead. Use `resume` with the original private files after an interrupted provisioning run. Both commands also set up the logins. Never initialize a second set of machine keys for an existing simulator.

| Device name | Local private login file |
| --- | --- |
| AquaFeed-001 | .device-secrets/AquaFeed-001.json |
| AquaFeed-002 | .device-secrets/AquaFeed-002.json |

Each file holds one generated password. Keep the files private and backed up outside temporary worktrees. A file alone does not establish that the server accepted the login. Confirm the command succeeded. Repeating `logins` with the same files preserves existing passwords. If a conflict occurs, restore the original files or deliberately rotate the affected login.

## Run the simulators

Only start a simulator if its owner confirms it is stopped. Run one process per feeder from the repository root. Use the existing journal directory and the owner-supplied credential directory outside this packet. The PowerShell launcher reads the project URL and publishable key from the mobile environment file. See the [environment template](../mobile/.env.example). Never pass the phone password to the simulator.

```powershell
$settings = @{
  SecretsDir = 'C:\private\aquafeed-secrets'
  EnvFile = 'C:\private\aquafeed.env'
  JournalDir = "$HOME\.aquafeedpro"
}
# AquaFeed-001
.\supabase\scripts\run-demo.ps1 @settings -DeviceId '22222222-2222-4222-8222-222222222222' -CapabilitiesRevision 6 -MetricTelemetry

# AquaFeed-002 in a separate terminal with the same settings
.\supabase\scripts\run-demo.ps1 @settings -DeviceId '33333333-3333-4333-8333-333333333333' -CapabilitiesRevision 5
```

The launcher selects a distinct demo SQLite file per UUID. Preserve the original journal and its pending events. Confirm a wrong password fails, then sign in. Switch feeders, restart the app and confirm the selected feeder persists. Disconnect one phone and check that the other retains access.

## Simulator access recovery

```powershell
node supabase/scripts/provision-d2-devices.mjs rotate AquaFeed-001
node supabase/scripts/provision-d2-devices.mjs revoke <device-uuid> <installation-uuid>
```

Rotation replaces only the selected password. Retry an interrupted rotation with the same pending file. A phone that already has access stays connected. For a lost phone, rotate the password and revoke its membership. Anyone who still knows a valid password can reconnect. The service allows ten attempts per ten minutes per installation and per case-normalized login name.

## Physical device provisioning

A trusted operator assigns a unique login after provisioning the machine credential. Generate 18 random bytes encoded as base64url, derive the verifier with `loginVerifier(name, password)` from `supabase/functions/_shared/login-verifier.mjs`, and call service-only `set_device_login` with the device UUID, name, verifier hex and rotation flag. Names use 3–40 ASCII letters, digits, underscores or hyphens and start with a letter or digit. Never send machine credentials to a phone or put passwords in logs.


Use the following arguments from the trusted operator environment. The simulator script is restricted to its two fixture IDs.

| Argument | Value |
| --- | --- |
| `p_device_id` | Verified UUID of the physical feeder with an active machine credential |
| `p_name` | Stable unique name chosen for that feeder |
| `p_verifier_hex` | Output from the [shared verifier](../supabase/functions/_shared/login-verifier.mjs) |
| `p_rotate` | `false` for initial setup, `true` only for intentional password replacement on the same name and UUID |

Require a true result before handing over the password. If setup returns false, check the active machine credential and name assignment before retrying. For a lost phone, rotate the password and have the authorized operator revoke the affected membership with `art38_revoke_device_access` using the verified device and installation IDs. Keep other installations intact.
