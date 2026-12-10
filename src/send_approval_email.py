"""
Sends the daily approval email via Gmail SMTP with 1-click signed
Approve & Push / Skip Today buttons.
"""

import hashlib
import hmac
import html
import json
import os
import smtplib
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from urllib.parse import urlencode
import requests


def sign_token(secret: str, date_str: str, repo_name: str, action: str) -> str:
    message = f"{date_str}:{repo_name}:{action}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def build_html_email(
    tool_data: dict, approve_url: str, reject_url: str
) -> str:
    title = html.escape(tool_data.get("title", "Daily SOC/NOC Tool"))
    category = html.escape(tool_data.get("category", "SOC/NOC"))
    repo_name = html.escape(tool_data.get("repo_name", ""))
    description = html.escape(tool_data.get("description", ""))
    summary = html.escape(tool_data.get("summary", ""))
    date_str = html.escape(tool_data.get("date", ""))

    files = tool_data.get("files", {})
    file_list_html = "".join(
        f"<li style='margin:4px 0;font-family:monospace;font-size:13px;'>{html.escape(fname)}</li>"
        for fname in files.keys()
    )

    preview_html = ""
    for fname, content in files.items():
        if fname.lower() != "readme.md" and not fname.startswith("tests/"):
            lines = content.splitlines()[:35]
            snippet = html.escape("\n".join(lines))
            if len(content.splitlines()) > 35:
                snippet += "\n..."
            preview_html = f"""
      <div style="margin:16px 0;">
        <div style="font-size:13px;font-weight:600;color:#334155;margin-bottom:6px;">Code Preview ({html.escape(fname)}):</div>
        <pre style="background:#0f172a;color:#e2e8f0;padding:12px 14px;border-radius:8px;font-size:12px;line-height:1.45;overflow-x:auto;margin:0;"><code>{snippet}</code></pre>
      </div>"""
            break

    badge_color = "#dc2626" if category.upper() == "SOC" else "#2563eb"

    return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#f4f4f5;margin:0;padding:24px;">
  <div style="max-width:600px;margin:0 auto;background:#ffffff;border-radius:12px;overflow:hidden;box-shadow:0 2px 8px rgba(0,0,0,0.08);">
    <div style="background:#0f172a;color:#ffffff;padding:20px 24px;">
      <span style="display:inline-block;background:{badge_color};color:#fff;font-size:11px;font-weight:700;padding:3px 8px;border-radius:999px;letter-spacing:0.5px;">{category}</span>
      <h1 style="margin:10px 0 4px;font-size:20px;">{title}</h1>
      <p style="margin:0;color:#94a3b8;font-size:13px;">Daily GitHub Repo Proposal &bull; {date_str}</p>
    </div>

    <div style="padding:24px;">
      <p style="margin:0 0 12px;font-size:15px;color:#1e293b;line-height:1.5;">{summary}</p>

      <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:14px 16px;margin:16px 0;">
        <div style="font-size:12px;color:#64748b;text-transform:uppercase;font-weight:600;">Proposed Public Repository</div>
        <div style="font-family:monospace;font-size:15px;font-weight:700;color:#0f172a;margin-top:4px;">{repo_name}</div>
        <div style="font-size:13px;color:#475569;margin-top:4px;">{description}</div>
      </div>

      <div style="margin:16px 0;">
        <div style="font-size:13px;font-weight:600;color:#334155;margin-bottom:6px;">Included Files:</div>
        <ul style="margin:0;padding-left:20px;color:#334155;">
          {file_list_html}
        </ul>
      </div>
      {preview_html}

      <div style="margin-top:28px;text-align:center;">
        <a href="{approve_url}" style="display:inline-block;background:#16a34a;color:#ffffff;text-decoration:none;font-weight:600;font-size:15px;padding:12px 24px;border-radius:8px;margin-right:10px;">
          &#10003; Approve &amp; Push Publicly
        </a>
        <a href="{reject_url}" style="display:inline-block;background:#e2e8f0;color:#334155;text-decoration:none;font-weight:600;font-size:14px;padding:12px 20px;border-radius:8px;">
          Skip Today
        </a>
      </div>
    </div>

    <div style="background:#f8fafc;padding:14px 24px;border-top:1px solid #e2e8f0;font-size:12px;color:#64748b;text-align:center;">
      Clicking Approve will create a live, public GitHub repository for <strong>{repo_name}</strong>.
    </div>
  </div>
</body>
</html>"""


def main() -> None:
    date_str = os.environ.get(
        "TARGET_DATE", datetime.now(timezone.utc).strftime("%Y-%m-%d")
    )
    draft_path = Path("drafts") / f"{date_str}.json"
    if not draft_path.exists():
        raise FileNotFoundError(f"Draft not found: {draft_path}")

    tool_data = json.loads(draft_path.read_text(encoding="utf-8"))
    repo_name = tool_data["repo_name"]

    resend_key = os.environ.get("RESEND_API_KEY", "").strip()
    gmail_user = os.environ.get("GMAIL_USER", "").strip()
    gmail_app_password = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    recipient = os.environ.get("APPROVAL_RECIPIENT", gmail_user).strip()
    webhook_url = os.environ["WEBHOOK_URL"].rstrip("/")
    approval_secret = os.environ["APPROVAL_SECRET"].strip()

    approve_token = sign_token(approval_secret, date_str, repo_name, "approve")
    reject_token = sign_token(approval_secret, date_str, repo_name, "reject")

    approve_url = f"{webhook_url}/approve?" + urlencode(
        {"date": date_str, "repo": repo_name, "token": approve_token}
    )
    reject_url = f"{webhook_url}/reject?" + urlencode(
        {"date": date_str, "repo": repo_name, "token": reject_token}
    )

    subject = f"[Daily {tool_data.get('category', 'SOC/NOC')}] Approve GitHub Push: {tool_data.get('title', repo_name)}"
    html_body = build_html_email(tool_data, approve_url, reject_url)

    if resend_key:
        resp = requests.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {resend_key}",
                "Content-Type": "application/json",
            },
            json={
                "from": "Daily SOC/NOC <onboarding@resend.dev>",
                "to": [recipient],
                "subject": subject,
                "html": html_body,
            },
            timeout=30,
        )
        resp.raise_for_status()
        print(f"Approval email sent via Resend to {recipient} for {repo_name}")
        return

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = gmail_user
    msg["To"] = recipient

    plain_text = (
        f"Daily {tool_data.get('category')} Tool: {tool_data.get('title')}\n"
        f"Repo: {repo_name}\n"
        f"Summary: {tool_data.get('summary')}\n\n"
        f"Approve & Push Publicly: {approve_url}\n"
        f"Skip Today: {reject_url}\n"
    )

    msg.attach(MIMEText(plain_text, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(gmail_user, gmail_app_password)
        server.sendmail(gmail_user, [recipient], msg.as_string())

    print(f"Approval email sent to {recipient} for {repo_name}")


if __name__ == "__main__":
    main()
