# Deploying the CAD worker to Cloud Run

The image is stateless: no cache, no files, one kernel per instance. A cold instance spends ~15–20 s loading the
OpenCascade wasm, which is why `/health` answers 503 with `kernel: "loading"` until it is ready and the Cloud Run
startup probe uses it.

## 1. Build and push

```bash
# from the repository root
gcloud builds submit --tag europe-west1-docker.pkg.dev/PROJECT/idris/cad-worker:$(git rev-parse --short HEAD) \
  --file cad_worker/Dockerfile .
```

The Dockerfile copies `cad_worker/package.json` and `cad_worker/package-lock.json` first, so a code change does not
re-download the 23 MB wasm package.

## 2. Create the service

```bash
gcloud run deploy idris-cad-worker \
  --image europe-west1-docker.pkg.dev/PROJECT/idris/cad-worker:SHA \
  --region europe-west1 \
  --port 8080 \
  --cpu 2 --memory 4Gi \
  --concurrency 2 \
  --min-instances 1 --max-instances 4 \
  --timeout 900 \
  --set-env-vars IDRIS_COMMIT=$(git rev-parse --short HEAD) \
  --no-allow-unauthenticated
```

- `--concurrency 2`: a build is CPU-bound; more than two requests per instance makes every measurement slower.
- `--min-instances 1`: the wasm load is the cold start; one warm instance keeps Uji A's first round fast.
- `--timeout 900`: a big revolve plus its renders can take minutes. This is not a design limit; rule 8's stall
  watchdog is inside the solver.
- `--no-allow-unauthenticated`: the worker is reachable only with a token.

## 3. Token and URL on the solver

```bash
TOKEN=$(openssl rand -hex 32)
gcloud run services update idris-cad-worker --region europe-west1 --update-env-vars IDRIS_CAD_WORKER_TOKEN=$TOKEN
```

Then, on the solver service (Render/Cloud Run), set:

- `IDRIS_CAD_WORKER_URL` — the service URL (no trailing slash);
- `IDRIS_CAD_WORKER_TOKEN` — the same token;
- `IDRIS_CAD_WORKER_TIMEOUT_S` — optional, default 300.

## 4. Check it

```bash
URL=$(gcloud run services describe idris-cad-worker --region europe-west1 --format='value(status.url)')
curl -s -H "x-idris-token: $TOKEN" "$URL/health" | jq .
curl -s -H "x-idris-token: $TOKEN" "$URL/capabilities" | jq .

curl -s -X POST -H "content-type: application/json" -H "x-idris-token: $TOKEN" \
  -d '{"steps":[{"id":1,"type":"sketch","p":{"points":[[0,0],[50,0],[50,50],[0,50]]}},{"id":2,"type":"push","p":{"depth":50}}],
       "measure":{"sections":{"mid":{"z":25}}},"render":["iso"]}' \
  "$URL/build" | jq '{volume, sections: .sections.mid.outer_diameter, png: (.png|keys)}'
```

`volume` must be 125000 ± 125. The solver's `/health` then shows the worker under `cad_worker` (url, kernel commit),
and every design report can say whether its numbers were measured on the server.

## Cost

One warm 2 CPU / 4 GiB instance is the floor. At the time of writing, a build of the Uji A nozzle recipe (ten features
+ measurements + three renders) is a few seconds; the container job in `cad-worker.yml` prints the number it sees.
