# Daily SOC & NOC GitHub Repo Automation

An automated daily pipeline that:
1. **Generates** a fresh, practical **SOC** (Security Operations Center) or **NOC** (Network Operations Center) tool, script, or shortcut every day using Gemini (or OpenAI).
2. **Emails you** via Gmail with a summary, file list, and **1-click "Approve & Push Publicly"** / **"Skip Today"** buttons.
3. **Publishes** a brand-new **public** GitHub repository automatically as soon as you click **Approve**.

---

## Architecture

- [`src/generate_tool.py`](src/generate_tool.py) — Calls Gemini/OpenAI to generate a self-contained SOC/NOC tool and saves it to `drafts/YYYY-MM-DD.json`.
- [`src/send_approval_email.py`](src/send_approval_email.py) — Signs the approval/skip links with HMAC-SHA256 and emails you via Gmail SMTP.
- [`webhook/worker.js`](webhook/worker.js) — Lightweight Cloudflare Worker that verifies the HMAC signature and triggers `publish.yml` via GitHub `workflow_dispatch`.
- [`src/publish_repo.py`](src/publish_repo.py) — Creates the new public GitHub repository and uploads all generated files.
- [`.github/workflows/daily_generate.yml`](.github/workflows/daily_generate.yml) — Daily cron (`09:00 UTC`).
- [`.github/workflows/publish.yml`](.github/workflows/publish.yml) — Triggered on approval.

---

## Setup Guide

### 1. Deploy the Approval Webhook (Cloudflare Worker — Free Tier)
1. Install Wrangler: `npm install -g wrangler`
2. Edit `webhook/wrangler.toml` with your `GH_OWNER` and `GH_CONTROL_REPO`.
3. Deploy from `webhook/`:
   ```bash
   wrangler login
   wrangler deploy
   wrangler secret put APPROVAL_SECRET
   wrangler secret put GH_PAT
   ```
4. Copy the deployed `*.workers.dev` URL — this is your `WEBHOOK_URL`.

### 2. Configure GitHub Repository Secrets
In your control repository on GitHub (**Settings → Secrets and variables → Actions**), add:
- `GEMINI_API_KEY` (or `OPENAI_API_KEY`)
- `GMAIL_USER` (your Gmail address)
- `GMAIL_APP_PASSWORD` (16-character Google App Password)
- `APPROVAL_RECIPIENT` (email address to receive the daily prompt)
- `WEBHOOK_URL` (your Cloudflare Worker URL)
- `APPROVAL_SECRET` (same random secret you gave Wrangler)
- `GH_PAT` (GitHub Personal Access Token with `repo` scope to create public repos)

### 3. Test It!
Go to **Actions → Daily SOC/NOC Tool Generator → Run workflow** to trigger your first draft and approval email immediately.
