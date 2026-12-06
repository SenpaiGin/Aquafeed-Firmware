import { requestAppApi } from "./device-access";
import { normalizeUtcTimestamp } from "./device-access-state";
import {
  parseConfigurationRead,
  type ConfigurationRead,
  type ConfigurationValues,
} from "./schedules";
import { philippineDayBounds } from "./monitoring-time";

export const oxygenReportIntervals = [
  15, 30, 60, 3600, 7200, 14400, 28800,
] as const;

export function metricReportState(
  nowMs: number,
  lastReceivedAt: string | null,
  intervalSeconds: number | null,
): "waiting" | "on_schedule" | "overdue" | "unknown" {
  if (
    !Number.isFinite(nowMs) ||
    typeof intervalSeconds !== "number" ||
    !oxygenReportIntervals.includes(
      intervalSeconds as (typeof oxygenReportIntervals)[number],
    )
  )
    return "unknown";
  if (lastReceivedAt === null) return "waiting";
  const received = Date.parse(lastReceivedAt);
  if (!Number.isFinite(received) || received > nowMs) return "unknown";
  return nowMs >
    received + (intervalSeconds + Math.max(30, intervalSeconds * 0.1)) * 1000
    ? "overdue"
    : "on_schedule";
}

export function reportingConfigurationLabels(
  configuration: ConfigurationRead | null,
  verified: boolean,
): { applied: string; requested: string } {
  if (!verified || !configuration)
    return { applied: "Not yet verified", requested: "Not yet verified" };
  const intervalText = (value: number | null | undefined) =>
    value === undefined
      ? "Not yet verified"
      : value === null
        ? "Not configured"
        : value < 3600
          ? `${value} seconds`
          : `${value / 3600} ${value === 3600 ? "hour" : "hours"}`;
  return {
    applied: configuration.applied_snapshot
      ? intervalText(
          configuration.applied_snapshot.oxygen_report_interval_seconds,
        )
      : "No applied configuration",
    requested: configuration.desired_snapshot
      ? intervalText(
          configuration.desired_snapshot.oxygen_report_interval_seconds,
        )
      : "No pending request",
  };
}

export type SensorQuality = "valid" | "unavailable" | "uncalibrated" | "error";
export type Freshness = "fresh" | "stale" | "unknown";
export type GraphWindow = "1h" | "6h" | "24h";

export type CurrentTelemetry = {
  boot_id: string;
  sequence: number;
  live_sequence: number;
  measured_at: string | null;
  time_quality: "synced" | "rtc" | "uncertain" | "invalid";
  do_mg_l: number | null;
  do_quality: SensorQuality;
  feed_remaining_g: number | null;
  feed_percent: number | null;
  feed_quality: SensorQuality;
  calibration_revision: number | null;
  received_at: string;
  sample_age_seconds: number | null;
  ingestion_age_seconds: number;
  do_freshness: Freshness;
  feed_freshness: Freshness;
};

export type MonitoringSnapshot = {
  request_id: string;
  device_id: string;
  server_time: string;
  profile: {
    firmware_version: string;
    protocol_major: 2;
    capabilities_revision: number;
    capabilities: {
      do_monitoring: boolean;
      feed_remaining_monitoring: boolean;
      feed_capacity_g: number | null;
    };
    is_simulated: boolean;
  };
  contact: {
    authenticated_at: string | null;
    age_seconds: number | null;
    freshness: Freshness;
  };
  configuration: {
    desired_revision: number | null;
    applied_revision: number | null;
    pending_revision: number | null;
    last_attempt_status: "pending" | "applied" | "rejected" | null;
    error_code: string | null;
  };
  latest_sample: CurrentTelemetry | null;
  display_policy: {
    kind: "planning_display_policy";
    device_offline_after_seconds: 45;
    metric_outdated_after_seconds: 30;
    foreground_refresh_after_seconds: 15;
  };
};

export function feedCapacityForDisplay(
  snapshot: MonitoringSnapshot | null | undefined,
  cachedCapacityG: number | null,
): number | null {
  return snapshot
    ? snapshot.profile.capabilities.feed_capacity_g
    : cachedCapacityG;
}

export type DoGraphBucket = {
  observed_at?: string | null;
  captured_at?: string | null;
  source_identity?: string | null;
  time_basis?: "measured" | "captured" | "unknown";
  bucket_start: string;
  bucket_end: string;
  measured_at: string | null;
  received_at: string | null;
  do_mg_l: number | null;
  do_quality: SensorQuality | null;
  gap_reason:
    | "no_sample"
    | "unsupported"
    | "untrusted_time"
    | "unavailable"
    | "uncalibrated"
    | "error"
    | null;
  sample_count: number;
};

export type DoGraph = {
  request_id: string;
  device_id: string;
  server_time: string;
  window: GraphWindow;
  window_start: string;
  window_end: string;
  requested_count: number;
  returned_count: number;
  sample_count: number;
  valid_sample_count: number;
  invalid_time_sample_count: number;
  gap_count: number;
  samples: DoGraphBucket[];
  display_policy: MonitoringSnapshot["display_policy"];
};

export function freshnessAfterElapsed(
  freshness: Freshness,
  ageSeconds: number | null,
  elapsedSeconds: number,
  staleAfterSeconds: number,
): Freshness {
  if (freshness !== "fresh") return freshness;
  if (ageSeconds === null) return "unknown";
  return ageSeconds + Math.max(0, elapsedSeconds) < staleAfterSeconds
    ? "fresh"
    : "stale";
}

export function graphForWindow(
  graph: DoGraph | null | undefined,
  window: GraphWindow,
) {
  return graph?.window === window ? graph : null;
}

export type DoGraphShape = {
  paths: string[];
  areas: string[];
  dots: { x: number; y: number }[];
};

/** Smooth line through the valid readings. A gap breaks the line; a reading with a gap on both sides is a dot. */
export function buildDoGraphShape(
  samples: DoGraphBucket[],
  width: number,
  height: number,
  maxValue: number,
): DoGraphShape {
  const shape: DoGraphShape = { paths: [], areas: [], dots: [] };
  if (
    samples.length < 2 ||
    samples.length > 100 ||
    width <= 0 ||
    height <= 0 ||
    maxValue <= 0
  )
    return shape;
  const step = width / (samples.length - 1);
  const round = (value: number) => Math.round(value * 100) / 100;
  let run: { x: number; y: number }[] = [];
  const flush = () => {
    if (run.length === 1) shape.dots.push(run[0]);
    if (run.length > 1) {
      // Monotone cubic (Fritsch-Carlson): the curve never rises above or dips below the two readings it joins.
      const slope = run
        .slice(1)
        .map((point, index) => (point.y - run[index].y) / step);
      const tangent = run.map((_, index) => {
        const before = slope[index - 1];
        const after = slope[index];
        if (before === undefined) return after;
        if (after === undefined) return before;
        return before * after <= 0
          ? 0
          : (2 * before * after) / (before + after);
      });
      let d = `M${round(run[0].x)} ${round(run[0].y)}`;
      for (let index = 1; index < run.length; index += 1) {
        const from = run[index - 1];
        const to = run[index];
        d += ` C${round(from.x + step / 3)} ${round(from.y + (tangent[index - 1] * step) / 3)} ${round(to.x - step / 3)} ${round(to.y - (tangent[index] * step) / 3)} ${round(to.x)} ${round(to.y)}`;
      }
      shape.paths.push(d);
      shape.areas.push(
        `${d} L${round(run[run.length - 1].x)} ${round(height)} L${round(run[0].x)} ${round(height)} Z`,
      );
    }
    run = [];
  };
  samples.forEach((sample, index) => {
    if (sample.do_quality === "valid" && sample.do_mg_l !== null)
      run.push({
        x: index * step,
        y: height * (1 - Math.min(maxValue, sample.do_mg_l) / maxValue),
      });
    else flush();
  });
  flush();
  return shape;
}

const uuidPattern =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const timestampPattern = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z$/;
const qualities: SensorQuality[] = [
  "valid",
  "unavailable",
  "uncalibrated",
  "error",
];
const freshnesses: Freshness[] = ["fresh", "stale", "unknown"];

function object(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function onlyKeys(value: Record<string, unknown>, keys: string[]) {
  return Object.keys(value).every((key) => keys.includes(key));
}

function timestamp(value: unknown): value is string {
  return (
    typeof value === "string" &&
    timestampPattern.test(value) &&
    normalizeUtcTimestamp(value) !== null
  );
}

// Call only after UTC calendar validation; Date.parse would discard source microseconds.
function compareUtcInstants(left: string, right: string): number {
  const [leftSecond, leftFraction = ""] = left.slice(0, -1).split(".");
  const [rightSecond, rightFraction = ""] = right.slice(0, -1).split(".");
  const width = Math.max(leftFraction.length, rightFraction.length);
  const a = leftSecond + "." + leftFraction.padEnd(width, "0");
  const b = rightSecond + "." + rightFraction.padEnd(width, "0");
  return a < b ? -1 : a > b ? 1 : 0;
}

function count(value: unknown, max = Number.MAX_SAFE_INTEGER): value is number {
  return (
    typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value >= 0 &&
    value <= max
  );
}

function nullableAge(value: unknown): value is number | null {
  return value === null || count(value);
}

function nullableNumber(value: unknown): value is number | null {
  return (
    value === null ||
    (typeof value === "number" && Number.isFinite(value) && value >= 0)
  );
}

function nullablePositiveNumber(value: unknown): value is number | null {
  return (
    value === null ||
    (typeof value === "number" && Number.isFinite(value) && value > 0)
  );
}

function validFreshness(value: unknown): value is Freshness {
  return freshnesses.includes(value as Freshness);
}

function validDisplayPolicy(
  value: unknown,
): value is MonitoringSnapshot["display_policy"] {
  const policy = object(value);
  return (
    !!policy &&
    onlyKeys(policy, [
      "kind",
      "device_offline_after_seconds",
      "metric_outdated_after_seconds",
      "foreground_refresh_after_seconds",
    ]) &&
    policy.kind === "planning_display_policy" &&
    policy.device_offline_after_seconds === 45 &&
    policy.metric_outdated_after_seconds === 30 &&
    policy.foreground_refresh_after_seconds === 15
  );
}

function parseCurrentTelemetry(value: unknown): CurrentTelemetry | null {
  const sample = object(value);
  if (
    !sample ||
    !onlyKeys(sample, [
      "boot_id",
      "sequence",
      "live_sequence",
      "measured_at",
      "time_quality",
      "do_mg_l",
      "do_quality",
      "feed_remaining_g",
      "feed_percent",
      "feed_quality",
      "calibration_revision",
      "received_at",
      "sample_age_seconds",
      "ingestion_age_seconds",
      "do_freshness",
      "feed_freshness",
    ]) ||
    typeof sample.boot_id !== "string" ||
    !uuidPattern.test(sample.boot_id) ||
    !count(sample.sequence) ||
    !count(sample.live_sequence) ||
    sample.sequence !== sample.live_sequence ||
    !(sample.measured_at === null || timestamp(sample.measured_at)) ||
    !["synced", "rtc", "uncertain", "invalid"].includes(
      String(sample.time_quality),
    ) ||
    !(sample.time_quality === "invalid"
      ? sample.measured_at === null
      : sample.measured_at !== null) ||
    !qualities.includes(sample.do_quality as SensorQuality) ||
    !nullableNumber(sample.do_mg_l) ||
    (sample.do_quality === "valid"
      ? typeof sample.do_mg_l !== "number"
      : sample.do_mg_l !== null) ||
    !qualities.includes(sample.feed_quality as SensorQuality) ||
    !nullableNumber(sample.feed_remaining_g) ||
    !nullableNumber(sample.feed_percent) ||
    (sample.feed_percent !== null && sample.feed_percent > 100) ||
    (sample.feed_quality === "valid"
      ? typeof sample.feed_remaining_g !== "number" ||
        typeof sample.feed_percent !== "number" ||
        !count(sample.calibration_revision, 2147483647) ||
        sample.calibration_revision < 1
      : sample.feed_remaining_g !== null ||
        sample.feed_percent !== null ||
        sample.calibration_revision !== null) ||
    !timestamp(sample.received_at) ||
    !nullableAge(sample.sample_age_seconds) ||
    !count(sample.ingestion_age_seconds) ||
    !validFreshness(sample.do_freshness) ||
    !validFreshness(sample.feed_freshness)
  )
    return null;
  return sample as unknown as CurrentTelemetry;
}

export function parseMonitoringSnapshot(
  value: unknown,
  requestId: string,
  deviceId: string,
): MonitoringSnapshot | null {
  const snapshot = object(value);
  const profile = object(snapshot?.profile);
  const profileCapabilities = object(profile?.capabilities);
  const contact = object(snapshot?.contact);
  const configuration = object(snapshot?.configuration);
  const sample =
    snapshot?.latest_sample === null
      ? null
      : parseCurrentTelemetry(snapshot?.latest_sample);
  const rawFeedCapacityG = profileCapabilities?.feed_capacity_g;
  const invalidFeedCapacity =
    rawFeedCapacityG !== null &&
    rawFeedCapacityG !== undefined &&
    !nullablePositiveNumber(rawFeedCapacityG);
  const feedCapacityG = invalidFeedCapacity
    ? null
    : ((rawFeedCapacityG ?? null) as number | null);
  const invalidFeedSample =
    sample?.feed_quality === "valid" &&
    (invalidFeedCapacity ||
      (typeof feedCapacityG === "number" &&
        typeof sample.feed_remaining_g === "number" &&
        typeof sample.feed_percent === "number" &&
        (sample.feed_remaining_g > feedCapacityG ||
          Math.abs(
            sample.feed_percent -
              Math.round((sample.feed_remaining_g / feedCapacityG) * 10000) /
                100,
          ) > 0.05)));
  const normalizedSample = invalidFeedSample
    ? {
        ...sample,
        feed_remaining_g: null,
        feed_percent: null,
        feed_quality: "error" as const,
        calibration_revision: null,
        feed_freshness: "unknown" as const,
      }
    : sample;
  const validRevision = (item: unknown) => item === null || count(item);
  if (
    !snapshot ||
    !onlyKeys(snapshot, [
      "request_id",
      "device_id",
      "server_time",
      "profile",
      "contact",
      "configuration",
      "latest_sample",
      "display_policy",
    ]) ||
    snapshot.request_id !== requestId ||
    snapshot.device_id !== deviceId ||
    !timestamp(snapshot.server_time) ||
    !validDisplayPolicy(snapshot.display_policy) ||
    !profile ||
    typeof profile.firmware_version !== "string" ||
    profile.firmware_version.length < 1 ||
    profile.protocol_major !== 2 ||
    !count(profile.capabilities_revision) ||
    profile.capabilities_revision < 1 ||
    typeof profile.is_simulated !== "boolean" ||
    !profileCapabilities ||
    typeof profileCapabilities.do_monitoring !== "boolean" ||
    typeof profileCapabilities.feed_remaining_monitoring !== "boolean" ||
    profileCapabilities.feed_capacity_g === undefined ||
    !contact ||
    !(
      contact.authenticated_at === null || timestamp(contact.authenticated_at)
    ) ||
    !nullableAge(contact.age_seconds) ||
    !validFreshness(contact.freshness) ||
    !configuration ||
    !validRevision(configuration.desired_revision) ||
    !validRevision(configuration.applied_revision) ||
    !validRevision(configuration.pending_revision) ||
    !(
      configuration.last_attempt_status === null ||
      ["pending", "applied", "rejected"].includes(
        String(configuration.last_attempt_status),
      )
    ) ||
    !(
      configuration.error_code === null ||
      typeof configuration.error_code === "string"
    ) ||
    (snapshot.latest_sample !== null && !sample)
  )
    return null;
  return {
    ...snapshot,
    profile: {
      ...profile,
      capabilities: { ...profileCapabilities, feed_capacity_g: feedCapacityG },
    },
    latest_sample: normalizedSample,
  } as unknown as MonitoringSnapshot;
}

function parseGraphBucket(value: unknown): DoGraphBucket | null {
  const bucket = object(value);
  if (
    !bucket ||
    !onlyKeys(bucket, [
      "bucket_start",
      "bucket_end",
      "measured_at",
      "received_at",
      "do_mg_l",
      "do_quality",
      "gap_reason",
      "sample_count",
    ]) ||
    !timestamp(bucket.bucket_start) ||
    !timestamp(bucket.bucket_end) ||
    !(bucket.measured_at === null || timestamp(bucket.measured_at)) ||
    !(bucket.received_at === null || timestamp(bucket.received_at)) ||
    !nullableNumber(bucket.do_mg_l) ||
    !(
      bucket.do_quality === null ||
      qualities.includes(bucket.do_quality as SensorQuality)
    ) ||
    !count(bucket.sample_count) ||
    (bucket.do_quality === "valid"
      ? typeof bucket.do_mg_l !== "number" || bucket.gap_reason !== null
      : bucket.do_mg_l !== null || typeof bucket.gap_reason !== "string")
  )
    return null;
  if (
    bucket.gap_reason !== null &&
    ![
      "no_sample",
      "unsupported",
      "untrusted_time",
      "unavailable",
      "uncalibrated",
      "error",
    ].includes(String(bucket.gap_reason))
  )
    return null;
  return bucket as unknown as DoGraphBucket;
}

export function parseDoGraph(
  value: unknown,
  requestId: string,
  deviceId: string,
  window: GraphWindow,
): DoGraph | null {
  const graph = object(value);
  const samples = Array.isArray(graph?.samples)
    ? graph.samples.map(parseGraphBucket)
    : null;
  if (
    !graph ||
    !onlyKeys(graph, [
      "request_id",
      "device_id",
      "server_time",
      "window",
      "window_start",
      "window_end",
      "requested_count",
      "returned_count",
      "sample_count",
      "valid_sample_count",
      "invalid_time_sample_count",
      "gap_count",
      "samples",
      "display_policy",
    ]) ||
    graph.request_id !== requestId ||
    graph.device_id !== deviceId ||
    graph.window !== window ||
    !timestamp(graph.server_time) ||
    !timestamp(graph.window_start) ||
    !timestamp(graph.window_end) ||
    !count(graph.requested_count, 100) ||
    graph.requested_count < 1 ||
    !count(graph.returned_count, 100) ||
    !count(graph.sample_count) ||
    !count(graph.valid_sample_count) ||
    !count(graph.invalid_time_sample_count) ||
    !count(graph.gap_count, 100) ||
    !Array.isArray(samples) ||
    samples.length !== graph.returned_count ||
    samples.length !== graph.requested_count ||
    samples.length > 100 ||
    samples.some((item) => item === null) ||
    !validDisplayPolicy(graph.display_policy) ||
    graph.valid_sample_count > graph.sample_count ||
    Date.parse(graph.window_end) <= Date.parse(graph.window_start) ||
    samples.filter((item) => item!.gap_reason !== null).length !==
      graph.gap_count
  )
    return null;
  return graph as unknown as DoGraph;
}

function normalizedTimestamp(
  value: unknown,
  nullable: boolean,
): string | null | undefined {
  if (value === null && nullable) return null;
  return normalizeUtcTimestamp(value) ?? undefined;
}

export function normalizeMonitoringRpcTimestamps(
  value: unknown,
  kind: "snapshot" | "graph",
): unknown | null {
  const source = object(value);
  if (!source) return null;
  const serverTime = normalizedTimestamp(source.server_time, false);
  if (serverTime === undefined) return null;
  if (kind === "snapshot") {
    const contact = object(source.contact);
    if (!contact) return null;
    const authenticatedAt = normalizedTimestamp(contact.authenticated_at, true);
    if (authenticatedAt === undefined) return null;
    const latest =
      source.latest_sample === null ? null : object(source.latest_sample);
    if (source.latest_sample !== null && !latest) return null;
    const measuredAt = latest
      ? normalizedTimestamp(latest.measured_at, true)
      : null;
    const receivedAt = latest
      ? normalizedTimestamp(latest.received_at, false)
      : null;
    if (measuredAt === undefined || receivedAt === undefined) return null;
    return {
      ...source,
      server_time: serverTime,
      contact: { ...contact, authenticated_at: authenticatedAt },
      latest_sample: latest
        ? { ...latest, measured_at: measuredAt, received_at: receivedAt }
        : null,
    };
  }
  if (!Array.isArray(source.samples) || source.samples.length > 100)
    return null;
  const samples = source.samples.map((item) => {
    const bucket = object(item);
    if (!bucket) return null;
    const bucketStart = normalizedTimestamp(bucket.bucket_start, false);
    const bucketEnd = normalizedTimestamp(bucket.bucket_end, false);
    const measuredAt = normalizedTimestamp(bucket.measured_at, true);
    const receivedAt = normalizedTimestamp(bucket.received_at, true);
    if (
      bucketStart === undefined ||
      bucketEnd === undefined ||
      measuredAt === undefined ||
      receivedAt === undefined
    )
      return null;
    return {
      ...bucket,
      bucket_start: bucketStart,
      bucket_end: bucketEnd,
      measured_at: measuredAt,
      received_at: receivedAt,
    };
  });
  if (samples.some((item) => item === null)) return null;
  const windowStart = normalizedTimestamp(source.window_start, false);
  const windowEnd = normalizedTimestamp(source.window_end, false);
  if (windowStart === undefined || windowEnd === undefined) return null;
  return {
    ...source,
    server_time: serverTime,
    window_start: windowStart,
    window_end: windowEnd,
    samples,
  };
}

function headers(requestId: string) {
  return { "X-Protocol-Major": "2", "X-Request-Id": requestId };
}

export async function readMonitoringSnapshot(
  installationId: string,
  deviceId: string,
) {
  const requestId = crypto.randomUUID();
  const value = await requestAppApi(
    installationId,
    `/devices/${deviceId}/monitoring`,
    "GET",
    undefined,
    headers(requestId),
  );
  const normalized = normalizeMonitoringRpcTimestamps(value, "snapshot");
  const snapshot = parseMonitoringSnapshot(normalized, requestId, deviceId);
  if (!snapshot)
    throw new Error("The feeder returned invalid monitoring data.");
  return snapshot;
}

export type MetricReading = {
  observation: {
    metric: "do" | "feed";
    boot_id: string;
    sequence: number;
    measured_at: string | null;
    captured_at: string | null;
    time_quality: "synced" | "rtc" | "uncertain" | "invalid";
    quality: SensorQuality;
    do_mg_l: number | null;
    feed_remaining_g: number | null;
    feed_percent: number | null;
    calibration_revision: number | null;
  };
  stable_identity: string;
  observed_at: string | null;
  time_basis: "measured" | "captured" | "unknown";
  received_at: string;
};
export type MetricResource = {
  latest: MetricReading | null;
  time_basis: "measured" | "captured" | "unknown";
  age_seconds: number | null;
  quality: SensorQuality;
};
export type MetricSnapshot = {
  request_id: string;
  device_id: string;
  server_time: string;
  contact: { last_seen_at: string | null; online: boolean };
  configuration: import("./schedules").ConfigurationRead;
  resources: { do: MetricResource; feed: MetricResource };
  revisions: Record<
    | "do"
    | "feed"
    | "history"
    | "configuration"
    | "feeding"
    | "contact"
    | "alerts",
    number
  >;
};

export function parseMetricSnapshot(
  value: unknown,
  requestId: string,
  deviceId: string,
): MetricSnapshot | null {
  const data = object(value),
    contact = object(data?.contact),
    resources = object(data?.resources),
    revisions = object(data?.revisions);
  if (
    !data ||
    !onlyKeys(data, [
      "request_id",
      "device_id",
      "server_time",
      "contact",
      "configuration",
      "resources",
      "revisions",
    ]) ||
    data.request_id !== requestId ||
    data.device_id !== deviceId ||
    !timestamp(data.server_time) ||
    !contact ||
    !onlyKeys(contact, ["last_seen_at", "online"]) ||
    !(contact.last_seen_at === null || timestamp(contact.last_seen_at)) ||
    typeof contact.online !== "boolean" ||
    !resources ||
    !onlyKeys(resources, ["do", "feed"]) ||
    !revisions ||
    !onlyKeys(revisions, [
      "do",
      "feed",
      "history",
      "configuration",
      "feeding",
      "contact",
      "alerts",
    ]) ||
    ![
      "do",
      "feed",
      "history",
      "configuration",
      "feeding",
      "contact",
      "alerts",
    ].every((key) => count(revisions[key]))
  )
    return null;
  const server = Date.parse(data.server_time);
  if (
    contact.last_seen_at !== null &&
    Date.parse(contact.last_seen_at as string) > server
  )
    return null;
  for (const metric of ["do", "feed"] as const) {
    const resource = object(resources[metric]);
    if (
      !resource ||
      !onlyKeys(resource, ["latest", "time_basis", "age_seconds", "quality"]) ||
      !qualities.includes(resource.quality as SensorQuality) ||
      !nullableNumber(resource.age_seconds)
    )
      return null;
    if (resource.latest === null) {
      if (
        resource.time_basis !== "unknown" ||
        resource.age_seconds !== null ||
        resource.quality !== "unavailable"
      )
        return null;
    } else {
      const read = parseMetricReading(resource.latest);
      if (
        !read ||
        read.observation.metric !== metric ||
        read.observation.quality !== resource.quality ||
        read.time_basis !== resource.time_basis ||
        Date.parse(read.received_at) > server ||
        (read.time_basis === "unknown"
          ? resource.age_seconds !== null
          : read.observed_at === null ||
            Date.parse(read.observed_at) > server ||
            typeof resource.age_seconds !== "number" ||
            Math.abs(
              resource.age_seconds -
                (server - Date.parse(read.observed_at)) / 1000,
            ) > 2)
      )
        return null;
    }
  }
  const configuration = parseConfigurationRead(data.configuration);
  if (
    !configuration ||
    [
      configuration.applied_snapshot,
      configuration.desired_snapshot,
      configuration.receipt?.snapshot,
    ].some(
      (item) => item && !Object.hasOwn(item, "oxygen_report_interval_seconds"),
    )
  )
    return null;
  return { ...data, configuration } as unknown as MetricSnapshot;
}

export async function readMetricSnapshot(
  installationId: string,
  deviceId: string,
): Promise<MetricSnapshot> {
  const requestId = crypto.randomUUID();
  const value = await requestAppApi(
    installationId,
    `/devices/${deviceId}/monitoring/metrics`,
    "GET",
    undefined,
    { ...headers(requestId), "X-Contract-Version": "2.8.0" },
  );
  const snapshot = parseMetricSnapshot(value, requestId, deviceId);
  if (!snapshot)
    throw new Error("The feeder returned invalid independent monitoring data.");
  return snapshot;
}

export type MetricHistoryFilters = {
  date?: string | null;
  metric: "all" | "do" | "feed";
  time: "known" | "unknown";
  cursor?: string | null;
};
export type MetricHistoryPage = {
  request_id: string;
  device_id: string;
  server_time: string;
  date: string | null;
  time: "known" | "unknown";
  metric: "all" | "do" | "feed";
  observations: MetricReading[];
  next_cursor: string | null;
};

export function parseMetricReading(value: unknown): MetricReading | null {
  const read = object(value),
    sample = object(read?.observation);
  const utc = (item: unknown) =>
    timestamp(item) && normalizeUtcTimestamp(item) !== null;
  if (
    !read ||
    !sample ||
    !onlyKeys(read, [
      "observation",
      "stable_identity",
      "observed_at",
      "time_basis",
      "received_at",
    ]) ||
    !onlyKeys(sample, [
      "metric",
      "boot_id",
      "sequence",
      "measured_at",
      "captured_at",
      "time_quality",
      "quality",
      "do_mg_l",
      "feed_remaining_g",
      "feed_percent",
      "calibration_revision",
    ]) ||
    typeof sample.metric !== "string" ||
    !["do", "feed"].includes(sample.metric) ||
    typeof sample.boot_id !== "string" ||
    !uuidPattern.test(sample.boot_id) ||
    !count(sample.sequence) ||
    !(sample.measured_at === null || utc(sample.measured_at)) ||
    !(sample.captured_at === null || utc(sample.captured_at)) ||
    typeof sample.time_quality !== "string" ||
    !["synced", "rtc", "uncertain", "invalid"].includes(sample.time_quality) ||
    (sample.time_quality === "invalid"
      ? sample.measured_at !== null
      : sample.measured_at === null) ||
    !qualities.includes(sample.quality as SensorQuality) ||
    !nullableNumber(sample.do_mg_l) ||
    !nullableNumber(sample.feed_remaining_g) ||
    !nullableNumber(sample.feed_percent) ||
    (sample.metric === "do"
      ? sample.feed_remaining_g !== null ||
        sample.feed_percent !== null ||
        sample.calibration_revision !== null ||
        (sample.quality === "valid"
          ? sample.do_mg_l === null
          : sample.do_mg_l !== null)
      : sample.do_mg_l !== null ||
        (sample.quality === "valid"
          ? sample.feed_remaining_g === null ||
            sample.feed_percent === null ||
            Number(sample.feed_percent) > 100 ||
            !count(sample.calibration_revision) ||
            sample.calibration_revision < 1
          : sample.feed_remaining_g !== null ||
            sample.feed_percent !== null ||
            sample.calibration_revision !== null)) ||
    !utc(read.received_at) ||
    typeof read.stable_identity !== "string"
  )
    return null;
  const suffix = `${sample.metric}:${sample.boot_id.toLowerCase()}:${sample.sequence}`;
  if (
    read.stable_identity.toLowerCase() !== `metric:${suffix}` &&
    read.stable_identity.toLowerCase() !== `legacy:${suffix}`
  )
    return null;
  if (read.time_basis === "unknown")
    return read.observed_at === null
      ? (read as unknown as MetricReading)
      : null;
  if (
    typeof read.time_basis !== "string" ||
    !["measured", "captured"].includes(read.time_basis) ||
    !utc(read.observed_at) ||
    (read.time_basis === "measured" &&
      !["synced", "rtc"].includes(String(sample.time_quality)))
  )
    return null;
  const original =
    sample[read.time_basis === "measured" ? "measured_at" : "captured_at"];
  const precise = (item: unknown) =>
    String(item).replace(
      /(?:\.(\d+))?Z$/,
      (_, fraction = "") => `.${fraction.replace(/0+$/, "")}Z`,
    );
  return utc(original) && precise(original) === precise(read.observed_at)
    ? (read as unknown as MetricReading)
    : null;
}

export async function readMetricHistory(
  installationId: string,
  deviceId: string,
  filters: MetricHistoryFilters,
): Promise<MetricHistoryPage> {
  const date = filters.date ?? null;
  if (filters.time === "known") philippineDayBounds(date ?? "");
  else if (date !== null)
    throw new Error("Unknown-time readings do not have an observation date.");
  const query = new URLSearchParams({
    metric: filters.metric,
    time: filters.time,
  });
  if (date) query.set("date", date);
  if (filters.cursor) query.set("cursor", filters.cursor);
  const requestId = crypto.randomUUID();
  const value = await requestAppApi(
    installationId,
    `/devices/${deviceId}/monitoring/readings?${query}`,
    "GET",
    undefined,
    { ...headers(requestId), "X-Contract-Version": "2.8.0" },
  );
  const page = object(value);
  const observations = Array.isArray(page?.observations)
    ? page.observations.map(parseMetricReading)
    : null;
  const bounds = date ? philippineDayBounds(date) : null;
  if (
    !page ||
    !onlyKeys(page, [
      "request_id",
      "device_id",
      "server_time",
      "date",
      "time",
      "metric",
      "observations",
      "next_cursor",
    ]) ||
    page.request_id !== requestId ||
    page.device_id !== deviceId ||
    !timestamp(page.server_time) ||
    page.date !== date ||
    page.time !== filters.time ||
    page.metric !== filters.metric ||
    !observations ||
    observations.length > 50 ||
    observations.some(
      (read) =>
        !read ||
        (filters.metric !== "all" &&
          read.observation.metric !== filters.metric) ||
        (filters.time === "unknown"
          ? read.time_basis !== "unknown"
          : read.time_basis === "unknown" ||
            !read.observed_at ||
            !bounds ||
            compareUtcInstants(read.observed_at, bounds.startUtc) < 0 ||
            compareUtcInstants(read.observed_at, bounds.endUtc) >= 0),
    ) ||
    !(
      page.next_cursor === null ||
      (typeof page.next_cursor === "string" &&
        /^[A-Za-z0-9_-]{1,1024}$/.test(page.next_cursor))
    )
  )
    throw new Error("The feeder returned invalid reading history.");
  return page as unknown as MetricHistoryPage;
}

export function parseMetricDoGraph(
  value: unknown,
  requestId: string,
  deviceId: string,
  window: GraphWindow,
): DoGraph | null {
  const graph = object(value);
  if (
    !graph ||
    !onlyKeys(graph, [
      "request_id",
      "device_id",
      "server_time",
      "window",
      "window_start",
      "window_end",
      "requested_count",
      "returned_count",
      "invalid_time_sample_count",
      "samples",
    ]) ||
    graph.request_id !== requestId ||
    graph.device_id !== deviceId ||
    graph.window !== window ||
    !timestamp(graph.server_time) ||
    !timestamp(graph.window_start) ||
    !timestamp(graph.window_end) ||
    compareUtcInstants(graph.window_start, graph.window_end) >= 0 ||
    !count(graph.requested_count, 100) ||
    graph.requested_count < 1 ||
    graph.returned_count !== graph.requested_count ||
    !count(graph.invalid_time_sample_count) ||
    !Array.isArray(graph.samples) ||
    graph.samples.length !== graph.returned_count
  )
    return null;
  const samples: DoGraphBucket[] = [];
  for (const value of graph.samples) {
    const bucket = object(value);
    if (
      !bucket ||
      !onlyKeys(bucket, [
        "bucket_start",
        "bucket_end",
        "observation",
        "sample_count",
      ]) ||
      !timestamp(bucket.bucket_start) ||
      !timestamp(bucket.bucket_end) ||
      !count(bucket.sample_count)
    )
      return null;
    const read =
      bucket.observation === null
        ? null
        : parseMetricReading(bucket.observation);
    if (
      bucket.observation !== null &&
      (!read ||
        read.observation.metric !== "do" ||
        read.time_basis === "unknown" ||
        !read.observed_at ||
        compareUtcInstants(read.observed_at, bucket.bucket_start) < 0 ||
        compareUtcInstants(read.observed_at, bucket.bucket_end) >= 0)
    )
      return null;
    const quality = read?.observation.quality ?? null;
    samples.push({
      bucket_start: bucket.bucket_start,
      bucket_end: bucket.bucket_end,
      observed_at: read?.observed_at ?? null,
      captured_at: read?.observation.captured_at ?? null,
      measured_at: read?.observation.measured_at ?? null,
      received_at: read?.received_at ?? null,
      do_mg_l: read?.observation.do_mg_l ?? null,
      do_quality: quality,
      gap_reason: quality === "valid" ? null : (quality ?? "no_sample"),
      sample_count: bucket.sample_count,
      source_identity: read?.stable_identity ?? null,
      time_basis: read?.time_basis ?? "unknown",
    });
  }
  return {
    ...graph,
    samples,
    sample_count: samples.reduce((sum, bucket) => sum + bucket.sample_count, 0),
    valid_sample_count: samples.filter(
      (bucket) => bucket.do_quality === "valid",
    ).length,
    gap_count: samples.filter((bucket) => bucket.gap_reason !== null).length,
    display_policy: {
      kind: "planning_display_policy",
      device_offline_after_seconds: 45,
      metric_outdated_after_seconds: 30,
      foreground_refresh_after_seconds: 15,
    },
  } as DoGraph;
}

export async function readDoGraph(
  installationId: string,
  deviceId: string,
  window: GraphWindow,
  signal?: AbortSignal,
) {
  const requestId = crypto.randomUUID();
  const value = await requestAppApi(
    installationId,
    `/devices/${deviceId}/monitoring/do?window=${window}`,
    "GET",
    undefined,
    { ...headers(requestId), "X-Contract-Version": "2.8.0" },
    undefined,
    signal,
  );
  const graph = parseMetricDoGraph(value, requestId, deviceId, window);
  if (!graph) throw new Error("The feeder returned an invalid oxygen graph.");
  return graph;
}

export function withMonitoringLimits(
  applied: ConfigurationValues,
  doLow: number | null,
  doHigh: number | null,
  feedLow: number | null,
  timezone: string = applied.timezone,
): ConfigurationValues {
  return {
    ...applied,
    timezone,
    monitoring_limits: { do_low_mg_l: doLow, do_high_mg_l: doHigh },
    low_feed_threshold_pct: feedLow,
    schedules: applied.schedules,
  };
}

export type MonitoringSettingsRecoveryStatus =
  "unverified" | "pending" | "resolved";

export function monitoringSettingsRecoveryStatus(
  hasCurrentConfiguration: boolean,
  pendingStatusKnown: boolean,
  hasPendingRequest: boolean,
  lastAttemptStatus: string | null | undefined,
): MonitoringSettingsRecoveryStatus {
  if (!hasCurrentConfiguration || !pendingStatusKnown) return "unverified";
  return hasPendingRequest || lastAttemptStatus === "pending"
    ? "pending"
    : "resolved";
}
