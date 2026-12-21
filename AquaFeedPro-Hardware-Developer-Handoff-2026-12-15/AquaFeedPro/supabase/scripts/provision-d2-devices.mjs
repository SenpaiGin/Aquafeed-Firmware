import { loginVerifier } from "../functions/_shared/login-verifier.mjs";
import { randomBytes, createHash } from "node:crypto";
import { mkdir, readFile, writeFile, rename } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const DEV_HOST = "giilhohmrytpgyeyysir.supabase.co";
const DEVICE_IDS = [
  "22222222-2222-4222-8222-222222222222",
  "33333333-3333-4333-8333-333333333333",
];
const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(scriptDir, "../..");
const privateDir = path.join(repoRoot, ".device-secrets");

function requiredEnv(...names) {
  for (const name of names) {
    const value = process.env[name];
    if (value) return value;
  }
  throw new Error(
    "Set the development Supabase URL and server key in the environment.",
  );
}

function assertDevelopmentProject(url) {
  const parsed = new URL(url);
  if (parsed.protocol !== "https:" || parsed.host !== DEV_HOST) {
    throw new Error(
      "This provisioning tool only accepts the configured AquaFeed development project.",
    );
  }
  return parsed.origin;
}

const UUID =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function hash(value) {
  return createHash("sha256").update(value, "utf8").digest("hex");
}

function credentialPath(deviceId, directory = privateDir) {
  return path.join(directory, `device-${deviceId}-credential.json`);
}

function provisionedPath(deviceId, directory = privateDir) {
  return path.join(directory, `device-${deviceId}.provisioned.json`);
}

async function readCredential(deviceId, directory = privateDir) {
  try {
    const value = JSON.parse(
      await readFile(credentialPath(deviceId, directory), "utf8"),
    );
    if (
      value?.device_id !== deviceId ||
      typeof value.credential !== "string" ||
      !/^[A-Za-z0-9_-]{43}$/.test(value.credential)
    ) {
      throw new Error("A private simulator credential file is invalid.");
    }
    return value;
  } catch (error) {
    if (error.code === "ENOENT") return null;
    throw error;
  }
}

async function loadOrCreateCredential(
  deviceId,
  create = false,
  directory = privateDir,
) {
  const existing = await readCredential(deviceId, directory);
  if (existing) return existing;
  if (!create)
    throw new Error("A private simulator credential file is missing.");
  const value = {
    device_id: deviceId,
    credential: randomBytes(32).toString("base64url"),
  };
  try {
    await writeFile(
      credentialPath(deviceId, directory),
      JSON.stringify(value, null, 2),
      { flag: "wx", mode: 0o600 },
    );
  } catch (error) {
    if (error.code !== "EEXIST") throw error;
    const raced = await readCredential(deviceId, directory);
    if (raced) return raced;
    throw new Error("A private simulator credential could not be recovered.");
  }
  return value;
}

async function isProvisioned(deviceId, directory = privateDir) {
  try {
    const value = JSON.parse(
      await readFile(provisionedPath(deviceId, directory), "utf8"),
    );
    if (value?.device_id !== deviceId || value.provisioned !== true) {
      throw new Error("A private simulator provisioning marker is invalid.");
    }
    return true;
  } catch (error) {
    if (error.code === "ENOENT") return false;
    throw error;
  }
}

async function pathExists(filePath) {
  try {
    await readFile(filePath);
    return true;
  } catch (error) {
    if (error.code === "ENOENT") return false;
    throw error;
  }
}

async function requireFreshPrivateState(
  directory = privateDir,
  deviceIds = DEVICE_IDS,
) {
  const files = deviceIds.flatMap((deviceId) => [
    credentialPath(deviceId, directory),
    provisionedPath(deviceId, directory),
  ]);
  if (
    await Promise.all(files.map(pathExists)).then((exists) =>
      exists.some(Boolean),
    )
  ) {
    throw new Error(
      "Private simulator state already exists. Use `resume` to continue with the saved credentials.",
    );
  }
}

export async function ensureResumeCredentials(
  directory = privateDir,
  deviceIds = DEVICE_IDS,
) {
  await mkdir(directory, { recursive: true, mode: 0o700 });
  const state = await Promise.all(
    deviceIds.map(async (deviceId) => ({
      deviceId,
      provisioned: await isProvisioned(deviceId, directory),
      credential: await readCredential(deviceId, directory),
    })),
  );
  if (
    state.some((entry) => entry.provisioned) &&
    state.some((entry) => !entry.credential)
  ) {
    throw new Error(
      "A provisioned simulator set has a missing credential; refusing automatic rotation.",
    );
  }
  const credentials = [];
  for (const entry of state) {
    credentials.push(
      entry.credential ??
        (await loadOrCreateCredential(entry.deviceId, true, directory)),
    );
  }
  return credentials;
}

async function provision(origin, serverKey, initialize) {
  await mkdir(privateDir, { recursive: true, mode: 0o700 });
  const credentials = initialize
    ? await (async () => {
        await requireFreshPrivateState();
        return Promise.all(
          DEVICE_IDS.map((device_id) =>
            loadOrCreateCredential(device_id, true),
          ),
        );
      })()
    : await ensureResumeCredentials();
  for (const { device_id, credential } of credentials) {
    if (await isProvisioned(device_id)) continue;
    const response = await fetch(
      `${origin}/rest/v1/rpc/art38_provision_simulated_device`,
      {
        method: "POST",
        headers: {
          apikey: serverKey,
          Authorization: `Bearer ${serverKey}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          p_device_id: device_id,
          p_credential_verifier_hex: hash(credential),
          p_allow_rotation: false,
        }),
      },
    );
    if (!response.ok)
      throw new Error(
        `Simulator provisioning failed with HTTP ${response.status}; credentials remain saved privately.`,
      );
    const body = await response.json();
    if (body?.status === "credential_conflict") {
      throw new Error(
        "The simulator already has a different or revoked credential. Restore its original private credential file before resuming; no credential was changed.",
      );
    }
    if (
      (body?.status !== "provisioned" &&
        body?.status !== "already_provisioned") ||
      body.device_id !== device_id ||
      body.simulated !== true
    ) {
      throw new Error(
        "Simulator provisioning returned an invalid result; credentials remain saved privately.",
      );
    }
    await writeFile(
      provisionedPath(device_id),
      JSON.stringify({ device_id, provisioned: true }),
      {
        flag: "wx",
        mode: 0o600,
      },
    );
  }
  await configureLogins(origin, serverKey);
}

export async function configureLogins(
  origin,
  serverKey,
  directory = privateDir,
  rotateName,
) {
  const names = DEVICE_IDS.map(
    (_, i) => "AquaFeed-" + String(i + 1).padStart(3, "0"),
  );
  if (rotateName !== undefined && !names.includes(rotateName))
    throw new Error("Choose AquaFeed-001 or AquaFeed-002.");
  await mkdir(directory, { recursive: true, mode: 0o700 });
  for (const [index, device_id] of DEVICE_IDS.entries()) {
    const device_name = names[index];
    if (rotateName && device_name !== rotateName) continue;
    const file = path.join(directory, device_name + ".json");
    const pending = file + ".pending";
    const source = rotateName ? pending : file;
    if (!(await pathExists(source))) {
      await writeFile(
        source,
        JSON.stringify({
          device_name,
          password: randomBytes(18).toString("base64url"),
        }) + "\n",
        { flag: "wx", mode: 0o600 },
      );
    }
    const saved = JSON.parse(await readFile(source, "utf8"));
    if (
      saved.device_name !== device_name ||
      typeof saved.password !== "string" ||
      !/^[A-Za-z0-9_-]{24}$/.test(saved.password)
    )
      throw new Error("Restore the original private login file.");
    const result = await fetch(origin + "/rest/v1/rpc/set_device_login", {
      method: "POST",
      headers: {
        apikey: serverKey,
        Authorization: "Bearer " + serverKey,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        p_device_id: device_id,
        p_name: device_name,
        p_rotate: Boolean(rotateName),
        p_verifier_hex: await loginVerifier(device_name, saved.password),
      }),
    });
    if (!result.ok || (await result.json()) !== true)
      throw new Error(
        "Login setup failed for " +
          device_name +
          ". Check provisioning and restore the original private login file before retrying.",
      );
    if (rotateName) await rename(pending, file);
  }
}

async function revokeInstallation(origin, serverKey, deviceId, installationId) {
  if (!DEVICE_IDS.includes(deviceId) || !UUID.test(installationId))
    throw new Error("Use `revoke <simulator device id> <installation id>`.");
  const response = await fetch(
    `${origin}/rest/v1/rpc/art38_revoke_device_access`,
    {
      method: "POST",
      headers: {
        apikey: serverKey,
        Authorization: `Bearer ${serverKey}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        p_device_id: deviceId,
        p_installation_id: installationId.toLowerCase(),
      }),
    },
  );
  if (!response.ok)
    throw new Error(`Revocation failed with HTTP ${response.status}.`);
  const body = await response.json();
  process.stdout.write(`Revocation result: ${body?.status}.\n`);
}

if (
  process.argv[1] &&
  path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)
) {
  try {
    const origin = assertDevelopmentProject(requiredEnv("SUPABASE_URL"));
    const command = process.argv[2] ?? "provision";
    if (command === "provision") {
      await provision(
        origin,
        requiredEnv("SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY"),
        true,
      );
    } else if (command === "resume") {
      await provision(
        origin,
        requiredEnv("SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY"),
        false,
      );
    } else if (command === "logins" || command === "rotate") {
      await configureLogins(
        origin,
        requiredEnv("SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY"),
        privateDir,
        command === "rotate" ? (process.argv[3] ?? "") : undefined,
      );
    } else if (command === "revoke") {
      await revokeInstallation(
        origin,
        requiredEnv("SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY"),
        process.argv[3] ?? "",
        process.argv[4] ?? "",
      );
    } else {
      throw new Error(
        "Use `provision`, `resume`, logins, rotate, or `revoke`.",
      );
    }
    if (command !== "revoke")
      process.stdout.write(
        `D2 simulator output saved in ${path.relative(repoRoot, privateDir)}.\n`,
      );
  } catch (error) {
    process.stderr.write(
      `${error instanceof Error ? error.message : "D2 simulator setup failed."}\n`,
    );
    process.exitCode = 1;
  }
}
