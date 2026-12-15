# Accounts stage 1 (L5 of 15 Dec 2026): Neon + Clerk

The account code is inert until the environment names a database and Clerk. Without those variables
`GET /v1/account/config` answers `{"enabled": false}` and every signed-in route answers `503`; no database
driver is imported and no Clerk call is made.

Environment variables (set on Render by Arya; Freebuff does not log in to Neon or Clerk):

| Variable | Use |
|---|---|
| `DATABASE_URL` (or `IDRIS_DATABASE_URL` / `NEON_DATABASE_URL`) | Neon Postgres URL. `sqlite:///path.db` is accepted for CI/tests only. |
| `CLERK_ISSUER` | Clerk frontend API / issuer URL, e.g. `https://xxx.clerk.accounts.dev`. |
| `CLERK_JWKS_URL` | Optional; defaults to `<CLERK_ISSUER>/.well-known/jwks.json`. |
| `CLERK_JWT_KEY` | Optional PEM public key for local JWT verification (CI uses a test key). |
| `CLERK_PUBLISHABLE_KEY` | Public key returned by `/v1/account/config` for the Studio sign-in button. |
| `CLERK_AUTHORIZED_PARTIES` | Required in production: comma-separated `azp` values allowed to use the session. Arya must set this to the Studio origin `https://praditya0830-ai.github.io` so tokens issued for another site are rejected. |

Routes:

- `GET /v1/account/config` — public configuration (`enabled`, `publishable_key`; never a secret).
- `GET /v1/account` — the signed-in user from the Clerk bearer token (`sub` is the user id).
- `GET /v1/account/designs`, `POST /v1/account/designs` — list/save designs owned by that user.
- `GET /v1/account/designs/<id>` — one design owned by that user.

JWT verification accepts RS256/ES256 only and checks issuer, expiry and optional `azp`. The tables
(`users`, `designs`) are created with `CREATE TABLE IF NOT EXISTS` on both SQLite and Postgres.
