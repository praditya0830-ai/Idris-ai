# IDRIS CAD worker — the same replicad/OpenCascade kernel the Studio runs, on the server.
#
# OpenCascade's wasm is ~23 MB and is loaded once at start, so the image carries it and /health keeps answering
# while it loads. Cloud Run sets PORT; the token comes from the service's environment, never from the image.
FROM node:22-slim

ENV NODE_ENV=production \
    PORT=8080

WORKDIR /app
COPY cad_worker/package.json cad_worker/package-lock.json ./
RUN npm ci --omit=dev && npm cache clean --force
COPY cad_worker/ ./

# no build tools and no test files in the image (see .dockerignore)
RUN useradd -m -u 10001 worker && chown -R worker /app
USER worker

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:'+(process.env.PORT||8080)+'/health').then(r=>{if(!r.ok)process.exit(1)}).catch(()=>process.exit(1))"

CMD ["node", "server.mjs"]
