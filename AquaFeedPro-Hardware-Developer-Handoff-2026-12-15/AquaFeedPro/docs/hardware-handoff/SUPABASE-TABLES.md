# Supabase table guide

Catalog snapshot from December 5, 2026 (Asia/Manila) with Supabase CLI 2.120.0 against project `giilhohmrytpgyeyysir`. The live catalog contained 29 AquaFeed tables (19 in `public`, 10 in `private`), 48 managed tables including six Realtime message partitions, and three managed views. The [catalog query](inspect-supabase-catalog.sql) lists names, relation kinds, RLS, and AquaFeed columns and keys. It reads metadata without selecting application rows.

The December 14 login migration replaced the challenge table with private.device_logins. An operator initializes or rotates the verifier through set_device_login. Only the trusted backend calls device_login to verify a phone login and grant membership. Neither routine belongs in firmware. See the [operator guide](../DEVICE-LOGIN.md).

## How the pieces fit

- **Access:** The phone signs into Supabase Auth. `auth.users.id` is its installation identity. An active `device_access` row authorizes the app for a specific feeder. The Pi authenticates separately through `device-api`. `device_credentials` holds the verifier on the server.
- **Configuration:** The app saves a full revision. `devices.desired_revision` points to it. The Pi safely applies that snapshot and reports its revision and exact interval. `devices.applied_revision` advances after the accepted report.
- **Monitoring:** Device sync stores immutable readings, advances any accepted live metric pointers, and records contact. Current metrics, contact, original sample times, and incoming receipt time answer different questions. The app's authorized monitoring endpoints assemble the correct view.
- **Feeding:** App admission creates a sequence and immutable nozzle targets. Device events advance steps and the aggregate result. An execution reservation protects the shared container. Scheduled occurrences add a local-date identity. Read both requested and measured fields to diagnose an outcome.
- **Updates:** Resource revisions drive private broadcast hints. Fetch the affected resource from the app API on a hint. Alerts retain the source evidence, while per-installation state and push processing live in private tables.

All 19 AquaFeed public tables had RLS enabled and an authenticated table-level SELECT grant. Row policies still determine which rows the signed-in caller can see. All 10 private tables lacked authenticated SELECT. For product writes, use the two Edge APIs and the repo's reviewed server routines, rather than changing rows directly in the SQL editor. For example, a status edit in a step table cannot safely stand in for a device event, reservation and state transition.

## AquaFeed public tables

| Table | What it stores and how it works | How to use it |
| --- | --- | --- |
| `public.devices` | One row per feeder. Stores protocol and firmware identity, simulator flag, capability JSON and revision, shared label/location, and desired/applied configuration pointers. | Check whether a feeder is simulated or metric-capable and compare desired with applied revisions. Update settings and metadata through the app API. |
| `public.device_access` | Device and installation membership keyed by `(device_id, installation_id)`. Device login grants access and revocation blocks new protected requests. Historical label columns remain while shared metadata lives in `devices`. | Diagnose why one phone can or cannot see a feeder. Use pairing and revocation routes for changes. |
| `public.device_config_revisions` | Full requested configuration by device and revision. Includes the request ID, revision base, state and last application result. Negotiated snapshots store the nullable oxygen reporting interval in the JSON snapshot. | Compare the rows selected by the desired and applied pointers. Save a new request through the configuration API and verify exact ACK through device sync. |
| `public.device_config_schedules` | Materialized schedule targets for a revision, one row per nozzle target in each schedule. A Both schedule shares one schedule ID across two targets. | Inspect enabled targets, doses and timezone for the applied revision. Edit through the full configuration flow. |
| `public.device_config_schedule_slots` | Enabled schedule slots per revision, nozzle, weekday and wall-clock time. A uniqueness constraint catches overlapping slots for one nozzle. | Trace a same-nozzle scheduling conflict. Different nozzles can share a slot and are executed sequentially. |
| `public.device_schedule_identities` | Stable device-scoped schedule UUIDs across edited revisions. Targets and occurrence rows reference this identity. | Follow the same schedule across configuration changes. Keep its existing ID when editing it through the app. |
| `public.device_schedule_tombstones` | Retired schedule UUIDs. Keeps deleted identities from being reintroduced or reassigned by later config writes. | Diagnose a reused/deleted-ID rejection. A genuinely new schedule needs its own ID. |
| `public.device_state` | One row per device with last authenticated contact, live sync sequence, legacy sample pointer and lockout state. References the sequence that caused a lockout when applicable. | Investigate connectivity apart from sensor freshness. Inspect referenced run evidence before any supported recovery. |
| `public.device_telemetry` | Legacy combined samples keyed by device, boot, and sequence, with one measured time and separate DO/stock quality. Includes original input/receipt fields for replay checks. | Inspect older readings or legacy-mode devices. Use negotiated monitoring history for a unified timeline. |
| `public.device_metric_observations` | Independent observations keyed by device, metric, boot, and sample sequence. Retains input, original measured/captured times, canonical observed time and basis, receipt time and quality. | Trace missing readings, replays or measurement versus receipt time. Use the app history API for normalized chronological results. |
| `public.device_metric_current` | One pointer per device and metric to its current accepted live observation. The live sequence fences older updates. Historical uploads never move this pointer. | Join to `device_metric_observations` using all four identity columns to see the current DO and shared-stock observations. |
| `public.device_resource_versions` | One row per device with resource revision counters used by the private `device:<uuid>:updates` topic. | Diagnose which resource changed. On a hint, reread the affected authorized endpoint and reconcile revisions on reconnect. |
| `public.feed_sequences` | One manual or scheduled run per device/sequence ID. Includes request keys, admission and start deadline, aggregate status, unresolved and lockout facts. | Find a command by its saved idempotency key in the app API and read its targets, steps and events. The sequence can exist before anything moves. |
| `public.feed_sequence_targets` | Immutable ordered requested doses for each sequence, keyed by step index. Each nozzle can occur once in that sequence. | Verify which nozzles and doses were requested. Use the matching step rows for results. |
| `public.feed_steps` | Execution result for each target, including timestamps, outcome, requested dose, estimated and measured grams, and measurement quality. | Diagnose a single nozzle. Use `measured_dispensed_g` with quality when making a claim about actual dispensing. |
| `public.device_events` | Durable run event stream by device, sequence, and event sequence number, with validated type, target reference and payload. | Read in event sequence order when diagnosing retries or incomplete execution. Device sync submits new events. Preserve their identity when retrying. |
| `public.device_execution_reservations` | Acquired/released reservation for a feeder sequence. An unresolved operation can keep the reservation and block another feed. | Trace device-busy or lockout behavior from the reservation to its originating sequence. Use the supported recovery path. |
| `public.scheduled_occurrences` | A schedule occurrence identified by device, schedule, and local date. Keeps its sequence and outcome so a retry cannot create a second occurrence. | Trace accepted, skipped or completed offline schedules using the applied timezone and original occurrence date. |
| `public.alert_events` | Shared immutable telemetry or feeding alert facts. References legacy sample, independent observation or run sequence as applicable. | Use the notifications API for installation-specific alert display. Investigate unexpected alerts by following the source and applied limits. |

## AquaFeed private tables

| Table | What it stores and how it works | How to use it |
| --- | --- | --- |
| `private.device_credentials` | One machine-credential verifier per device, with revocation metadata. Device authentication checks it on protected calls. | Owner manages credential provisioning or rotation through the approved operator flow. Treat verifier content as private. |
| private.device_logins | One unique lowercase login name and password verifier per configured feeder UUID. | Keep private. Changing shared display metadata has no effect on sign-in. |
| `private.api_rate_windows` | Rate-limit counter by endpoint and subject within a window. | Check the rate-limit policy and retry timing if a login is throttled. The API updates the counter. |
| `private.security_audit_events` | Security action records such as access grants and revocations, with device, installation and timestamp. | Use for authorized operator investigation of sign-in and access problems. |
| `private.device_alert_state` | Threshold state per feeder and alert kind, with the identity of its last qualifying sample. Supports crossing detection and deduplication. | Trace why an outside-limit reading did or did not raise a new alert. The backend advances this state using valid evidence. |
| `private.installation_alert_event_state` | Per-installation read/dismiss timestamps for an individual event. | Use the alert action endpoint to change one phone's state. Inspect this layer if shared alert facts are correct but one phone's view differs. |
| `private.installation_alert_bulk_state` | Per-installation read/dismiss cutoff pairs using event timestamp and event ID. | Diagnose mark-all or dismiss-all without modifying the shared alert event. Use the bulk alert actions route. |
| `private.installation_push_tokens` | Expo push registration for an installation, with platform, EAS project and token generation. | Use authenticated token registration/revocation. For diagnostics check status and generation through approved tools without printing token content. |
| `private.alert_push_deliveries` | Queue record for one alert/installation pair, with retries, leases, ticket/receipt tracking, expiry and errors. | Trace whether a push was queued, attempted, accepted by the provider or held after an uncertain send. A ticket does not prove that a phone displayed the notification. |
| `private.alert_push_sender_state` | Singleton sender pause flag, reason and change time. | Check whether queue processing is paused through the approved operator procedure. Use this alongside delivery state. |

## CLI recipes

Run from the packaged `AquaFeedPro` directory or the pinned checkout with the operator's CLI login. The following examples target Supabase CLI 3.5.0. [Current CLI reference](https://supabase.com/docs/reference/cli/introduction).

```powershell
$projectRef = 'giilhohmrytpgyeyysir'
supabase db query --remote=$projectRef --read-only -f docs/hardware-handoff/inspect-supabase-catalog.sql
supabase db query --remote=$projectRef --read-only 'select version, name from supabase_migrations.schema_migrations order by version'
supabase functions list --remote=$projectRef
```

For the approved synthetic fixture, compare its current pointers with the original reading evidence. This query selects a bounded set of application fields. Use app APIs from phone and Pi, and reserve catalog or SQL access for an authorized operator.

```sql
select c.metric, o.sample_sequence, o.quality, o.time_basis,
       o.measured_at, o.captured_at, o.observed_at, o.received_at
from public.device_metric_current c
join public.device_metric_observations o
  using (device_id, metric, boot_id, sample_sequence)
where c.device_id = '22222222-2222-4222-8222-222222222222'
order by c.metric;
```

Save that query to a local SQL file and pass it through the same `db query -f` command when investigating a reading. The catalog method also works for confirming keys and column types before writing a new read query. Prefer narrow columns and a device ID filter. The catalog and source verification for this handoff did not query private token, verifier, user or Vault contents.

## Supabase-managed tables and views

These names come from the same live catalog. Use the supported service API, SDK or Dashboard for service data. Managed relation names and rolling partition dates can change. [Managed schemas](https://supabase.com/changelog/34270-restricting-access-on-auth-storage-and-realtime-schemas-on-april-21-2025).

### Auth

The application references `auth.users.id` as the installation identity. Use the Auth SDK for sign-in and sessions, the Auth Dashboard or authorized admin API for administration, and the Auth configuration tools for SSO and MFA. [Supabase Auth architecture](https://supabase.com/docs/guides/auth/architecture).

| Table | Role |
| --- | --- |
| `auth.users` | Supabase accounts including anonymous app installations. |
| `auth.identities` | Authentication-provider identities linked to users. |
| `auth.sessions` | Sign-in session lifecycle and assurance context. |
| `auth.refresh_tokens` | Refresh-token rotation and revocation records associated with sessions. |
| `auth.instances` | Auth service instance metadata. |
| `auth.audit_log_entries` | Authentication audit entries for operator investigation. |
| `auth.schema_migrations` | Auth service schema version ledger. |
| `auth.flow_state` | Transient Auth sign-in flow state, such as OAuth/PKCE exchanges. |
| `auth.one_time_tokens` | Expiring token state for one-time account actions. |
| `auth.custom_oauth_providers` | Auth service configuration for custom OAuth sign-in providers. |
| `auth.oauth_clients` | Registered clients for Supabase's OAuth server feature. |
| `auth.oauth_client_states` | Transient OAuth client exchange state. |
| `auth.oauth_authorizations` | OAuth authorization flow and authorization-code state. |
| `auth.oauth_consents` | User consent for OAuth clients and scopes. |
| `auth.mfa_factors` | Factors enrolled by users. |
| `auth.mfa_challenges` | Challenge state used in proving possession of an MFA factor. |
| `auth.mfa_amr_claims` | Authentication method references tied to sessions for assurance claims. |
| `auth.mfa_recovery_code_sets` | Sets of backup recovery codes issued for MFA recovery. |
| `auth.mfa_recovery_codes` | Individual recovery code records and use state. |
| `auth.sso_providers` | SSO provider registrations. |
| `auth.sso_domains` | Maps sign-in domains to SSO providers. |
| `auth.saml_providers` | SAML identity-provider settings. |
| `auth.saml_relay_states` | Temporary state for resuming a SAML flow. |
| `auth.scim_tokens` | SCIM provisioning authorization state. |
| `auth.scim_users` | SCIM directory user records used in provisioning integration. |
| `auth.webauthn_challenges` | Temporary WebAuthn challenge state. |
| `auth.webauthn_credentials` | Registered WebAuthn credentials and related metadata. |

### Storage

Use the Storage API to list, upload and remove files, or to manage buckets. Storage tables record metadata and service state. Storage object bytes are handled by the Storage service. [Storage schema design](https://supabase.com/docs/guides/storage/schema/design).

| Table | Role |
| --- | --- |
| `storage.buckets` | Bucket names, access and upload configuration. |
| `storage.objects` | Names and metadata of objects stored in buckets. |
| `storage.buckets_analytics` | Analytics bucket metadata. |
| `storage.buckets_vectors` | Vector bucket metadata. |
| `storage.vector_indexes` | Index metadata for vector buckets. |
| `storage.bucket_lifecycle_states` | Internal bucket lifecycle operation state. |
| `storage.lifecycle_abandoned_artifacts` | Internal tracking of abandoned artifacts for lifecycle cleanup. |
| `storage.s3_multipart_uploads` | Active S3 multipart upload records. |
| `storage.s3_multipart_uploads_parts` | Parts registered for active multipart uploads. |
| `storage.migrations` | Storage service schema version ledger. |

### Realtime, migrations, Vault and extensions

| Relation | Role and supported use |
| --- | --- |
| `realtime.messages` | Parent of the database Broadcast message store. Applications subscribe to Realtime channels. AquaFeed validates active device access for the private topic and rereads via API. |
| `realtime.messages_2026_12_03`, `realtime.messages_2026_12_04`, `realtime.messages_2026_12_05`, `realtime.messages_2026_12_06`, `realtime.messages_2026_12_07`, `realtime.messages_2026_12_08` | Six dated storage shards of the same Broadcast message table seen during inspection. Use the parent relation for catalog/policy inspection and the Realtime API for app reads. |
| `realtime.subscription` | Internal Postgres Changes subscription bookkeeping. Use the Realtime client to subscribe. |
| `realtime.schema_migrations` | Realtime service schema version ledger. |
| `supabase_migrations.schema_migrations` | Project migration ledger. Read version/name to compare hosted history with source filenames. See [the observed ID differences](SOURCE-SCAN.md#hosted-observations). |
| `vault.secrets` | Encrypted secrets behind Supabase Vault. Use Vault tooling under the project's access controls. |
| `vault.decrypted_secrets` (view) | Privileged plaintext-read interface for authorized database consumers. Keep its contents out of diagnostics and handoffs. |
| `extensions.pg_stat_statements` (view) | Aggregated SQL execution statistics for authorized database performance work. |
| `extensions.pg_stat_statements_info` (view) | Reset and bookkeeping information for those statement statistics. |

References for managed workflows include [Realtime Broadcast](https://supabase.com/docs/guides/realtime/broadcast), [Supabase Vault](https://supabase.com/docs/guides/database/vault) and [PostgreSQL statement statistics](https://www.postgresql.org/docs/17/pgstatstatements.html).
