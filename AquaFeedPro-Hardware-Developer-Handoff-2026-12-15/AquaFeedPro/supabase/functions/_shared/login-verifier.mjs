// Shared by the trusted provisioner and Edge Function. Each immutable login
// name has a distinct salt. Passwords are generated from 18 random bytes.
export async function loginVerifier(name, password) {
  const encoder = new TextEncoder();
  const key = await crypto.subtle.importKey(
    "raw",
    encoder.encode(password),
    "PBKDF2",
    false,
    ["deriveBits"],
  );
  const bits = await crypto.subtle.deriveBits(
    {
      name: "PBKDF2",
      hash: "SHA-256",
      iterations: 600000,
      salt: encoder.encode("aquafeed-login-v1:" + name.toLowerCase()),
    },
    key,
    256,
  );
  return Array.from(new Uint8Array(bits), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}
