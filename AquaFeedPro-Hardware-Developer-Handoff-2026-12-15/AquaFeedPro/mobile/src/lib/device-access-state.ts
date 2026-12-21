export type DeviceRequestScope = {
  installationId: string | null;
  revision: number;
  selectedDeviceId: string | null;
};

export function sameDeviceRequestScope(
  request: DeviceRequestScope,
  current: DeviceRequestScope,
) {
  return (
    request.installationId === current.installationId &&
    request.revision === current.revision &&
    request.selectedDeviceId === current.selectedDeviceId
  );
}

export function enqueueSelectionWrite<T>(
  previous: Promise<void>,
  operation: () => Promise<T>,
) {
  const result = previous.then(operation, operation);
  return {
    result,
    next: result.then(
      () => undefined,
      () => undefined,
    ),
  };
}

export async function clearPersistedSelectionSafely(
  installationId: string,
  remove: () => Promise<unknown>,
  restore: (deviceId: string) => Promise<unknown>,
  isCurrent: () => boolean,
  currentSelection: () => Pick<
    DeviceRequestScope,
    "installationId" | "selectedDeviceId"
  >,
  clearVisibleSelection: () => void,
) {
  if (!isCurrent()) return false;
  await remove();
  if (isCurrent()) {
    clearVisibleSelection();
    return true;
  }
  const latest = currentSelection();
  if (
    latest.installationId === installationId &&
    latest.selectedDeviceId !== null
  ) {
    await restore(latest.selectedDeviceId);
    if (isCurrent()) return false;
    const afterRestore = currentSelection();
    if (afterRestore.installationId !== installationId) {
      await remove();
      if (isCurrent()) return false;
    } else if (afterRestore.selectedDeviceId !== latest.selectedDeviceId) {
      if (afterRestore.selectedDeviceId === null) {
        await remove();
      } else {
        await restore(afterRestore.selectedDeviceId);
      }
      if (isCurrent()) return false;
    }
  }
  return false;
}

const uuidPattern =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
export function protocolStringLength(value: string) {
  return Array.from(value).length;
}

export function isUuid(value: unknown): value is string {
  return typeof value === "string" && uuidPattern.test(value);
}

export function canonicalUuid(value: unknown) {
  return isUuid(value) ? value.toLowerCase() : null;
}

export function normalizeUtcTimestamp(value: unknown) {
  if (typeof value !== "string") return null;
  const parts =
    /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(?:Z|\+00:00)$/.exec(
      value,
    );
  if (!parts) return null;
  const timestamp = Date.parse(value);
  if (Number.isNaN(timestamp)) return null;
  const date = new Date(timestamp);
  if (
    date.getUTCFullYear() !== Number(parts[1]) ||
    date.getUTCMonth() + 1 !== Number(parts[2]) ||
    date.getUTCDate() !== Number(parts[3]) ||
    date.getUTCHours() !== Number(parts[4]) ||
    date.getUTCMinutes() !== Number(parts[5]) ||
    date.getUTCSeconds() !== Number(parts[6])
  ) {
    return null;
  }
  return date.toISOString();
}

// Same 45 s planning display policy the monitoring snapshot uses.
export const CONTACT_FRESH_MS = 45_000;

export function contactFreshnessAt(
  stored: "fresh" | "stale" | "unknown",
  contactAt: string | null,
  nowMs: number,
): "fresh" | "stale" | "unknown" {
  if (stored !== "fresh" || contactAt === null) return stored;
  // shortcut: compares with the phone clock, not server time; a phone clock that is
  // off can hide or add up to 45 s. Upgrade to a server-computed field if that matters.
  return Math.abs(nowMs - Date.parse(contactAt)) < CONTACT_FRESH_MS
    ? "fresh"
    : "stale";
}

export function validDeviceLogin(name: string, password: string) {
  return (
    /^[A-Za-z0-9][A-Za-z0-9_-]{2,39}$/.test(name.trim()) &&
    /^[A-Za-z0-9_-]{16,64}$/.test(password)
  );
}

export function validatePairingLabels(alias: string, location: string) {
  const nameLength = protocolStringLength(alias.trim());
  const locationLength = protocolStringLength(location.trim());
  return {
    alias:
      nameLength === 0
        ? "Enter a name for this device."
        : nameLength > 100
          ? "Use 100 characters or fewer."
          : null,
    location: locationLength > 160 ? "Use 160 characters or fewer." : null,
  };
}
