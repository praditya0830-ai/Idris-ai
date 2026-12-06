# Deploying the CAD worker to Cloud Run

The image is stateless: no cache, no files, one kernel per instance. A cold instance loads the 23 MB OpenCascade
wasm, which is why `/health` answers 503 with `kernel: "loading"` until it is ready and the Cloud Run startup probe
uses it.

## 1. Build and push

The previous command here was `gcloud builds submit --tag ... --file cad_worker/Dockerfile .`, which does not exist:
`--tag` builds only a root `Dockerfile`, and Cloud Build has no `--file`. The repository now carries
`cad_worker/cloudbuild.yaml`, which names the Dockerfile and the build context explicitly:

```bash
# from the repository root
gcloud builds submit --config cad_worker/cloudbuild.yaml \
  --substitutions=_IMG=europe-west1-docker.pkg.dev/PROJECT/idris/cad-worker:$(git rev-parse --short HEAD) .
```

The Dockerfile copies `cad_worker/package.json` and `cad_worker/package-lock.json` first, so a code change does not
re-download the 23 MB wasm package.

### One block, from nothing to a running service

```bash
PROJECT=your-project; REGION=europe-west1
SHA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROJECT/idris/cad-worker:$SHA
gcloud config set project "$PROJECT"
gcloud builds submit --config cad_worker/cloudbuild.yaml --substitutions=_IMG="$IMG" .
gcloud run deploy idris-cad-worker --image "$IMG" --region "$REGION" --port 8080 \
  --cpu 2 --memory 4Gi --concurrency 2 --min-instances 0 --max-instances 2 --timeout 900 \
  --set-env-vars IDRIS_COMMIT="$SHA"
```

Then set the token (step 3) and the solver's `IDRIS_CAD_WORKER_URL` / `IDRIS_CAD_WORKER_TOKEN`.

## 2. Create the service (scale to zero)

```bash
gcloud run deploy idris-cad-worker \
  --image europe-west1-docker.pkg.dev/PROJECT/idris/cad-worker:SHA \
  --region europe-west1 \
  --port 8080 \
  --cpu 2 --memory 4Gi \
  --concurrency 2 \
  --min-instances 0 --max-instances 2 \
  --timeout 900 \
  --set-env-vars IDRIS_COMMIT=$(git rev-parse --short HEAD)
```

**No `--no-allow-unauthenticated` (Part 7, 6 Dec 2026).** The worker is protected by the application token
`x-idris-token`, which `cad_worker/server.mjs` checks on every route except `/health` when
`IDRIS_CAD_WORKER_TOKEN` is set, so the service does not also need Cloud Run IAM to reject the request. Leaving IAM
open is what lets the solver call it with the token alone, and the token is the only thing that decides. A request
without it gets 401, and the token never appears in the URL or the logs.

- `--min-instances 0`: **the default, because it is the honest one for the budget.** Nothing is billed while no
  design is building. The cost of that choice is a cold start on the first build after the service has been idle
  (section 4).
- `--max-instances 2`: the work of one engineer does not need more, and a cap is what keeps a runaway loop from
  costing money.
- `--concurrency 2`: a build is CPU-bound; more than two requests per instance makes every measurement slower.
- `--timeout 900`: a big revolve plus its renders can take minutes. This is not a design limit; rule 8's stall
  watchdog is inside the solver.
- the application token, set in step 3, is what guards the worker; see the note above for why IAM is not used too.

## 3. Token and URL on the solver

```bash
TOKEN=$(openssl rand -hex 32)
gcloud run services update idris-cad-worker --region europe-west1 --update-env-vars IDRIS_CAD_WORKER_TOKEN=$TOKEN
```

Then, on the solver service (Render/Cloud Run), set:

- `IDRIS_CAD_WORKER_URL` — the service URL (no trailing slash);
- `IDRIS_CAD_WORKER_TOKEN` — the same token;
- `IDRIS_CAD_WORKER_TIMEOUT_S` — optional, default 300. The first call after an idle period also waits for the cold
  start, and 300 s covers it.

## 4. Cold start: the price of scaling to zero

Measured on the repository's own worker, `node server.mjs` on a Linux VM, from process start to the moment
`/health` answered `kernel: "ready"` (the startup probe's condition):

| What | Measured |
| --- | --- |
| Node start + 23 MB wasm load, to `/health` ready | **0.47 s** |
| A 50 × 50 × 50 mm cube: build + one section + one iso render | **36 ms** (36 ms is the worker's own `ms`) |

Cloud Run puts the container's own start (image pull, sandbox) on top of that; that part was not measured here, so
watch the first request's latency on the real service instead of trusting a number. What the engineer sees is
handled: while the worker wakes up, the job's activity feed says **"Starting the CAD kernel…"**, and the loop's
first request just takes longer — it is not an error and not a red check.

### Keeping one instance warm (optional, costs money)

```bash
# only if the first build of a session must never wait for the wasm load
gcloud run services update idris-cad-worker --region europe-west1 --min-instances 1
```

**Cost warning, read before you run it.** With request-based billing (the default), a minimum instance that is not
serving a request is billed at the idle rate, every second, 24 hours a day:

| Item | Rate | One month (30 days) |
| --- | --- | --- |
| Idle CPU, 2 vCPU | $0.0000025 per vCPU-second | 2 × 2,592,000 s × $0.0000025 = **$12.96** |
| Idle memory, 4 GiB | $0.0000025 per GiB-second | 4 × 2,592,000 s × $0.0000025 = **$25.92** |
| **Total** | | **$38.88 a month, doing nothing** |

zł20 is a few dollars (about $5 at 4.0 PLN/USD; check the day's rate), so one always-on instance is roughly eight
times that budget. That is why the default above is `--min-instances 0`.

Prices: Google Cloud, [Cloud Run pricing](https://cloud.google.com/run/pricing), tier 1 (which includes
`europe-west1`), request-based billing, CPU $0.000024 per vCPU-second and memory $0.0000025 per GiB-second while a
request runs, idle minimum-instance $0.0000025 per vCPU-second and per GiB-second; read on 3 Dec 2026. The free tier
(180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests a month, shared by the billing account) is applied
first, and it is a spending-based discount, not a different rate.

### What a build costs with `--min-instances 0`

One build of about 30 s at 2 vCPU / 4 GiB charges 60 vCPU-seconds and 120 GiB-seconds while the request runs:

    60 × $0.000024 + 120 × $0.0000025 = $0.00144 + $0.0003 = **$0.0017 per build**

A thousand builds a month is about **$1.74**, and the free tier's 180,000 vCPU-seconds already covers 3,000 such
builds (180,000 / 60) before anything is charged. The idle time between designs costs nothing.

## 5. Check it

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
