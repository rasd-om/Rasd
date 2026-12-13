# The public demo on github.io

**Address:** https://rasd-om.github.io/Rasd/

## What it is

The real RASD interface, built in a special mode in which every API call is answered **inside your
browser** from a recording of the real system. There is no server, no database and nothing to log in
to — which is why it is safe to put on a public address.

The recording comes from the genuine engine. `backend/scripts/export_demo.py` generates a synthetic
population of 1,200 customers, runs the three agents and the workflow over it, and records every
response through the real API. On top of that recording the browser re-applies the server's rules:

- each role's permissions, so `branch1` still sees only the branch inbox
- case visibility, so an analyst still cannot open another analyst's case
- the case state machine, optimistic version checks, and separation of duties — nobody approves
  their own closure, report or policy change
- committee quorum
- an audit trail, hash-chained in the browser, which the auditor can verify

Sign in with any demo account; the password for every account is `demo`, and the sign-in page lists
them. What you change stays in that browser tab — sign out and back in as another role and it is
still there — until you close the tab or press **Reset demo**.

## What it is not

- **Not the analysis engine.** Re-analysis, policy replay, uploads, data import and benchmark runs
  need the server, and say so when you try them. Where a workflow step would normally trigger
  re-analysis (accepting a branch verification, for instance), the case moves on and its timeline
  records that the engine was not run.
- **Not secure, and not meant to be.** Every record ships to the browser. That is fine for synthetic
  data and would be unacceptable for anything else. The demo password protects nothing.
- **Not 50,000 customers.** The demo carries 1,200, to keep the page light — about 3 MB in total,
  with each customer's detail fetched only when opened. The **Simulation lab** shows the benchmark
  from the full 50,000-customer run, recorded from that run.
- **Audit verification is weaker than on the server.** The server recomputes every hash in the
  database. The browser cannot recompute the hashes of recorded entries, so for those it checks that
  each entry names its predecessor's hash; entries written in your browser are fully re-hashed.

## Publishing it — one-time setup by the repository owner

GitHub Pages has to be switched on in the repository settings:

1. **Make Pages available.** On a free GitHub plan, Pages works only for **public** repositories.
   Either make the repository public (Settings → General → Danger Zone → Change visibility), or use a
   paid plan, which allows Pages from a private repository. Either way, **the published site itself
   is public** — that is what github.io is.
2. **Choose the source.** Settings → Pages → Build and deployment → Source: **GitHub Actions**.
3. **Publish.** Actions → *GitHub Pages demo* → **Run workflow**. After that, every push to `main`
   republishes it automatically.

Until step 2 is done, the workflow still builds the demo on every push — so a change that breaks it
is caught — and its summary says what to switch on, rather than failing.

## The address

A GitHub Pages address is `https://<owner>.github.io/<repository>/`, so this repository (`Rasd` in the
`rasd-om` organisation) is served at `https://rasd-om.github.io/Rasd/`. Renaming the repository to
exactly `rasd-om.github.io` would serve it from `https://rasd-om.github.io/` instead; the workflow
detects that name and builds for the root automatically. Renaming changes the address, and GitHub
does not redirect the old one.

## Refreshing the recording

The recording lives in `frontend/demo-data/`. To regenerate it from a fresh synthetic population, run
these from the `backend` folder with a dedicated database configured in the `RASD_*` variables:

```bash
python -m rasd.cli migrate
```

```bash
python -m rasd.cli bootstrap
```

```bash
python -m rasd.cli generate --tenant SYNBANK --customers 1200
```

```bash
python -m rasd.cli analyze --tenant SYNBANK
```

```bash
python -m rasd.cli demo --tenant SYNBANK --count 24
```

```bash
python scripts/export_demo.py --out ../frontend/demo-data
```

To preview locally, from the `frontend` folder:

```bash
npm run dev:demo
```
