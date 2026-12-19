// Exchange a per-Muse connector key (in Authorization: Bearer <key>) for a fresh
// Supabase Auth ES256 JWT without exposing passwords outside a header-only vault.

interface KeyEntry {
  id: string;
  email: string;
  name: string;
}

async function sha256Hex(input: string): Promise<string> {
  const bytes = new TextEncoder().encode(input);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8" },
  });
}

Deno.serve(async (req) => {
  if (req.method !== "POST" && req.method !== "GET") {
    return json({ error: "Method not allowed" }, 405);
  }

  const authHeader = req.headers.get("authorization") ?? "";
  const match = authHeader.match(/^Bearer\s+(.+)$/i);
  const token = match?.[1]?.trim();
  if (!token) {
    return json({ error: "Missing Bearer connector key" }, 401);
  }

  const rawMap = Deno.env.get("MUSE_CONNECTOR_KEYS");
  const supabaseUrl = Deno.env.get("SUPABASE_URL");
  const serviceRoleKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  const anonKey = Deno.env.get("SUPABASE_ANON_KEY");
  if (!rawMap || !supabaseUrl || !serviceRoleKey || !anonKey) {
    return json({ error: "Server configuration incomplete" }, 500);
  }

  let keyMap: Record<string, KeyEntry>;
  try {
    keyMap = JSON.parse(rawMap);
  } catch {
    return json({ error: "Invalid key map" }, 500);
  }

  const hash = await sha256Hex(token);
  const entry = Object.prototype.hasOwnProperty.call(keyMap, hash) ? keyMap[hash] : undefined;
  if (!entry) {
    return json({ error: "Invalid connector key" }, 401);
  }

  // 1. Mint a one-time magic-link hash via Auth Admin API (no email sent).
  const linkRes = await fetch(`${supabaseUrl}/auth/v1/admin/generate_link`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      apikey: serviceRoleKey,
      Authorization: `Bearer ${serviceRoleKey}`,
    },
    body: JSON.stringify({ type: "magiclink", email: entry.email }),
  });
  if (!linkRes.ok) {
    return json({ error: "Failed to generate auth link" }, 502);
  }
  const linkData = await linkRes.json();
  const hashedToken: string | undefined = linkData?.properties?.hashed_token ?? linkData?.hashed_token;
  if (!hashedToken) {
    return json({ error: "Missing hashed_token from Auth" }, 502);
  }

  // 2. Exchange the one-time token_hash for a genuine short-lived Supabase Auth JWT.
  const verifyRes = await fetch(`${supabaseUrl}/auth/v1/verify`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      apikey: anonKey,
    },
    body: JSON.stringify({ type: "magiclink", token_hash: hashedToken }),
  });
  if (!verifyRes.ok) {
    return json({ error: "Failed to issue session JWT" }, 502);
  }
  const session = await verifyRes.json();
  if (!session?.access_token || session?.user?.id !== entry.id) {
    return json({ error: "Session user mismatch" }, 502);
  }

  return json({
    access_token: session.access_token,
    token_type: "bearer",
    expires_in: session.expires_in ?? 3600,
    expires_at: session.expires_at ?? null,
    user_id: entry.id,
    name: entry.name,
  });
});
