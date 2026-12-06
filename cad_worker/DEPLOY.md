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
permission model, and the worker measures the STEP it returns, so the runner can never say a part passed. The runner
has no secret, no role and no environment of its own, and its egress is blocked.

### 6a. What the first version of this section got wrong

The deploy written here on 6 Dec 2026 did not work as it stood. Three things, and one that was silent:

| Problem | What actually happens | Fix |
| --- | --- | --- |
| the worker sent only `x-idris-ticket` | the service is `--no-allow-unauthenticated`, so **Cloud Run** refuses the request before the application sees it: 403, every time | the worker asks the metadata server for an **ID token** whose audience is the runner's own URL and sends `Authorization: Bearer …` (`cad_worker/google_identity.mjs`) |
| `--ingress internal` | the worker does not send its traffic through the VPC, so Cloud Run classifies the call as coming from the internet and refuses it | `--ingress all` **plus** `--no-allow-unauthenticated` **plus** `roles/run.invoker` for the worker's identity: IAM is the lock, not the ingress setting |
| the invoker binding named `idris-cad-worker@PROJECT.iam.gserviceaccount.com` | that account only exists if the worker was deployed with it; a worker created without `--service-account` runs as the default compute account, and the binding would grant nothing | read the worker's real identity with `gcloud run services describe` and bind `roles/run.invoker` to **that** |
| the deny-egress firewall rule is tag-scoped, but the runner had no tag | a tag-scoped rule never matches a service with no tag, so egress was not blocked at all and nothing said so | `--network-tags idris-code-runner` on the runner, and the egress test in 6c |

The `x-idris-ticket` header stays, as a replay hint inside one instance. It is **not** a single-use token and it is
not the authentication: the runner cannot verify an identity it never sees, and a second instance has its own memory
of tickets.

### 6b. One block: identity, no-egress subnet, image, service, invoker, URL

This is Arya's project, so the values are the real ones. It can be pasted into a fresh Cloud Shell: no variable from
an earlier session is reused, and every `gcloud` call creates only what is missing.

```bash
# the project, the region and the two services, named once
PROJECT=project-4a46b4f8-337d-4146-90d
REGION=europe-west1
RUNNER=idris-code-runner
WORKER=idris-cad-worker
IMG=$REGION-docker.pkg.dev/$PROJECT/idris/code-runner:$(git rev-parse --short HEAD)

gcloud config set project "$PROJECT"

# 1) the runner's own identity, created and given no role at all
if ! gcloud iam service-accounts describe "$RUNNER@$PROJECT.iam.gserviceaccount.com" >/dev/null 2>&1; then
  gcloud iam service-accounts create "$RUNNER" --display-name "IDRIS code runner (no roles)"
fi

# 2) who the worker actually is: read it, never guess it
WORKER_SA=$(gcloud run services describe "$WORKER" --region "$REGION" \
  --format='value(spec.template.spec.serviceAccountName)')
if [ -z "$WORKER_SA" ]; then
  PROJECT_NUMBER=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
  WORKER_SA="$PROJECT_NUMBER-compute@developer.gserviceaccount.com"
fi
echo "the worker calls the runner as: $WORKER_SA"

# 3) a subnet with no NAT route, and a deny-egress rule that only matches the runner's tag
gcloud compute networks subnets describe idris-runner-nonet --region="$REGION" >/dev/null 2>&1 || \
  gcloud compute networks subnets create idris-runner-nonet \
    --network=default --region="$REGION" --range=10.42.0.0/24
gcloud compute firewall-rules describe idris-runner-no-egress >/dev/null 2>&1 || \
  gcloud compute firewall-rules create idris-runner-no-egress \
    --network=default --direction=EGRESS --priority=1000 --action=DENY --rules=all \
    --destination-ranges=0.0.0.0/0 --target-tags=idris-code-runner

# 3b) a Cloud NAT on the default VPC would undo the block: say so instead of finding out later
if gcloud compute routers list --format='value(name)' | grep -q .; then
  echo "WARNING: a Cloud Router exists in $PROJECT. If it NATs the default subnet, egress is not blocked by the"
  echo "         rule alone - run the egress test in 6c and, if it egresses, remove the NAT or move the runner's"
  echo "         subnet off it."
  gcloud compute routers list --format='table(name,region.basename(),nats.name)'
fi

# 4) build the runner image from the repository root
gcloud builds submit --config cad_worker/cloudbuild.runner.yaml --substitutions=_IMG="$IMG" .

# 5) the service: Cloud Run IAM refuses anonymous callers, the runner's identity has no role,
#    egress runs through the NAT-less subnet and carries the tag the deny rule matches
gcloud run deploy "$RUNNER" \
  --image "$IMG" --region "$REGION" --port 8080 \
  --service-account "$RUNNER@$PROJECT.iam.gserviceaccount.com" \
  --no-allow-unauthenticated \
  --ingress all \
  --vpc-egress all-traffic --subnet idris-runner-nonet --network default \
  --network-tags idris-code-runner \
  --cpu 1 --memory 1Gi --concurrency 2 --min-instances 0 --max-instances 2 --timeout 120 \
  --clear-env-vars

# 6) and only the worker may invoke it
gcloud run services add-iam-policy-binding "$RUNNER" --region "$REGION" \
  --member="serviceAccount:$WORKER_SA" --role=roles/run.invoker

# 7) point the worker at it: this is the only new variable on the worker
RUNNER_URL=$(gcloud run services describe "$RUNNER" --region "$REGION" --format='value(status.url)')
gcloud run services update "$WORKER" --region "$REGION" \
  --update-env-vars IDRIS_CODE_RUNNER_URL="$RUNNER_URL"
echo "runner: $RUNNER_URL"
```

`IDRIS_CODE_RUNNER_URL` is the only new variable. Until it is set, `POST /code` on the worker answers
`state: "failed"` with *the isolated code runner is not configured* and no code is run anywhere; a part that needs
code is reported as `needs_feature: <name>` by the solver. Nothing falls back to the worker or to the browser.

When the variable **is** set, the worker asks the metadata server for an ID token whose audience is that URL on the
first code part, keeps it for about 25 minutes and reuses it. If no token can be had, the part fails with the reason
*the worker has no Cloud Run identity for the code runner* and no anonymous request is attempted; `GET /capabilities`
reports the same arrangement under `code.isolation`.

### 6c. Check it: 401/403 without identity, a solid with it, and no egress

```bash
RUNNER_URL=$(gcloud run services describe idris-code-runner --region europe-west1 --format='value(status.url)')
WORKER_URL=$(gcloud run services describe idris-cad-worker --region europe-west1 --format='value(status.url)')
TOKEN=$(gcloud run services describe idris-cad-worker --region europe-west1 \
  --format='value(spec.template.spec.containers[0].env)' | tr ',' '\n' | grep IDRIS_CAD_WORKER_TOKEN || true)
# if the worker's token is not in its env, re-read it from wherever it is kept; the worker answers 401 without it

# 1) the runner alone, with no identity: Cloud Run refuses it (403) or the app does (401) - either is a refusal
curl -s -o /dev/null -w 'no token: %{http_code}\n' -X POST "$RUNNER_URL/code" \
  -H 'content-type: application/json' -d '{"code":"return R.makeBaseBox(1,1,1);"}'

# 2) the runner from a shell that is not the worker: gcloud can mint the same identity for a moment
curl -s -o /dev/null -w 'with an id token: %{http_code}\n' -X POST "$RUNNER_URL/code" \
  -H "authorization: Bearer $(gcloud auth print-identity-token --audiences="$RUNNER_URL")" \
  -H "x-idris-ticket: $(openssl rand -hex 16)" \
  -H 'content-type: application/json' -d '{"code":"return R.makeBaseBox(40,60,3);"}'

# 3) the worker: an L bracket, built by the runner and measured by the worker
curl -s -X POST "$WORKER_URL/code" -H "x-idris-token: $TOKEN" -H 'content-type: application/json' \
  -d '{"code":"const p = R.draw([[-40,0],[40,0],[40,8],[-40,8]]); return p.sketchOnPlane(\"XY\").extrude(30);",
       "measure":{"sections":{"mid":{"z":15}}}}' \
  | jq '{state, volume, bounds, source, section: .sections.mid}'
# state "ok", volume 19200, and a `source` that names the isolated runner

# 4) an escape through the worker, which is the only door: it must be refused, not built
curl -s -X POST "$WORKER_URL/code" -H "x-idris-token: $TOKEN" -H 'content-type: application/json' \
  -d '{"code":"const F = R.makeBaseBox.constructor; try { F(\"return process\")(); throw new Error(\"escape worked\"); } catch (e) { if (/escape worked/.test(String(e))) throw e; throw new Error(\"blocked: no process\"); }"}' \
  | jq '{state, error}'
# state "failed" with "blocked: no process"; nothing was measured, because nothing was built

# 5) egress: the runner must not reach the internet, even when the code asks it to
gcloud run services describe idris-code-runner --region europe-west1 --format='value(status.url)' >/dev/null
gcloud compute firewall-rules describe idris-runner-no-egress --format='value(targetTags,disabled)'
```

If step 1 answers **200**, the IAM check is off: `--no-allow-unauthenticated` is missing from the deploy, or the
`allUsers` invoker binding is still there. Remove it with
`gcloud run services remove-iam-policy-binding idris-code-runner --region europe-west1 --member=allUsers --role=roles/run.invoker`.

If step 3 answers `state: "failed"` with *the worker has no Cloud Run identity*, the worker is not on Cloud Run with a
service account, or the metadata server is unreachable: check
`gcloud run services describe idris-cad-worker --region europe-west1 --format='value(spec.template.spec.serviceAccountName)'`
and that the worker image carries `cad_worker/google_identity.mjs`.

### 6d. What is not shared

The runner image has no `IDRIS_CAD_WORKER_TOKEN`, no AI key and no database. The worker never sends a contract, a
brief or a token: only `code`, `params` and a timeout, plus its own identity in the header Cloud Run checks. Its
response carries STEP geometry and nothing that could be read as a verdict.
