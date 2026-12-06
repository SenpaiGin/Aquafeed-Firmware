# AquaFeedPro hardware developer handoff

December 5, 2026 (Asia/Manila). This edition updates the October 16 packet for [draft PR #79](https://github.com/kin2001/AquaFeedPro/pull/79), commit `87d37041f8de0cce7c17eac256a4712812e6d661`. The PR is still open. Contract 2.8.0 keeps wire protocol major 2.

1. Start with the [hardware developer handoff](AquaFeedPro/docs/HARDWARE-DEVELOPER-HANDOFF.md) for the Pi, scale, nozzle controls, Bluetooth DO sensor and owner commissioning decisions.
2. Use the [protocol and payload examples](AquaFeedPro/docs/hardware-handoff/PROTOCOL-REFERENCE.md) and [acceptance plan](AquaFeedPro/docs/hardware-handoff/ACCEPTANCE.md) to implement and test the device agent.
3. Use the [Supabase table guide and CLI recipes](AquaFeedPro/docs/hardware-handoff/SUPABASE-TABLES.md) to trace app access, configuration, readings, commands, and alerts.
4. Run the [updated simulator](simulator-2222/README.md) against the owner-approved simulator setup, or start with the offline checks.
5. Review the [October-to-December comparison and hosted verification](AquaFeedPro/docs/hardware-handoff/SOURCE-SCAN.md) and complete the [commissioning decisions](AquaFeedPro/docs/hardware-handoff/DECISIONS.md) before operating the Pi.

The package includes pinned app, Edge Function, migration, contract and simulator source, the existing wiring reference, and the legacy `fishFeeder` hardware files. The old motor test references BCM13, marked damaged in the drawing. Confirm the actual wiring and DO instrument protocol before using the reference. The hardware source is a starting point for adapter development and physical acceptance.

The live development project has the backend improvement migrations and matching copies of the three Edge Function source bundles. Its migration ledger retains two historical version-ID differences. The simulator launcher uses metric mode and capability revision 6 for fixture 2222. Supply the current owner-issued credential, private environment file and authoritative journal from outside this package.

`PACKET-MANIFEST.json` lists the SHA-256 hashes of the delivered files. Refer to the handoff documents first. Historical source documents are included for context, and some describe earlier snapshots of the project.
