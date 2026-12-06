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

## 6. The code runner (`idris-code-runner`, Part 1 of 6 Dec 2026)

A code part is not run by the worker. It runs in this separate service, in a child process started with Node's
permission model, and the worker measures the STEP it returns. The runner has no secret, no role, no env of its
own, internal ingress and all egress blocked.

### 6a. One block: account, image, service, egress, ingress

`RECORDER`/`PROJECT` are Arya's. The service account gets no role at all; the worker's own identity is granted
`roles/run.invoker` on the runner, which is the authentication. The ticket header is only an anti-replay measure.

```bash
PROJECT=your-project; REGION=europe-west1
SHA=$(git rev-parse --short HEAD)
IMG=$REGION-docker.pkg.dev/$PROJECT/idris/code-runner:$SHA

gcloud config set project "$PROJECT"

# 1) an identity with no permissions
if ! gcloud iam service-accounts describe idris-code-runner@$PROJECT.iam.gserviceaccount.com >/dev/null 2>&1; then
  gcloud iam service-accounts create idris-code-runner --display-name "IDRIS code runner (no roles)"
fi

# 2) a subnet with no NAT route: egress all-traffic is dropped, so the kernel cannot call out
gcloud compute networks subnets create idris-runner-nonet --network=default --region=$REGION \
  --range=10.42.0.0/24 || true
gcloud compute firewall-rules create idris-runner-no-egress --network=default --direction=EGRESS \
  --priority=1000 --action=DENY --rules=all --destination-ranges=0.0.0.0/0 --target-tags=idris-code-runner || true

# 3) build and push
gcloud builds submit --config cad_worker/cloudbuild.runner.yaml --substitutions=_IMG="$IMG" .

# 4) the service: no env, no secret, internal ingress, egress through the NAT-less subnet
gcloud run deploy idris-code-runner \
  --image "$IMG" --region "$REGION" --port 8080 \
  --service-account idris-code-runner@$PROJECT.iam.gserviceaccount.com \
  --no-allow-unauthenticated \
  --ingress internal \
  --vpc-egress all-traffic --subnet idris-runner-nonet --network default \
  --cpu 1 --memory 1Gi --concurrency 2 --min-instances 0 --max-instances 2 --timeout 120 \
  --clear-env-vars

# 5) the worker may call it, with the worker's own identity (not the runner's: it has none)
gcloud run services add-iam-policy-binding idris-code-runner --region "$REGION" \
  --member=serviceAccount:idris-cad-worker@$PROJECT.iam.gserviceaccount.com \
  --role=roles/run.invoker
```

### 6b. Point the worker at it

```bash
RUNNER_URL=$(gcloud run services describe idris-code-runner --region $REGION --format='value(status.url)')
gcloud run services update idris-cad-worker --region $REGION \
  --update-env-vars IDRIS_CODE_RUNNER_URL=$RUNNER_URL
```

`IDRIS_CODE_RUNNER_URL` is the only new variable. Until it is set, `POST /code` on the worker answers
`state: "failed"` with *the isolated code runner is not configured* and no code is run anywhere; a part that needs
code is reported as `needs_feature: <name>` by the solver. Nothing falls back to the worker or to the browser.

The worker must be able to authenticate to the runner: `--no-allow-unauthenticated` plus the `run.invoker` binding
above means its Cloud Run identity is used automatically when it calls the service URL from inside the project.

### 6c. Check it

```bash
TOKEN=$(openssl rand -hex 16)
curl -s "$RUNNER_URL/health" | jq .                 # ok: true, service: idris-code-runner
curl -s -X POST "$RUNNER_URL/code" \
  -H "x-idris-ticket: $TOKEN" -H 'content-type: application/json' \
  -d '{"code":"return R.makeBaseBox(40, 60, 3);"}' | jq '{state, bytes}'
# the same ticket again must be refused (401), and so must a request with no ticket
curl -s -o /dev/null -w '%{http_code}\n' -X POST "$RUNNER_URL/code" \
  -H "x-idris-ticket: $TOKEN" -H 'content-type: application/json' -d '{"code":"1"}'

curl -s -X POST "$URL/code" -H "x-idris-token: $TOKEN" -H 'content-type: application/json' \
  -d '{"code":"return R.makeBaseBox(40, 60, 3);","measure":{}}' | jq '{state, volume, source}'
```

The second call must say `ok: true` with `volume` 7200 and a `source` that names the isolated runner: the worker
measured, the runner only built.

### 6d. What is not shared

The runner image has no `IDRIS_CAD_WORKER_TOKEN`, no AI key and no database. The worker never sends a contract, a
brief or a token: only `code`, `params` and a timeout. Its response carries STEP geometry and nothing that could be
read as a verdict.
