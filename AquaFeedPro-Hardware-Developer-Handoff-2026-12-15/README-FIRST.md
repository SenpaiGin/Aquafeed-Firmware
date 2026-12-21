# AquaFeedPro hardware handoff

December 15, 2026 · [PR #97](https://github.com/kin2001/AquaFeedPro/pull/97) · Source 1f0afaf · Android login build 56d5b42

## Connect the phone

1. Use the updated Android build. Go to **Settings → Feeders → Add**.
2. Enter **AquaFeed-001** and the password supplied privately by the owner. Tap **Connect device**. The dashboard may show the display name **Dev 1**.
3. Verify recent contact and fresh readings. Signing in alone does not establish that the controller is online. AquaFeed-002 has a separate password and simulator process.

## Build the controller

The phone signs in to the app API. The Pi uses its private machine credential for sync and wait. No QR label, pairing button, camera or temporary code display is required. The simulator IDs are reserved for testing. Before commissioning real hardware, confirm the physical UUID, active machine credential and approved profile with the owner.

| Task | Guide |
| --- | --- |
| Start implementation | [Hardware developer handoff](AquaFeedPro/docs/HARDWARE-DEVELOPER-HANDOFF.md) |
| Assign a login or recover a lost phone | [Operator instructions](AquaFeedPro/docs/DEVICE-LOGIN.md) |
| Implement sync and wait | [Protocol and examples](AquaFeedPro/docs/hardware-handoff/PROTOCOL-REFERENCE.md) |
| Verify sign-in and controller behavior | [Acceptance checks C08–C13](AquaFeedPro/docs/hardware-handoff/ACCEPTANCE.md) |
| Record physical decisions and ownership | [Commissioning record](AquaFeedPro/docs/hardware-handoff/DECISIONS.md) |
| Check database roles and deployed versions | [Supabase tables](AquaFeedPro/docs/hardware-handoff/SUPABASE-TABLES.md) and [verification record](AquaFeedPro/docs/hardware-handoff/SOURCE-SCAN.md) |
| Run the synthetic feeder | [Simulator 2222](simulator-2222/README.md) |

The December 14 hosted API tests verified both simulator logins and rejection of wrong passwords. Physical hardware and Android UI acceptance remain open. Coordinate with the owner before starting a second simulator process.

Use the current guides above for sign-in. Historical plans, older schemas and migration files describe previous behavior. The wiring drawing and legacy fishFeeder scripts are references only. Verify the installed pin map before using GPIO. The drawing flags BCM13 as damaged.

The owner supplies credentials privately. This packet excludes the APK, credentials, private environment and live journals. PACKET-MANIFEST.json records file sizes and SHA-256 hashes.
