# RASD — رصد

Bilingual financial-intelligence and compliance orchestration platform for banks, exchange houses
and other financial institutions. RASD reads the records an institution already holds, runs three
deterministic analysis agents over them, and routes each customer to **monitor**, **verification
needed** or **human review** with the evidence that led to that decision attached.

**This build runs on synthetic data only.** Every customer, transaction and document in the demo
tenants is generated. Nothing is submitted to any authority, and no customer data leaves the
deployment. See [docs/security-limitations.md](docs/security-limitations.md) and
[docs/known-issues.md](docs/known-issues.md) before drawing conclusions from anything here.

---

## What it does

| Part | What it is |
| --- | --- |
| **A1 Identity** | Checks KYC completeness and freshness, cross-script name matching (Arabic ↔ English), duplicate records, conflicting identifiers, screening-list candidates. |
| **A2 Relationship & network** | Beneficial-ownership conflicts, trade documents (invoice vs shipment vs payment), unit-price anomalies against peers, third-party payments, digital-asset provenance. |
| **A3 Adaptive behaviour** | Each customer against *their own* deseasonalised baseline, not a fixed threshold. Verified context (a sold property, a new salary) explains a deviation instead of flagging it. |
| **Decision fusion** | Combines the agents, counts correlated evidence once, and produces a route, a priority, a rationale and a recommended next action. |
| **Case lifecycle** | Alert → case → analyst → branch verification → re-analysis → manager approval → committee, with SLA, separation of duties and a complete audit trail. |
| **Branch verification** | A branch officer sees only the fields being asked about — never the risk score, the alert or the case. |
| **Reports** | Internal summaries and STR drafts, built from stored evidence, approved by a second person. **RASD never submits them anywhere.** |
| **Simulation lab** | 50,000 synthetic customers, ~1.08 M transactions, benchmarked against a documented baseline rule set. |

---

## Running it

You need **Docker Desktop** (Windows/macOS) or Docker Engine with the Compose plugin (Linux).

On an **Apple Silicon Mac** (M1–M5) everything runs natively on ARM64, and Rosetta is not needed.
The backend image was built for `linux/arm64` and run: Python 3.13, psycopg, Argon2, cryptography
and SQLAlchemy all load, the API assembles its 97 routes, row-level security behaves correctly, and
the analysis engine produced the expected routing over 300 customers. All five base images publish
`linux/arm64` builds and every compiled dependency ships an ARM64 wheel, so nothing is compiled
during the build.

> **Where to type these commands.**
> On **Windows**, open **PowerShell** (press the Windows key, type `powershell`, press Enter) — not
> Command Prompt, because the multi-line commands below use PowerShell syntax.
> On **macOS or Linux**, open **Terminal**.
> Every command is run from the folder you cloned this repository into.

### 0. Get the code and install Docker

Install **Docker Desktop** from https://www.docker.com/products/docker-desktop/ and start it. Wait
until its whale icon says *Engine running*.

Then download this repository. If you have Git:

```bash
git clone https://github.com/sultanius24-ops/Ali-s-project.git
```

```bash
cd Ali-s-project
```

No Git? On the GitHub page click the green **Code** button, choose **Download ZIP**, unzip it, then
open PowerShell or Terminal in the unzipped folder.

### 1. Create your settings file

This generates strong random secrets and writes them to a `.env` file. It also prints the password
you will use to sign in — **write that down**.

Windows (PowerShell):

```powershell
.\scripts\setup.ps1
```

macOS / Linux (Terminal):

```bash
bash scripts/setup.sh
```

If PowerShell refuses to run the script, allow local scripts for this window only:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

> Prefer to do it by hand? Copy `.env.example` to `.env` and fill in every empty value yourself.
> `RASD_FIELD_ENCRYPTION_KEY` must be a Fernet key: 32 random bytes in URL-safe base64.

### 2. Start the database and build the images

```bash
docker compose up -d --build
```

The first build takes several minutes. Wait until `docker compose ps` shows `db` as `healthy`.

If a build fails behind a corporate TLS-inspecting proxy, add your organisation's CA certificate to
the image before the `pip install` and `npm ci` steps.

### 3. Create the database schema

```bash
docker compose run --rm api python -m rasd.cli migrate
```

### 4. Create the tenants and demo users

```bash
docker compose run --rm api python -m rasd.cli bootstrap
```

This prints the list of accounts it created. They all use the password you put in
`RASD_BOOTSTRAP_PASSWORD`.

### 5. Generate the synthetic dataset (about 1 minute)

```bash
docker compose run --rm api python -m rasd.cli generate --tenant SYNBANK
```

### 6. Analyse the whole population (about 2 minutes)

```bash
docker compose run --rm api python -m rasd.cli analyze --tenant SYNBANK
```

### 7. Seed some workflow state (optional but recommended)

```bash
docker compose run --rm api python -m rasd.cli demo --tenant SYNBANK
```

Without this, every case sits untouched in the queue. This moves about forty of them through the
real workflow — assigned to analysts, some under review, some verification requests waiting in the
branch inboxes, a couple of branch responses awaiting review, a few report drafts and a few closures
waiting for a manager — so each role has something to look at when you sign in. It uses the same
services the API uses, so every rule and every audit entry applies.

### 8. Open the application

Go to **http://localhost:8080** in your browser and sign in.

| Sign in as | To see |
| --- | --- |
| `analyst1` | Customers, analysis and evidence, their own cases |
| `senior1` | All cases, assignment, baseline approvals |
| `manager1` | Approvals, reports, audit log, policies |
| `manager2` | The second approver (separation of duties needs two people) |
| `committee1` … `committee3` | Committee decisions |
| `branch1` | The branch inbox only — no risk data at all |
| `auditor1` | The audit log only |
| `admin` | Users and roles |
| `simop1` | The simulation lab |

Use the globe button in the top bar to switch between **العربية** and **English**. The whole
interface mirrors to right-to-left in Arabic.

### 9. Run the benchmark (optional, about 1 minute)

```bash
docker compose run --rm api python -m rasd.cli benchmark --split test
```

Or sign in as `simop1` and use the **Simulation lab** screen. Results are explained in
[docs/benchmark-report.md](docs/benchmark-report.md).

### Using it from your iPad or phone

The interface works on phones and tablets. While it runs on your computer, any device **on the same
Wi-Fi** can open it.

Find your computer's address. On a Mac, in Terminal:

```bash
ipconfig getifaddr en0
```

On Windows, in PowerShell:

```powershell
(Get-NetIPAddress -AddressFamily IPv4 -InterfaceAlias Wi-Fi).IPAddress
```

It prints something like `192.168.1.24`. On the iPad or phone, open Safari or Chrome and go to
`http://192.168.1.24:8080` — using your own number.

If it does not load, your computer's firewall is blocking it. On a Mac: System Settings → Network →
Firewall, and allow Docker. On Windows, allow Docker when the firewall prompt appears.

This only works **on your own network**. Reaching it from anywhere on the internet is a different
matter — see *Access from anywhere* below.

### Access from anywhere

**To show RASD to someone, use the public demo:** `https://sultanius24-ops.github.io/Ali-s-project/`
— the real interface, answering in the browser from a recording of the real engine on 1,200
synthetic customers. No server, nothing to install; sign in with any listed account, password `demo`.
It needs GitHub Pages switching on once; see [docs/pages-demo.md](docs/pages-demo.md) for that, and
for what the demo can and cannot do.

GitHub Pages only serves files, so it cannot run the full application, which needs a database, a
server and a background worker. To use the real system from anywhere you need it running somewhere
reachable. Two ways, in order of preference:

1. **A private network, such as Tailscale** (free for personal use). Install it on your computer and
   your devices; they then reach each other from anywhere as if on the same Wi-Fi, and nobody else
   can. No public address, no exposure. This is the right choice for a demo. Step-by-step:
   [docs/remote-access.md](docs/remote-access.md).
2. **A cloud server.** Only after the hardening in
   [docs/security-limitations.md](docs/security-limitations.md) is done — at minimum HTTPS, secrets
   in a vault, `RASD_ENVIRONMENT=production` with MFA enforced, and the audit log shipped
   off-server. Do **not** put this build on a public address as it stands: it serves plain HTTP and
   has not been penetration-tested.

### Stopping

```bash
docker compose down
```

To also delete the database and uploaded files:

```bash
docker compose down -v
```

---

## Running it without Docker (for development)

You need Python 3.13, Node.js 22 and PostgreSQL 16 installed locally.

```bash
cd backend
python -m venv ../.venv
../.venv/bin/pip install -e ".[dev]"
```

Create the database roles (as a PostgreSQL superuser):

```bash
RASD_OWNER_PASSWORD=... RASD_APP_PASSWORD=... RASD_EVAL_PASSWORD=... bash deploy/postgres/init-roles.sh
```

Then, from the `backend` folder, with the `RASD_*` variables set:

```bash
python -m rasd.cli migrate
```

```bash
python -m rasd.cli bootstrap
```

```bash
uvicorn rasd.main:app --reload --port 8000
```

In a second window, start the background worker:

```bash
cd backend && python -m rasd.cli worker
```

In a third window, start the interface:

```bash
cd frontend && npm install && npm run dev
```

The development interface is at **http://localhost:5173** and proxies `/api` to port 8000.

---

## Tests

Backend (needs a reachable PostgreSQL; it creates its own tenants and users per run):

```bash
cd backend && pytest -q
```

Frontend:

```bash
cd frontend && npm test && npm run typecheck
```

What the tests cover, and what they do not, is set out in
[docs/test-report.md](docs/test-report.md).

---

## Repository layout

```
backend/            FastAPI application, agents, services, migrations, CLI, tests
  rasd/agents/      A1 identity, A2 relationship, A3 behaviour, decision fusion
  rasd/api/         HTTP layer: routers, authentication, pagination, auditing
  rasd/services/    Case lifecycle, verification, reports, ingestion, jobs, policy
  rasd/simulation/  Synthetic data generator and benchmark harness
  migrations/       Alembic schema, row-level security, triggers, grants
frontend/           React + TypeScript interface (Arabic RTL / English LTR)
brand/              The RASD logo as SVG (dark, light and teal)
deploy/             PostgreSQL role setup, nginx configuration
docs/               Traceability, decisions, limitations, known issues, reports
```

---

## Documentation

- [docs/walkthrough.md](docs/walkthrough.md) — **a guided tour of the running system, start here**
- [docs/remote-access.md](docs/remote-access.md) — open it from your phone, anywhere, privately
- [docs/pages-demo.md](docs/pages-demo.md) — the public browser-only demo on github.io
- [docs/architecture.md](docs/architecture.md) — how the pieces fit together
- [docs/traceability.md](docs/traceability.md) — specification requirement → where it is implemented → how it was verified
- [docs/adr/](docs/adr/) — the significant engineering decisions and why
- [docs/security.md](docs/security.md) — the security model
- [docs/security-limitations.md](docs/security-limitations.md) — **what this build does not protect against**
- [docs/known-issues.md](docs/known-issues.md) — **what is incomplete or unverified**
- [docs/benchmark-report.md](docs/benchmark-report.md) — measured results, with hardware and caveats
- [docs/test-report.md](docs/test-report.md) — what is tested and what is not
- [docs/api.md](docs/api.md) — the HTTP contract

---

## Licence and status

Engineering build for evaluation on synthetic data. It has not been penetration-tested,
independently reviewed, or assessed against any regulatory framework, and it is not ready for
production use with real customer data. The market figures and competitor names in the original
brief are unverified research notes, not findings of this project.
