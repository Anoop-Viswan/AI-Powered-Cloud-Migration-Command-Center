# CI/CD pipeline (GitHub Actions + Render)

## Interface verification (live API checks)

`.github/workflows/interface-checks.yml` runs `scripts/verify_setup.py` against the real services (Pinecone, LLM, LangSmith, Tavily, Mermaid.ink). Pinecone and the LLM must pass.

**When it runs:** every Monday, and on demand (**Actions → Interface checks → Run workflow**). Run it by hand before a demo, or after changing keys, models or integration code.

**Why not on every PR:** until Dec 2026 it ran on every push and PR and was a required check on `main`. That made about four rounds of paid API calls per change, and an outage at any provider could block a merge, including a security fix. PRs are covered by mocked tests plus a real build and boot of the production image (`docker-build`).

**Setup:** add the API keys under **Secrets**, and the repository **variable** `RUN_INTERFACE_CHECKS` = `true` (needed for the weekly run only). Details: [CI-Config-and-Rerun.md](CI-Config-and-Rerun.md).

**Alternative:** have Render run `python scripts/verify_setup.py` as part of the start command, so a deploy with missing or invalid keys fails instead of going live.

---

## Logical sequence (recommended)

1. **CI first** – Add the GitHub Actions workflow so every push/PR runs tests (and frontend build). Protects `main` from broken code.
2. **Render deploy** – Connect the repo to Render and do the first deploy (manual or auto). Render can auto-deploy on push to `main`.
3. **Branch protection (optional)** – In GitHub repo Settings → Branches, require “CI” status check to pass before merging to `main`. Then only green builds get deployed.

Doing CI before deploy avoids shipping a broken build and then having to fix the pipeline later.

---

## What’s in place

### CI (`.github/workflows/ci.yml`)

- **Triggers:** Pull requests to `main`, `master` and `develop`; pushes to `main` and `master`.
- **Jobs:**
  - **backend-tests:** Python from `.python-version` (3.11 = prod), install from the hashed lockfile `requirements.txt` (edit `requirements.in`, then regenerate), run `pytest tests/ -m "not external"`. Skips interface connectivity tests (Pinecone, LLM, Tavily, Mermaid.ink) so no API keys are needed. `LANGCHAIN_TRACING_V2=false` so no LangSmith in CI.
  - **frontend-build:** Node 22 (from `frontend/.nvmrc`), `npm ci` + `npm run build` in `frontend/` so the same steps as the Dockerfile succeed.
  - **Security Checks:** Python CVEs (`.github/scripts/pip_audit_gate.py`), bandit, and `npm audit --audit-level=high`. A CVE with no fixed release can be accepted temporarily in `.github/pip-audit-exceptions.json`; the entry stops working when it expires or a fix ships.
  - **docker-build:** builds the production image and checks `/api/health`.
- **No secrets required** for CI; tests use mocks and in-memory SQLite.
- **Interface checks:** Run **before push** locally: `python scripts/verify_setup.py` or `pytest tests/test_interface_connectivity.py -v -m external`. See [Setup-and-Reference/Interface-Tests.md](../Setup-and-Reference/Interface-Tests.md). To see what checks ran and full error output: [Viewing-CI-Logs-and-Errors.md](Viewing-CI-Logs-and-Errors.md). Re-run tests without code change and where CI gets config (Secrets vs Variables): [CI-Config-and-Rerun.md](CI-Config-and-Rerun.md). In GitHub, the separate `interface-checks` workflow runs them weekly and on demand (see “Interface verification” above).

### CD (Render)

- **Option A – Render auto-deploy:** In Render dashboard, connect the GitHub repo and set “Auto-Deploy” on for the branch you use (e.g. `main`). Every push to `main` triggers a new deploy. If you add branch protection and require the “CI” check, only merges that pass CI will deploy.
- **Option B – Manual deploy:** Deploy from the Render dashboard (Deploy → Deploy latest commit) or follow [DEPLOY_RENDER.md](DEPLOY_RENDER.md) for the first time.
- **Option C – Deploy via Actions (optional):** You can add a job that calls [Render’s Deploy Hook](https://render.com/docs/deploy-hooks) after CI passes (e.g. on push to `main`). Useful if you want deploy only from a specific branch or with a manual workflow_dispatch. Not required if Render is already connected and auto-deploys.

---

## Enforcing “deploy only when CI passes”

1. GitHub repo → **Settings** → **Branches** → **Add rule** (or **Edit** the existing rule for `main`). Set **Branch name pattern** to `main`. Enable **Require status checks to pass before merging**. In "Status checks that are required", search and add the checks listed in step 2. Click **Create** or **Save**. Merges to `main` are then blocked until these checks pass.
2. In **Status checks that are required**, add **backend-tests**, **frontend-build**, **Security Checks** and **docker-build**. Do not add **interface-checks**: it does not run on PRs, so requiring it would block every merge.
3. Save. Merge to main is then allowed only when these checks are green.

---

## Optional: deploy hook from Actions

If you prefer to trigger Render deploy explicitly from Actions (e.g. after tests pass on `main`):

1. In Render dashboard: your service → **Settings** → **Deploy Hook** → copy the URL.
2. Add it as a GitHub secret, e.g. `RENDER_DEPLOY_HOOK`.
3. Add a job to `.github/workflows/ci.yml` (or a separate `deploy.yml`) that runs after `backend-tests` and `frontend-build`, only on `main`, and calls the hook:

```yaml
deploy:
  needs: [backend-tests, frontend-build]
  if: github.ref == 'refs/heads/main' && github.event_name == 'push'
  runs-on: ubuntu-latest
  steps:
    - name: Trigger Render deploy
      run: curl -X POST "${{ secrets.RENDER_DEPLOY_HOOK }}"
```

Then Render builds from the same commit that passed CI. Many teams skip this and rely on Render’s native “Deploy on push” plus branch protection.
