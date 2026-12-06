/* The worker's identity when it calls the code runner (Part 1, 6 Dec 2026).
 *
 * The runner is deployed `--no-allow-unauthenticated`, so Cloud Run checks the caller before the application runs:
 * a request without a Google-signed ID token whose audience is the runner's own URL is refused with 403 and never
 * reaches `runner_server.mjs`. The token is therefore not a secret the worker holds; it is minted on the instance
 * by the metadata server for the service's own identity, and the only grant involved is `roles/run.invoker` for that
 * identity on the runner.
 *
 *   GET http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity
 *       ?audience=<the runner's URL>&format=full
 *   Metadata-Flavor: Google
 *
 * The answer is a JWT, valid for about an hour. It is kept here and reused until shortly before it expires, so a
 * build of ten code parts asks the metadata server once.
 *
 * Off Google Cloud (a laptop, a test) `IDRIS_METADATA_HOST` points at a stand-in, which is exactly what the tests
 * do; the real metadata server is never reached from anywhere else and nothing else is read from it.
 */

const DEFAULT_METADATA_HOST = "http://metadata.google.internal";
const DEFAULT_TTL_MS = 25 * 60 * 1000;   // the token lasts ~60 min; stop using it well before that
const DEFAULT_TIMEOUT_MS = 5000;

let cache = { audience: "", token: "", at: 0 };

const msg = (e) => String((e && e.message) || e).slice(0, 200);

export function metadataHost(host) {
  return String(host || process.env.IDRIS_METADATA_HOST || DEFAULT_METADATA_HOST).replace(/\/+$/, "");
}

/** The exact URL Cloud Run's metadata server answers for an ID token aimed at `audience`. */
export function identityTokenUrl(audience, host) {
  return metadataHost(host)
    + "/computeMetadata/v1/instance/service-accounts/default/identity"
    + `?audience=${encodeURIComponent(audience)}&format=full`;
}

/**
 * An ID token whose audience is `audience` (the runner's URL), cached until just before it expires.
 * Throws with the reason when the metadata server cannot be reached or answers something that is not a token:
 * the caller turns that into a failed state that names the cause, never into a call without authentication.
 */
export async function cloudRunIdentityToken(audience, opts = {}) {
  const now = Date.now();
  const ttlMs = Number(opts.ttlMs ?? process.env.IDRIS_ID_TOKEN_TTL_MS ?? DEFAULT_TTL_MS);
  if (cache.audience === audience && cache.token && now - cache.at < ttlMs) {
    return { token: cache.token, cached: true, audience };
  }
  const url = identityTokenUrl(audience, opts.metadataHost);
  const timeoutMs = Number(opts.timeoutMs || DEFAULT_TIMEOUT_MS);
  const doFetch = opts.fetchImpl || fetch;
  let res;
  try {
    res = await doFetch(url, {
      headers: { "Metadata-Flavor": "Google" },
      signal: AbortSignal.timeout(timeoutMs),
    });
  } catch (e) {
    throw new Error(`the metadata server could not be reached (${url.split("?")[0]}): ${msg(e)}`);
  }
  const text = String(typeof res.text === "function" ? await res.text() : "").trim();
  if (!res.ok) throw new Error(`the metadata server answered HTTP ${res.status}: ${text.slice(0, 200)}`);
  if (!/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(text)) {
    throw new Error("the metadata server did not answer with an ID token (is this instance running as a service "
      + `account?): ${text.slice(0, 120)}`);
  }
  cache = { audience, token: text, at: now };
  return { token: text, cached: false, audience };
}

/** Forget the cached token. Only a test needs this; the process itself lets it expire. */
export function resetIdentityCache() {
  cache = { audience: "", token: "", at: 0 };
}
