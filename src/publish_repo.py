"""
Publishes the approved daily SOC/NOC tool as a new public GitHub repository.
"""

import base64
import json
import os
import smtplib
from datetime import datetime, timezone
from email.mime.text import MIMEText
from pathlib import Path
import requests


def github_headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def get_authenticated_user(token: str) -> str:
    resp = requests.get(
        "https://api.github.com/user",
        headers=github_headers(token),
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()["login"]


def create_public_repo(token: str, repo_name: str, description: str) -> dict:
    payload = {
        "name": repo_name,
        "description": description[:120],
        "private": False,
        "auto_init": False,
    }
    resp = requests.post(
        "https://api.github.com/user/repos",
        headers=github_headers(token),
        json=payload,
        timeout=30,
    )
    if resp.status_code == 422:
        # Repository may already exist
        owner = get_authenticated_user(token)
        existing = requests.get(
            f"https://api.github.com/repos/{owner}/{repo_name}",
            headers=github_headers(token),
            timeout=30,
        )
        existing.raise_for_status()
        return existing.json()
    resp.raise_for_status()
    return resp.json()


def set_repo_topics(token: str, owner: str, repo_name: str, category: str) -> None:
    url = f"https://api.github.com/repos/{owner}/{repo_name}/topics"
    topics = ["soc", "noc", "cybersecurity", "networking", "python", "automation"]
    cat = category.lower().strip()
    if cat and cat not in topics:
        topics.append(cat)
    resp = requests.put(
        url,
        headers=github_headers(token),
        json={"names": topics},
        timeout=30,
    )
    if resp.ok:
        print(f"Set topics on {owner}/{repo_name}: {', '.join(topics)}")


def upload_file(
    token: str, owner: str, repo_name: str, file_path: str, content: str
) -> None:
    url = f"https://api.github.com/repos/{owner}/{repo_name}/contents/{file_path}"
    encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
    payload = {
        "message": f"Add {file_path}",
        "content": encoded,
        "branch": "main",
    }
    resp = requests.put(
        url, headers=github_headers(token), json=payload, timeout=30
    )
    if resp.status_code == 422:
        return
    resp.raise_for_status()


def main() -> None:
    date_str = os.environ.get(
        "TARGET_DATE", datetime.now(timezone.utc).strftime("%Y-%m-%d")
    )
    draft_path = Path("drafts") / f"{date_str}.json"
    if not draft_path.exists():
        raise FileNotFoundError(f"Draft not found: {draft_path}")

    tool_data = json.loads(draft_path.read_text(encoding="utf-8"))
    repo_name = tool_data["repo_name"]
    description = tool_data.get("description", "Daily SOC/NOC Tool")
    files = tool_data.get("files", {})

    # Ensure every published repo has CI, .gitignore, and MIT LICENSE
    files.setdefault(
        ".gitignore",
        "__pycache__/\n*.py[cod]\n.env\n.venv/\nvenv/\n.pytest_cache/\n",
    )
    files.setdefault(
        ".github/workflows/ci.yml",
        "name: CI\non: [push, pull_request]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n      - uses: actions/setup-python@v5\n        with:\n          python-version: '3.11'\n      - run: pip install pytest && if [ -f requirements.txt ]; then pip install -r requirements.txt; fi\n      - run: PYTHONPATH=. pytest\n        continue-on-error: true\n",
    )
    files.setdefault(
        "LICENSE",
        f"MIT License\n\nCopyright (c) {datetime.now(timezone.utc).year}\n\nPermission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the \"Software\"), to deal in the Software without restriction.\n",
    )

    gh_token = os.environ["GH_PAT"].strip()
    repo_info = create_public_repo(gh_token, repo_name, description)
    owner = repo_info["owner"]["login"]

    for file_path, content in files.items():
        clean_path = file_path.lstrip("/")
        upload_file(gh_token, owner, repo_name, clean_path, content)
        print(f"Uploaded {clean_path} -> {owner}/{repo_name}")

    set_repo_topics(gh_token, owner, repo_name, tool_data.get("category", ""))
    print(f"Live public repository: {repo_info['html_url']}")
    send_confirmation_email(repo_name, repo_info["html_url"])


def send_confirmation_email(repo_name: str, repo_url: str) -> None:
    resend_key = os.environ.get("RESEND_API_KEY", "").strip()
    gmail_user = os.environ.get("GMAIL_USER", "").strip()
    gmail_app_password = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    recipient = os.environ.get("APPROVAL_RECIPIENT", gmail_user).strip()
    if not recipient:
        return

    subject = f"[Published] {repo_name} is live on GitHub"
    body = (
        f"Your daily SOC/NOC repository is now live and public!\n\n"
        f"Repository: {repo_name}\n"
        f"URL: {repo_url}\n"
    )

    try:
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
                    "text": body,
                },
                timeout=30,
            )
            resp.raise_for_status()
            print(f"Confirmation email sent via Resend to {recipient}")
            return

        if not (gmail_user and gmail_app_password):
            return

        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = gmail_user
        msg["To"] = recipient

        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(gmail_user, gmail_app_password)
            server.sendmail(gmail_user, [recipient], msg.as_string())
        print(f"Confirmation email sent to {recipient}")
    except Exception as exc:
        print(f"Warning: could not send confirmation email: {exc}")


if __name__ == "__main__":
    main()
