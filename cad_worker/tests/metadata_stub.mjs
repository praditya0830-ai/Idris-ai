/* A stand-in for the metadata server, for a local run that needs the worker to reach the code runner (Part 3 of
 * 7 Dec 2026). On Cloud Run the metadata server mints the worker's own ID token; off it, this serves the same shape
 * so the e2e job can exercise the real `/code` route - the worker's identity call, the runner, the STEP it returns,
 * and the worker's own measurement - without a Google Cloud project.
 *
 * It is a test helper: it never runs in a deployment, and it holds no secret. Start it with
 *   PORT=8079 node cad_worker/tests/metadata_stub.mjs
 * and point the worker at it with IDRIS_METADATA_HOST=http://127.0.0.1:8079.
 */
import http from "node:http";

const PORT = Number(process.env.PORT || 8079);
// The shape `google_identity.mjs` insists on: three base64url segments. Nothing verifies it here or there.
const TOKEN = "local-identity-token.payload.signature";

http.createServer((req, res) => {
  if (req.headers["metadata-flavor"] !== "Google") {
    res.writeHead(403, { "content-type": "text/plain" });
    return res.end("missing Metadata-Flavor");
  }
  if (!String(req.url || "").includes("/identity")) {
    res.writeHead(404, { "content-type": "text/plain" });
    return res.end("no such metadata path");
  }
  res.writeHead(200, { "content-type": "text/plain" });
  res.end(TOKEN);
}).listen(PORT, "127.0.0.1", () => {
  console.log(`metadata stub on :${PORT}`);
});
