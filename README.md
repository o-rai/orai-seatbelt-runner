# ORAI Seatbelt trusted runner

Public GitHub Actions worker for [tryorai.com](https://www.tryorai.com) model audits.

The website stays in a **private** repo. When a user submits a Hugging Face model, Vercel dispatches `seatbelt_audit_queued` here. This workflow claims the job, runs Seatbelt, and posts verified scores back to the site API.

## Why public?

Private repos have limited free Actions minutes. This repo is public so audits can use free GitHub-hosted minutes. Secrets (`RUNNER_SECRET`, `HF_TOKEN`, `ORAI_API_BASE`) stay in Actions secrets — they are never committed.

## Triggers

**Submit only** via `repository_dispatch` (`seatbelt_audit_queued`). No cron.

## One-time setup

### 1. Actions secrets (this repo)

Settings → Secrets and variables → Actions:

| Secret | Value |
|---|---|
| `ORAI_API_BASE` | `https://www.tryorai.com` (no trailing slash) |
| `RUNNER_SECRET` | Same value as Vercel `RUNNER_SECRET` |
| `HF_TOKEN` | Hugging Face token (gated / rate limits) |

### 2. Vercel (website)

| Env | Value |
|---|---|
| `GITHUB_DISPATCH_REPO` | `OWNER/orai-seatbelt-runner` (this repo) |
| `GITHUB_DISPATCH_TOKEN` | PAT that can dispatch to this repo (`repo` or `public_repo`) |
| `RUNNER_SECRET` | Same as Actions secret above |

### 3. Enable Actions

Settings → Actions → General → allow Actions.

## Flow

1. User submits `org/model` on the website.
2. Website inserts `audits` row (`queued`) and POSTs `repository_dispatch`.
3. This Action claims via `POST /api/runner/claim`.
4. Seatbelt runs locally on the Action CPU (`SEATBELT_BACKEND=local`).
5. Results post to `POST /api/runner/complete` → leaderboard.

## Local dry run

```bash
export ORAI_API_BASE=https://www.tryorai.com
export RUNNER_SECRET=...
export HF_TOKEN=hf_...
export AUDIT_ID=<queued-uuid>
export SEATBELT_BACKEND=local
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r runners/requirements.txt
python runners/run_audit.py
```
