# Backend changes and verification

## December 14, 2026 update

[PR #97](https://github.com/kin2001/AquaFeedPro/pull/97) adds phone sign-in to the merged backend work from PR #79. The implementation commit is 56d5b4224708200d968670bbd68a861500089815. The mobile and backend source use the [login contract](../../contracts/openapi.yaml). Firmware continues to use the two device routes.

The hosted Thesis Project recorded [migration 20261214000000](../../supabase/migrations/20261214000000_device_login.sql). The deployed functions are app-api v13, device-api v10 and unchanged push-sender v3. Both simulator names returned 201 with valid credentials and 422 with an incorrect password. The temporary installation’s memberships were removed and its session was signed out. Authenticated contact was observed for AquaFeed-001. The second login test does not establish a running second simulator. Physical feeder commissioning and phone UI acceptance remain open.

## Earlier backend work

| Area | October packet | PR #79 behavior |
| --- | --- | --- |
| Compatibility | Contract 2.7.0, wire major 2 | Contract 2.8.0, wire major 2. The app opts in with `X-Contract-Version: 2.8.0`. The device's enrolled profile must enable `independent_telemetry_v1` to use the metric payload. Legacy combined sync remains available. |
| Sync transaction | Operations committed via multiple RPC calls | `backend_sync_device` runs accepted sync work in one database transaction. Keep durable immutable outbox replay for a lost or invalid response. `wait` still only signals pending work. |
| Telemetry and history | Combined acquisition timestamp for DO and stock | Separate metric identities, observation times, current pointers and ACKs. Normalized history keeps legacy evidence, unknown time and original receipt times. Philippine day bounds are half-open. The DO graph reads the bounded requested time range. |
| Configuration | Separate desired and applied schedules and monitoring | The negotiated full snapshot adds nullable oxygen reporting. A successful applied report must match the stored revision and exact interval. Old full writes cannot strip the new key. |
| Manual feed | Shared stock, reservation and uncertain-result lockout | Manual admission for enrolled independent telemetry uses current independent stock, with the 30-second freshness requirement. Access, sequential nozzles, deduplication and lockout remain part of admission and execution. |
| Realtime | App Postgres Changes listeners and timed refresh | The PR app uses an authorized private Broadcast topic and per-resource revisions to trigger protected rereads and bounded reconciliation. Firmware keeps using HTTPS sync and wait. |
| Alerts and push | Backend-owned alerts and push queue | Metric alerts use the corresponding trustworthy evidence. An uncertain external push send is held to avoid blind resends. Phone display and tap behavior still require device acceptance. |
| Simulator | October runner used combined telemetry and bundled a credential and SQLite snapshot | Exact PR simulator source, with the portable launcher selecting metric mode and the verified revision-6 profile for 2222. Offline tests cover conversion, durable ACK/replay, reporting config ACK, and simulated feed scenarios. At this pin the simulator still splits each synthetic combined sample and emits DO with stock on sync even when it echoes an applied oxygen interval. It cannot validate the requested acquisition or send cadence. |
| Physical bridge | Wiring reference plus legacy Python helpers | A real Pi device agent, Bluetooth adapter, actual wiring checks, safe calibration, stop feedback and owner-approved commissioning remain required. The older scheduled maintenance ACK path is still rejected by the device route. See the acceptance plan for recovery cases. |

## Historical hosted observations from December 5

Supabase CLI **2.120.0** queried the catalog and migration ledger in project `giilhohmrytpgyeyysir` (PostgreSQL 17.11). All **28 migration names** at the PR head are recorded as applied, through `20261114001600_backend_do_graph_query`. Two October migration IDs still differ by name-matched ledger entry.

| Migration | PR source ID | Live ledger ID |
| --- | --- | --- |
| `art7_two_nozzle_v2_secure_data_foundation` | `20261002194139` | `20261002204906` |
| `revoke_public_rls_auto_enable_client_execution` | `20261002205502` | `20261002210131` |

The verified catalog contains all 29 AquaFeed base tables. `backend_sync_device`, `backend_device_configuration_report`, `backend_metric_snapshot` and `backend_metric_do_graph` exist. Simulator 2222 is marked simulated with capability revision 6 and independent telemetry enabled. This is a profile check; device credential validity was outside the check.

The CLI listed active `app-api` v12 (gateway JWT verification on), `device-api` v9 (device credential verified by the handler), and `push-sender` v3. All 10 downloaded TypeScript files across the three function bundles, including shared imports, matched the corresponding PR files after normalizing line endings. This verifies the observed development deployment independently of the unmerged PR status. Migration ledger IDs are observations. Leave history changes to a reviewed release or recovery process.

The legacy Postgres Changes publication still contains eight tables. The PR's mobile hint path uses `device:<uuid>:updates` and `device_resource_versions`. The publication's contents alone do not tell which transport a client uses.

## December 5 verification

- GitHub showed successful mobile, contract, simulator and backend baseline checks at the pinned head. Android preview checks were skipped.
- Both local contract validators passed 141 schema fixtures, 22 behavior fixtures and 22 update-hint fixtures. The 16 original handoff payload files were checked against the bundled schema.
- Four simulator self-tests, metric and reporting checks, and the five-case simulator-to-Edge harness passed offline. That harness substitutes the database RPC.
- Hosted work in this handoff used catalog and metadata queries and source downloads. Live device sync, physical feeding, phone acceptance and restore acceptance remain outside this verification.

Read [the app and device routes](../../contracts/openapi.yaml), [the atomic sync migration](../../supabase/migrations/20261114001500_backend_device_sync.sql), and [the live table guide](SUPABASE-TABLES.md) together when debugging an integration.
