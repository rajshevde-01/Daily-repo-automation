"""
Daily SOC & NOC Tool / Shortcut Generator.

Uses the Gemini API (or OpenAI API fallback) to generate a practical,
ready-to-use SOC or NOC tool, script, or shortcut and saves it to
drafts/YYYY-MM-DD.json.
"""

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
import requests


SYSTEM_PROMPT = """You are a principal Security Operations Center (SOC) and Network Operations Center (NOC) architect.
Generate ONE comprehensive, multi-file, production-grade SOC or NOC project (not a tiny single-file snippet).
Examples:
- SOC: Automated SIEM/Sigma rule validator & alert enricher, multi-source IOC threat-intel aggregator, SSH/Firewall anomaly & brute-force detector with alerting, phishing email/URL forensic analyzer, cloud IAM/audit-log compliance scanner.
- NOC: Multi-target BGP/ASN & traceroute path monitor, CIDR/VLAN IPAM & overlap auditor, DNS/DNSSEC & SSL/TLS expiry health-check suite, SNMP/syslog triage & interface-error reporter, latency/jitter & packet-loss SLA dashboard CLI.

Include a clean, modular project structure with multiple files:
- `README.md` (architecture, features, setup, CLI usage, and examples)
- `requirements.txt` (all third-party dependencies)
- `config.example.yaml` (sample configuration)
- `Dockerfile` (containerized execution)
- `src/` (2-4 well-structured Python modules, e.g. `src/__init__.py`, `src/cli.py`, `src/core.py`, `src/reporter.py`)
- `tests/test_main.py` (unit tests using pytest and unittest.mock)

Return ONLY valid JSON (no markdown fences) with this exact structure:
{
  "repo_name": "lowercase-hyphenated-name",
  "category": "SOC" or "NOC",
  "title": "Short Human-Readable Title",
  "description": "One-sentence GitHub repository description (max 120 chars)",
  "summary": "2-3 sentence overview of what this project does and why it is useful",
  "files": {
    "README.md": "# Title\\n\\nFull documentation...",
    "requirements.txt": "requests>=2.31.0\\n...",
    "config.example.yaml": "...",
    "Dockerfile": "FROM python:3.11-slim\\n...",
    "src/__init__.py": "",
    "src/cli.py": "#!/usr/bin/env python3\\n...",
    "src/core.py": "...",
    "tests/test_main.py": "def test_placeholder():\\n    assert True\\n"
  }
}
"""


def fetch_latest_cisa_kev(limit: int = 3) -> str:
    try:
        url = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
        vulns = resp.json().get("vulnerabilities", [])
        recent = vulns[-limit:] if vulns else []
        lines = [
            f"- {v.get('cveID')}: {v.get('vendorProject')} {v.get('product')} ({v.get('vulnerabilityName')})"
            for v in reversed(recent)
        ]
        return "\n".join(lines)
    except Exception:
        return ""


def load_history(history_path: Path) -> list:
    if history_path.exists():
        return json.loads(history_path.read_text(encoding="utf-8"))
    return []


def list_available_gemini_models(api_key: str) -> list[str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    models = resp.json().get("models", [])
    excluded = ("-image", "-tts", "-audio", "embedding", "aqa", "imagen", "veo")
    supported = [
        m["name"].removeprefix("models/")
        for m in models
        if "generateContent" in m.get("supportedGenerationMethods", [])
        and not any(x in m["name"].lower() for x in excluded)
    ]
    # Prefer flash models first, then any other supported model
    supported.sort(key=lambda name: (0 if "flash" in name else 1, name))
    return supported


def call_gemini(api_key: str, date_str: str, past_titles: list[str], kev_context: str = "") -> dict:
    avoid_text = (
        f" Avoid repeating these previous topics: {', '.join(past_titles[-30:])}."
        if past_titles
        else ""
    )
    kev_text = (
        f"\n\nRecent CISA KEV threats (if generating a SOC tool, you may target one of these):\n{kev_context}"
        if kev_context
        else ""
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": (
                            f"{SYSTEM_PROMPT}\n\n"
                            f"Date: {date_str}. Generate a fresh, unique tool or shortcut.{avoid_text}{kev_text}"
                        )
                    }
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.7,
            "responseMimeType": "application/json",
        },
    }
    candidates = list_available_gemini_models(api_key)
    for model in candidates:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={api_key}"
        )
        resp = requests.post(url, json=payload, timeout=60)
        if resp.status_code in (400, 404, 429, 500, 502, 503, 504):
            continue
        resp.raise_for_status()
        data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)
    raise RuntimeError(f"No working Gemini model found from: {candidates}")


def call_openai(api_key: str, date_str: str, past_titles: list[str]) -> dict:
    url = "https://api.openai.com/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    avoid_text = (
        f" Avoid repeating these previous topics: {', '.join(past_titles[-30:])}."
        if past_titles
        else ""
    )
    payload = {
        "model": "gpt-4o-mini",
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Date: {date_str}. Generate a fresh, unique tool or shortcut.{avoid_text}",
            },
        ],
        "temperature": 0.7,
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=60)
    resp.raise_for_status()
    text = resp.json()["choices"][0]["message"]["content"]
    return json.loads(text)


def sanitize_repo_name(name: str, date_str: str) -> str:
    clean = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")
    if not clean:
        clean = "soc-noc-daily-tool"
    return f"{clean}-{date_str}"


def main() -> None:
    date_str = os.environ.get(
        "TARGET_DATE", datetime.now(timezone.utc).strftime("%Y-%m-%d")
    )
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()

    history_path = Path("history.json")
    history = load_history(history_path)
    past_titles = [item.get("title", "") for item in history if item.get("title")]
    kev_context = fetch_latest_cisa_kev()

    if gemini_key:
        tool_data = call_gemini(gemini_key, date_str, past_titles, kev_context)
    elif openai_key:
        tool_data = call_openai(openai_key, date_str, past_titles)
    else:
        raise RuntimeError(
            "Missing API key: set GEMINI_API_KEY or OPENAI_API_KEY."
        )

    tool_data["date"] = date_str
    tool_data["repo_name"] = sanitize_repo_name(
        tool_data.get("repo_name", "soc-noc-tool"), date_str
    )

    drafts_dir = Path("drafts")
    drafts_dir.mkdir(parents=True, exist_ok=True)
    out_path = drafts_dir / f"{date_str}.json"
    out_path.write_text(json.dumps(tool_data, indent=2), encoding="utf-8")

    history.append(
        {
            "date": date_str,
            "repo_name": tool_data["repo_name"],
            "title": tool_data.get("title", ""),
            "category": tool_data.get("category", ""),
        }
    )
    history_path.write_text(json.dumps(history, indent=2), encoding="utf-8")
    print(f"Generated draft saved to {out_path} (repo: {tool_data['repo_name']})")


if __name__ == "__main__":
    main()
