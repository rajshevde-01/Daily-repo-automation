/**
 * Cloudflare Worker for 1-click email approval.
 * Verifies HMAC-SHA256 token and triggers GitHub Actions publish.yml.
 */

async function verifyHmac(secret, message, signatureHex) {
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey(
    "raw",
    enc.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"]
  );
  const sig = await crypto.subtle.sign("HMAC", key, enc.encode(message));
  const expectedHex = Array.from(new Uint8Array(sig))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
  return expectedHex === signatureHex;
}

function htmlPage(title, body, color = "#16a34a") {
  return new Response(
    `<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>${title}</title></head>
<body style="font-family:system-ui,sans-serif;background:#f4f4f5;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;">
  <div style="background:#fff;padding:32px;border-radius:12px;max-width:460px;text-align:center;box-shadow:0 2px 10px rgba(0,0,0,0.08);">
    <h1 style="color:${color};margin-top:0;">${title}</h1>
    <p style="color:#334155;line-height:1.5;">${body}</p>
  </div>
</body>
</html>`,
    { headers: { "content-type": "text/html; charset=utf-8" } }
  );
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const date = url.searchParams.get("date") || "";
    const repo = url.searchParams.get("repo") || "";
    const token = url.searchParams.get("token") || "";

    if (url.pathname === "/approve") {
      const valid = await verifyHmac(
        env.APPROVAL_SECRET,
        `${date}:${repo}:approve`,
        token
      );
      if (!valid) {
        return htmlPage("Invalid Link", "Signature verification failed.", "#dc2626");
      }

      if (env.USED_TOKENS) {
        const alreadyUsed = await env.USED_TOKENS.get(token);
        if (alreadyUsed) {
          return htmlPage(
            "Already Processed",
            `This approval link for <strong>${repo}</strong> has already been used.`,
            "#475569"
          );
        }
        await env.USED_TOKENS.put(token, "1", { expirationTtl: 604800 });
      }

      const ghResp = await fetch(
        `https://api.github.com/repos/${env.GH_OWNER}/${env.GH_CONTROL_REPO}/actions/workflows/publish.yml/dispatches`,
        {
          method: "POST",
          headers: {
            Authorization: `Bearer ${env.GH_PAT}`,
            Accept: "application/vnd.github+json",
            "User-Agent": "daily-soc-noc-approval-worker",
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            ref: "main",
            inputs: { date },
          }),
        }
      );

      if (!ghResp.ok) {
        const errText = await ghResp.text();
        return htmlPage(
          "GitHub Error",
          `Failed to trigger publish workflow: ${ghResp.status} ${errText}`,
          "#dc2626"
        );
      }

      return htmlPage(
        "Approved & Publishing!",
        `Your public repository <strong>${repo}</strong> is being created on GitHub right now.`
      );
    }

    if (url.pathname === "/reject") {
      const valid = await verifyHmac(
        env.APPROVAL_SECRET,
        `${date}:${repo}:reject`,
        token
      );
      if (!valid) {
        return htmlPage("Invalid Link", "Signature verification failed.", "#dc2626");
      }

      if (env.USED_TOKENS) {
        const alreadyUsed = await env.USED_TOKENS.get(token);
        if (alreadyUsed) {
          return htmlPage(
            "Already Processed",
            `This approval link for <strong>${repo}</strong> has already been used.`,
            "#475569"
          );
        }
        await env.USED_TOKENS.put(token, "1", { expirationTtl: 604800 });
      }
      return htmlPage(
        "Skipped Today",
        `No repository will be created for <strong>${date}</strong>.`,
        "#475569"
      );
    }

    return new Response("Daily SOC/NOC Approval Webhook is running.", { status: 200 });
  },
};
