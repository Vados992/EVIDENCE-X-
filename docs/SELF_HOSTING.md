# Self-hosting EVIDENCE-X

This is the supported clean-install procedure for a single-machine, controlled test deployment. It uses Docker Compose and PostgreSQL 16. The API binds to loopback only by default; it is not a public production deployment.

## 1. Requirements

- Docker Engine with the Docker Compose v2 plugin, or Docker Desktop with Compose enabled.
- Git.
- Python 3.11 or newer **only to generate secrets and run the smoke-check client**. The application itself runs in containers.
- At least 2 CPU cores and 4 GB RAM recommended; free disk space for the database and captured source documents.
- Outbound HTTPS access to the official sources you intend to query.

Check versions:

```text
docker --version
docker compose version
git --version
python --version
```

## 2. Clone the repository

### Windows PowerShell

```powershell
git clone https://github.com/Vados992/EVIDENCE-X-.git
Set-Location EVIDENCE-X-
Copy-Item .env.example .env
```

### Linux

```bash
git clone https://github.com/Vados992/EVIDENCE-X-.git
cd EVIDENCE-X-
cp .env.example .env
```

### macOS

```bash
git clone https://github.com/Vados992/EVIDENCE-X-.git
cd EVIDENCE-X-
cp .env.example .env
```

## 3. Generate secrets before the first launch

The repository includes a standard-library-only generator. It creates three independent secrets in `.env` and does not print their values.

Windows PowerShell:

```powershell
python tools/generate_secrets.py
```

Linux/macOS:

```bash
python3 tools/generate_secrets.py
```

The generator replaces only the example placeholders. It will not rotate already configured secrets. **Do not manually regenerate or replace `EVIDENCE_X_EVIDENCE_KEY` after evidence has been stored:** existing encrypted evidence will become unreadable. Keep a secure offline backup of this key.

Check that `.env` is excluded from Git:

```bash
git status --short
```

Do not commit `.env`, paste secrets into issues, or share them in screenshots. On Linux/macOS, the generator also restricts `.env` permissions to the current user where supported.

## 4. Environment variables

The Compose deployment reads `.env`. Three variables are mandatory:

| Variable | Required | Purpose / format |
|---|---:|---|
| `POSTGRES_PASSWORD` | Yes | Random PostgreSQL password. Generator creates it. |
| `EVIDENCE_X_API_KEY` | Yes | Administrator API key, at least 32 characters. Send as `X-Evidence-Key`. |
| `EVIDENCE_X_EVIDENCE_KEY` | Yes | Fernet key used to encrypt captured evidence bytes. Back it up separately from the database. |

Optional access-control and signing settings:

| Variable | Default | Purpose |
|---|---|---|
| `EVIDENCE_X_KEY_ROLES_JSON` | `{}` | JSON object mapping SHA-256 API-key digests to actor/role objects. Keep raw API keys out of this map. |
| `EVIDENCE_X_SIGNING_PRIVATE_KEY` | empty | Optional Ed25519 signing private key. Keep private material secret. |
| `EVIDENCE_X_SIGNING_KEY_ID` | empty | Identifier for the optional signing key. |
| `EVIDENCE_X_TRUSTED_SIGNERS_JSON` | `{}` | JSON trust map for configured signers. |
| `COMPANIES_HOUSE_API_KEY` | empty | Optional key for UK Companies House lookups. |

Optional source-sync worker settings:

| Variable | Default | Purpose / format |
|---|---|---|
| `EVIDENCE_X_GLEIF_LEIS` | empty | Comma-separated LEI identifiers. |
| `EVIDENCE_X_TED_QUERIES` | `[]` | JSON array of TED query strings. |
| `EVIDENCE_X_FT_KEYWORDS` | `[]` | JSON array of Funding & Tenders search terms. |
| `EVIDENCE_X_FR_SIRENS` | empty | Comma-separated French SIREN identifiers. |
| `EVIDENCE_X_UK_NUMBERS` | empty | Comma-separated UK Companies House numbers. Requires the optional API key. |
| `EVIDENCE_X_EURLEX_CELEX` | empty | Comma-separated CELEX identifiers. |
| `EVIDENCE_X_INCLUDE_BULK` | `0` | Set to `1` to opt into monthly/bulk CORDIS and declarations archives. |
| `EVIDENCE_X_CORDIS_KEYWORDS` | `[]` | JSON array; used only when bulk ingestion is enabled. |
| `EVIDENCE_X_INTERESTS_TERMS` | `[]` | JSON array; used only when bulk ingestion is enabled. |
| `SYNC_INTERVAL_SECONDS` | `21600` | Source-sync interval in seconds; loop mode requires at least 3600. |
| `EVIDENCE_X_V5_ENABLED` | `0` | Set to `1` to enable bounded structured v0.5 sources. |
| `EVIDENCE_X_V5_CORDIS_GRANTS` | `[]` | JSON array of CORDIS grant identifiers. |
| `EVIDENCE_X_V5_FUNDING_TERMS` | `[]` | JSON array of structured funding search terms. |
| `EVIDENCE_X_V5_CELEX_IDS` | `[]` | JSON array of CELEX identifiers. |
| `DISCOVERY_POLL_SECONDS` | `60` | Discovery Worker polling interval, 10–3600 seconds. |

`EVIDENCE_X_BORME_DATES` remains in the example configuration for compatibility with the BORME workstream; the current `app.worker` cycle does not consume it. Empty optional values are valid. JSON-valued variables must contain valid JSON, not shell-style comma-separated lists.

### Windows PowerShell validation

Run the repository's Windows preflight from PowerShell:

```powershell
.\tools\windows_install_check.ps1
```

This checks the required commands, generates missing first-install secrets without printing them, confirms that `.env` is ignored by Git, validates the API/Fernet key formats, and parses the Compose model. It does not start containers.

For a full local Windows runtime check, use Docker Desktop with the Linux container engine enabled, then run:

```powershell
.\tools\windows_install_check.ps1 -StartStack
```

The full check builds and starts the stack and runs the same API/database/Discovery Worker smoke test used by the Linux CI job. The stack is left running and the database volume is preserved. Run this only on a fresh test deployment before adding real evidence. The GitHub Windows job validates the PowerShell install path and Compose configuration; the full Linux-container runtime check must be run on a Windows machine with Docker Desktop in Linux-container mode.

## 5. Start the stack

From the repository root:

```bash
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

Compose starts PostgreSQL, runs Alembic migrations, and then starts the API, source-sync worker, and Discovery Worker. The API is available only on the local machine at `http://127.0.0.1:8018`.

Inspect logs:

```bash
docker compose logs --tail=100 api discovery-worker worker migrate postgres
```

## 6. Verify API readiness and authentication

Use the API key stored in `.env`. Do not put it in a public terminal recording or screenshot.

Linux/macOS:

```bash
set -a
. ./.env
set +a
curl -i -H "X-Evidence-Key: $EVIDENCE_X_API_KEY" http://127.0.0.1:8018/health/ready
```

Windows PowerShell:

```powershell
$envLines = Get-Content .env | Where-Object { $_ -match '^[A-Za-z_][A-Za-z0-9_]*=' }
foreach ($line in $envLines) {
  $parts = $line -split '=', 2
  [Environment]::SetEnvironmentVariable($parts[0], $parts[1], 'Process')
}
Invoke-RestMethod -Headers @{ 'X-Evidence-Key' = $env:EVIDENCE_X_API_KEY } -Uri 'http://127.0.0.1:8018/health/ready'
```

Expected readiness fields:

- `database`: `postgresql`
- `schema_migrated`: `true`
- `encryption_configured`: `true`
- `state`: `ready_for_controlled_testing_not_public_production`

A request without the API key should return HTTP 401. Readiness is an authenticated check, not a production-security certification.

## 7. Create discovery campaigns and verify the worker

Create the ten idempotent starter campaigns:

Linux/macOS:

```bash
curl -sS -X POST -H "X-Evidence-Key: $EVIDENCE_X_API_KEY" \
  http://127.0.0.1:8018/v17/discovery/campaigns/bootstrap-vaccine-case
```

Windows PowerShell:

```powershell
$headers = @{ 'X-Evidence-Key' = $env:EVIDENCE_X_API_KEY }
Invoke-RestMethod -Method Post -Headers $headers -Uri 'http://127.0.0.1:8018/v17/discovery/campaigns/bootstrap-vaccine-case'
```

Check campaign schedules:

```text
GET /v17/discovery/campaigns
```

The Discovery Worker polls due campaigns on `DISCOVERY_POLL_SECONDS`. Check its logs for `campaign run:` entries:

```bash
docker compose logs --since=10m discovery-worker
```

Review captured discovery hits:

```text
GET /v17/discovery/hits
```

A worker run can be recorded as failed or blocked if an external provider is unavailable, rate-limits the request, or changes its response. That is different from a worker startup failure. Search hits are leads, not proof; a zero-result run is not proof that no records exist.

## 8. Automated clean-install smoke test

After starting the stack, run:

```bash
python tools/smoke_compose.py
```

The smoke test checks authenticated readiness, rejection of an unauthenticated readiness request, campaign bootstrap, a running Discovery Worker container, and a campaign execution recorded by that worker. It uses an official Bundestag RSS feed as the worker execution target. The test does not claim that every external source is available or that every campaign returns hits.

The GitHub Actions workflow `.github/workflows/compose-smoke.yml` runs the same test from a clean checkout and fresh PostgreSQL volume.

## 9. Stop, restart and back up

```bash
docker compose stop
docker compose start
docker compose down
```

`docker compose down` preserves the named PostgreSQL volume. **`docker compose down -v` deletes the database volume and all stored evidence.** Do not use it as a routine stop command.

Back up the database:

```bash
docker compose exec -T postgres pg_dump -U evidence_x -d evidence_x -Fc > evidence_x.dump
```

Back up the Fernet key from `.env` separately in a secure password manager or offline secret store. A database backup without the matching encryption key is insufficient to recover encrypted evidence. Test restores periodically.

## 10. Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| `docker: 'compose' is not a docker command` | Compose v2 plugin missing or Docker Desktop not running | Install/update Docker Desktop or the Docker Compose v2 plugin; restart Docker. |
| `Cannot connect to the Docker daemon` | Docker Engine is stopped or user lacks permission | Start Docker Desktop/Engine; on Linux check Docker service and user permissions. |
| `ModuleNotFoundError: cryptography` | Old instructions or manual key-generation command used | Use `python tools/generate_secrets.py`; it uses only the Python standard library. |
| `Set long database password` | `POSTGRES_PASSWORD` is still a placeholder | Run the secret generator and confirm `.env` is in the repository root. |
| `Set 32+ character admin key` or API startup fails | API key missing/too short | Run the generator; do not use the example placeholder. |
| `Evidence encryption is mandatory...` or readiness says encryption is false | Fernet key missing or invalid | Generate a key before first use. If data already exists, restore the original key; do not replace it. |
| PostgreSQL container is unhealthy | Database startup, disk, or password issue | Run `docker compose logs postgres`; confirm free disk space and the password in `.env`. |
| `alembic upgrade head` fails | Database unavailable or migration error | Inspect `docker compose logs migrate postgres`; fix the reported cause before restarting the API. Do not delete the volume to hide a migration problem. |
| API returns HTTP 401 | Missing or incorrect `X-Evidence-Key` | Use the exact `EVIDENCE_X_API_KEY` value from the active `.env`. |
| API readiness returns 503 | PostgreSQL schema not at Alembic head, or encryption not configured | Check `/health/ready`, migration logs and required environment variables. |
| Discovery Worker is running but no campaign has run | No enabled campaign is due, or worker has not reached its next poll | Bootstrap campaigns, wait at least one poll interval, then inspect worker logs. |
| Discovery run is `failed` or `blocked` | External source timeout, rate limit, DNS/TLS issue, or upstream format change | Inspect worker logs; retry later and check the official source independently. Do not interpret this as evidence that no records exist. |
| Port 8018 is already allocated | Another local service uses the port | Stop the conflicting process or change the host-side port mapping in `compose.yaml`; keep the container port at 8018. |
| Evidence cannot be decrypted after restore | Wrong/missing Fernet key | Restore the exact key that encrypted the database records. There is no automatic key recovery. |

## Security and evidence-handling boundaries

- Keep the API bound to loopback unless a reviewed TLS reverse proxy, firewall, authentication and access-control design is in place.
- Do not expose port 8018 directly to the internet.
- Store database backups and the Fernet key separately, with restricted access.
- Hashes establish byte-level integrity of captured local files; they do not prove that the source's claims are true or legally admissible.
- TED and Funding & Tenders search responses are discovery leads, not contracts or proof of payment.
- RSS feeds cover the publications exposed by those feeds; they are not complete historical archives.
- OCR for image-only PDFs and exhaustive portal coverage are not claimed.
- CI and this smoke test validate a controlled test deployment, not 24/7 availability, penetration resistance, or production certification.
