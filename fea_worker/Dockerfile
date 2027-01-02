# IDRIS FEA worker — CalculiX + gmsh behind one small HTTP service.
#
# CalculiX and gmsh are GPL programs, executed here as separate processes
# (subprocess), never imported or copied into IDRIS code. See LICENSES.md.
#
# Cloud Run sets PORT and bills image pull + cold start, so the image stays small:
# no compilers, no build tools, no test files (see .dockerignore).
FROM debian:bookworm-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEBIAN_FRONTEND=noninteractive \
    PORT=8080

# calculix-ccx: the solver. gmsh: the mesher (CLI plus its Python bindings).
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates \
        python3 \
        python3-pip \
        calculix-ccx \
        gmsh \
    && rm -rf /var/lib/apt/lists/*

# Python bindings for gmsh: the wheel bundles libgmsh, so the STEP import and the
# surface picking do not depend on where the apt package puts its modules.
RUN pip3 install --no-cache-dir --break-system-packages "gmsh>=4.12,<5" "numpy>=1.26,<3"

WORKDIR /app
COPY fea_worker ./fea_worker

# Muse 2 Jan 2027: on Cloud Run (CPU only during requests) the gates started in every new instance, moved only while a
# request was served, and stopped at 3 of 10. They now run here, once per build, and the result is stored with a
# fingerprint of this code and these binaries (fea_worker/gate_store.py); a gate that does not finish inside the build's
# gate time is not stored and runs in the container as before. A failing bake never fails the build.
ARG FEA_GATE_BAKE_BUDGET_S=180
RUN FEA_GATE_BAKE_BUDGET_S=${FEA_GATE_BAKE_BUDGET_S} python3 -m fea_worker.gate_store bake \
    || echo "gate bake did not finish: the container runs its gates at start"

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s \
    CMD python3 -c "import os,urllib.request as u; u.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8080')+'/health').read()"

CMD ["python3", "-m", "fea_worker.app"]
