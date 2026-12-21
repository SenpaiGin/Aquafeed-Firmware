# Android preview and hardware handoff

Updated December 15, 2026. Use the [phone sign-in instructions](#phone-sign-in-and-controller-access) with the PR #97 build from commit 56d5b42. The October [build receipt](ART-45-ANDROID-BUILD.md) and earlier preview workflow below are historical. They predate device passwords. Phone UI and physical hardware acceptance remain open.

## Android preview

The app remains Expo SDK 57 (expo 57.0.26, React Native 0.86.3), package ID
com.aquafeedpro.app, EAS project
1b3dc89f-3111-49d4-b91f-d5567e71d996, with the existing Graphite Bento
identity. Locked versions are in [mobile/package-lock.json](../mobile/package-lock.json).

In [mobile/eas.json](../mobile/eas.json):

| Profile | Distribution | Android artifact | EAS environment |
| --- | --- | --- | --- |
| development | internal development client | development client | development |
| preview | internal | APK | development |
| production | store profile | default store artifact | production |

Build from mobile with EAS CLI 24.8.0:

    npx eas-cli@24.8.0 build --platform android --profile preview

The repository-root [.easignore](../.easignore) retains the root `.gitignore`
rules and excludes documentation, local simulator state, generated tool
output, credentials, and signing material from the upload archive.

The app's Supabase client reads `EXPO_PUBLIC_SUPABASE_URL` and
`EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY`. Set those to the approved development
URL and publishable key in the EAS `development` environment; both are public
client values, not authorization. Values are not recorded here. Never place
service-role keys, device credentials, login passwords, or private tokens in
the app bundle. The production profile maps only to the production
environment; no production backend or release is authorized by D6.

The coordinator built and inspected the internal preview after independent
source review. The [committed build receipt](ART-45-ANDROID-BUILD.md) records
the reviewed source commit, EAS build ID, artifact URL and APK checksum.
For a later authorized reproduction, identify the exact checkout with:

    git rev-parse HEAD

Use the full build-source hash in the receipt for the recorded APK. Later
receipt-only documentation does not change its app source or build inputs.
Physical Android installation and launcher/accessibility checks remain deferred.

See the official [SDK 57 reference](https://docs.expo.dev/versions/v57.0.0/),
[APK configuration guide](https://docs.expo.dev/build-reference/apk/),
[EAS environment usage](https://docs.expo.dev/eas/environment-variables/usage/),
[monorepo guide](https://docs.expo.dev/build-reference/build-with-monorepos/),
and [.easignore guide](https://docs.expo.dev/build-reference/easignore/).

## Clean checkout and local checks

Use Node 24 and Python 3.14. Start from the exact reviewed ART-45 commit:

    git clone https://github.com/kin2001/AquaFeedPro.git
    cd AquaFeedPro
    git checkout <reviewed-full-commit>
    git rev-parse HEAD
    cd mobile
    npm ci
    npm run lint
    npm run typecheck
    npm run format:check

From the repository root, install the pinned contract validator dependencies
in a local Python environment before running the contract checks:

    npm.cmd ci --prefix contracts
    npm.cmd run validate --prefix contracts
    py -3.14 -m venv "$env:TEMP\aquafeed-contracts-venv"
    & "$env:TEMP\aquafeed-contracts-venv\Scripts\python.exe" -m pip install -r contracts/requirements.txt
    & "$env:TEMP\aquafeed-contracts-venv\Scripts\python.exe" contracts/scripts/validate.py

The approved visual and interaction reference is [DESIGN.md](../DESIGN.md);
capability and evidence boundaries are in [requirements.md](requirements.md).
Existing focused mobile runners are listed by
[mobile/package.json](../mobile/package.json): device access, manual-feed
recovery, monitoring, and button-state checks. Schedule and API parser
self-checks remain under [mobile/scripts](../mobile/scripts).

These checks use the [v2 schema](../contracts/schemas/v2.schema.json),
[OpenAPI contract](../contracts/openapi.yaml), and
[shared fixture manifest](../contracts/fixtures/manifest.json). Protocol
major 2 requires explicit nozzle targets; major 1 is rejected as
unsupported. Contract validation and simulator checks do not prove hardware
behavior.

## Offline simulator and durable journal

[supabase/scripts/art31_simulator.py](../supabase/scripts/art31_simulator.py)
contains the existing local SQLite simulator and assert-based self-checks.
They use temporary local databases, do not call the cloud, and do not
actuate hardware. From the repository root:

    & "$env:TEMP\aquafeed-contracts-venv\Scripts\python.exe" supabase/scripts/art31_simulator.py --self-test
    & "$env:TEMP\aquafeed-contracts-venv\Scripts\python.exe" supabase/scripts/art31_simulator.py --self-test-art33
    & "$env:TEMP\aquafeed-contracts-venv\Scripts\python.exe" supabase/scripts/art31_simulator.py --self-test-telemetry

Expected successful output, copied from the simulator source (these D6
checks were not rerun):

    ART-31 simulator ordering, idempotency, atomic competing starts, deadline stops, durable event sequence, late acknowledgment, and restart lockout checks passed.
    ART-33 simulator checks passed: atomic configuration apply/reject, independent offline nozzles and doses, stable daily occurrence/outbox, invalid schedule/profile inputs, explicit manual collisions, DST gap/fold, clock jumps, and restart lockout.
    ART-27 simulator telemetry checks passed: deterministic valid/faulty readings, untrusted time, stable replay ACKs, durable backlog cap 100 including live, and persisted lost-sequence interval evidence, synthetic history backfill, and a non-flat fixture curve.

These are the current source summaries, not checks rerun for this D6 change.
D5 feature scenarios and API probe are recorded below.

The simulator persists its live journal in SQLite with WAL and full
synchronous writes. Keep its database and WAL files in a private
development directory; choose a location with the simulator's --db option.
The default is inside the current user's private data directory. At process
start, interrupted work is recovered as unknown, later nozzle legs remain
not-started, and the safety lockout remains. Never automatically repeat or
resume an uncertain action. Local journal recovery is simulator evidence,
not a firmware persistence test.

Use one simulator process per device ID, credential file, and journal. For a
restart, reuse the exact device ID, private credential file, and `--db` path;
do not start a new journal for an identity that has already used a live
cursor. Stop the process before making a consistent SQLite backup or moving
the journal, including its WAL state. The simulator reads public
`SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` values from its environment;
provide them separately through the authorized local environment. Set
PowerShell variables to the approved fixture ID and private local paths, then
run one sync cycle:

**Warning:** `--once` changes development cloud and local journal state, and
may apply configuration or run due schedules and accepted manual commands
with simulated actuation. Use only an authorized controlled fixture; it does
not operate GPIO and is not a read-only diagnostic.

    & "$env:TEMP\aquafeed-contracts-venv\Scripts\python.exe" supabase/scripts/art31_simulator.py --once --device-id "$DeviceId" --credential-file "$CredentialFile" --db "$JournalFile"

For a feeder with history and a populated app, see [DEMO-DATA.md](DEMO-DATA.md).

Never put the device credential itself in a command, shell history, log, app,
or build archive. The `--credential-file` path must remain private and match
the selected device ID.

## Phone sign-in and controller access

Install the Android build from PR #97 or a later build containing device login. Open **Settings → Feeders → Add**. Enter the stable device name and the password provided privately by the owner. Tap **Connect device**. For the revision-6 simulator, enter `AquaFeed-001` even when the dashboard displays **Dev 1**.

The phone establishes its own anonymous installation session. The server verifies the login and records that installation’s membership. The Raspberry Pi uses a separate machine credential for sync and wait. No pairing control or code display is required. Never copy machine credentials or server keys into the app.

See [device setup and recovery](DEVICE-LOGIN.md) for password rotation, membership revocation and simulator journals. Follow [hardware acceptance](hardware-handoff/ACCEPTANCE.md) to verify sign-in separately from actual device contact. Reinstalling requires a fresh login. Removing a feeder from one phone leaves applied schedules intact.

## Contract changes and evidence owners

The product owner approves contract semantics and every breaking major
version. Change the versioned schema, OpenAPI document, shared fixtures and
manifest, and changelog together; run both existing validators and the
affected API, simulator, and mobile safety checks, then record the commit and
observed results. Apply migrations only when the reviewed data model requires
them and under separate authorization.

## Integrated evidence and truthful status

| Delivery | Integrated source | Recorded integration evidence |
| --- | --- | --- |
| D2, PRs [#8](https://github.com/kin2001/AquaFeedPro/pull/8) and [#9](https://github.com/kin2001/AquaFeedPro/pull/9) | 2777b214e46b899d376b663e31205f8d5de25cbc | Device access, secure installation session, original access APIs (superseded by PR #97), simulator provisioning |
| D3, PR [#10](https://github.com/kin2001/AquaFeedPro/pull/10) | a72e67346f8e5373ed4be06ad39775ddbf0c51e7 | Manual feed, durable command and simulator paths |
| D4, PR [#11](https://github.com/kin2001/AquaFeedPro/pull/11) | 7932d093255cddda66b59f0f3cf0a8f58e3fc5ab | Per-nozzle schedules and device configuration |
| D5, PR [#12](https://github.com/kin2001/AquaFeedPro/pull/12) | b80d35a9eac4850e7f7da946b7d737a120070c84 | Live monitoring, retention diagnostics, applied monitoring settings |

D5 exact-head candidate CI [run 37982897702](https://github.com/kin2001/AquaFeedPro/actions/runs/37982897702)
and merged-main CI [run 37983237037](https://github.com/kin2001/AquaFeedPro/actions/runs/37983237037)
both passed the mobile and contracts jobs.
At the D5 development checkpoint, the coordinator recorded a passing
simulator/API probe, restored the prior configuration, revoked temporary
test membership, and observed both functions active at version 5 and nine
migration versions through 20261009193033. These are historical results;
this handoff did not repeat live checks.

No destructive automatic retention job is enabled. Feeding evidence remains
durable until acknowledgement; telemetry is separately bounded and records
lost sequence intervals when data is dropped. Proposed retention periods
are not enabled policies. API success or simulator completion is not proof
of physical feeding, measured dispensing, calibration, accuracy, safety,
or production readiness. See the [contract changelog](../contracts/CHANGELOG.md)
and [requirements](requirements.md) for protocol and evidence owners.

## Hardware unknowns and per-nozzle calibration record

Both nozzles share one continuously suspended, weighed container. Each
sequence reserves the whole device; nozzle 1 must stop and have a valid
settled weighing baseline before nozzle 2 can start. A fault, uncertain
stop, invalid weight, or other partial result halts later work. Preserve
completed, failed/unknown, and not-started outcomes separately. Never
silently catch up after a clock change, restart, reconnect, or uncertainty.

Record a separate calibration for each nozzle; leave values blank until
measured:

| Field | Record |
| --- | --- |
| Device and hardware revision | |
| Nozzle number and calibration revision | |
| Dose mode and approved range/step | |
| Independent catch method and scale ID | |
| Reference masses, trials, and measured results | |
| Repeatability and uncertainty | |
| Feed type, refill state, and test conditions | |
| Stop behavior, settle criterion, and valid baseline evidence | |
| Watchdog/runtime limits and fault observations | |
| Operator, date, review, and evidence location | |

Still unknown: hopper capacity and tare/refill effects; mechanical and cable
forces; real settling interval; actuator runtime and watchdog limits; clock
source, uncertainty, and reboot behavior; DO sensor model, calibration,
fault behavior, and physical output units (the contract uses mg/L); and
safe-stop behavior under jams, power loss, sensor faults, and network loss.
Do not reuse simulator limits as hardware limits. Required hardware review
roles are not assigned by this handoff: mechanical/device and
calibration/metrology for weighed catches and safe stops; firmware/electrical
for watchdog and clock; sensor/instrumentation for DO; and device
security/firmware with backend/security review for sign-in and recovery.
Biological DO thresholds or feed interlocks also need a product/domain
decision.

## Deferred acceptance checklist

All items below are deferred; none passed as part of this source handoff.

- **Physical Android smoke:** install the coordinator's reviewed APK on an
  owner-controlled Android phone; verify package/version and source/build
  provenance, launch, all four tabs, development fixture sign-in/removal,
  camera-denial fallback, offline/error states, Android Back, and safe areas.
- **Accessibility and branding:** check screen-reader names/status, text
  scaling, focus order, contrast, app icon, splash, and permission prompts
  against [DESIGN.md](../DESIGN.md).
- **Hardware bench:** explicitly authorized work only; verify exclusive
  nozzle operation, independent catches/calibration, settling, safe stop,
  watchdog, clock, sensor faults, persistence, and recovery.
- **Deferred platforms/environments:** iOS, emulator acceptance, production
  provisioning/build/release, physical feeder actuation, and hardware claims.

The preview APK is an Android app artifact, not hardware acceptance. H1/H2
hardware work and iOS acceptance require their own owner authorization and
recorded evidence.
