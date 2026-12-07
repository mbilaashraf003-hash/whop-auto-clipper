"""Zero-CLI Local Web Dashboard & Auto-Pilot Controller for Whop Clipping Automation.
Uses Python stdlib http.server (no extra dependencies required).
"""

from __future__ import annotations

import json
import os
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv

from campaign_parser import fetch_whop_page_text, parse_requirements_text, upsert_campaign
from db import Database
from main import BASE_DIR, CONFIG_PATH, load_config, run_pipeline
from tracker import track_all_posts

HOST = "127.0.0.1"
PORT = 8787

STATE: dict[str, Any] = {
    "autopilot_running": False,
    "busy": False,
    "last_run": "Never",
    "logs": [],
}
STATE_LOCK = threading.Lock()
AUTOPILOT_STOP = threading.Event()


def log_msg(msg: str) -> None:
    ts = time.strftime("%H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    with STATE_LOCK:
        STATE["logs"].append(line)
        STATE["logs"] = STATE["logs"][-200:]


def _run_job_thread(dry_run: bool = False) -> None:
    with STATE_LOCK:
        if STATE["busy"]:
            log_msg("Pipeline already running, skipping duplicate trigger.")
            return
        STATE["busy"] = True
    try:
        log_msg(f"Starting full auto-pipeline (dry_run={dry_run})...")
        run_pipeline(dry_run=dry_run)
        cfg = load_config()
        db = Database()
        out_dir = BASE_DIR / cfg.get("settings", {}).get("output_dir", "output")
        campaigns_by_id = {c["id"]: c for c in cfg.get("campaigns", [])}
        updated = track_all_posts(db, campaigns_by_id, out_dir)
        log_msg(f"Cycle finished. Tracked {updated} posted clip(s).")
        with STATE_LOCK:
            STATE["last_run"] = time.strftime("%Y-%m-%d %H:%M:%S")
    except Exception as exc:
        log_msg(f"ERROR: {exc}")
    finally:
        with STATE_LOCK:
            STATE["busy"] = False


def _autopilot_loop() -> None:
    log_msg("Auto-Pilot STARTED.")
    while not AUTOPILOT_STOP.is_set():
        _run_job_thread(dry_run=False)
        cfg = load_config()
        interval_mins = int(cfg.get("settings", {}).get("check_interval_minutes", 60))
        log_msg(f"Auto-Pilot sleeping {interval_mins} minute(s) until next check...")
        for _ in range(interval_mins * 60):
            if AUTOPILOT_STOP.is_set():
                break
            time.sleep(1)
    with STATE_LOCK:
        STATE["autopilot_running"] = False
    log_msg("Auto-Pilot STOPPED.")


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Whop Clipping Auto-Pilot</title>
<style>
  :root { --bg:#0b0f17; --card:#131a27; --border:#232f45; --text:#e8eef8; --muted:#8fa1bd; --accent:#6366f1; --green:#22c55e; --red:#ef4444; --amber:#f59e0b; }
  * { box-sizing:border-box; font-family:Inter,Segoe UI,system-ui,sans-serif; }
  body { margin:0; background:var(--bg); color:var(--text); padding:24px; }
  .wrap { max-width:1180px; margin:0 auto; }
  h1 { margin:0 0 6px; font-size:24px; }
  .sub { color:var(--muted); margin-bottom:20px; font-size:14px; }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:12px; margin-bottom:20px; }
  .stat { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:14px 16px; }
  .stat .k { color:var(--muted); font-size:12px; text-transform:uppercase; }
  .stat .v { font-size:24px; font-weight:700; margin-top:4px; }
  .row { display:grid; grid-template-columns:1fr 1fr; gap:16px; margin-bottom:16px; }
  @media (max-width:900px){ .row { grid-template-columns:1fr; } }
  .card { background:var(--card); border:1px solid var(--border); border-radius:14px; padding:18px; }
  .card h2 { margin:0 0 12px; font-size:16px; }
  input, textarea, select { width:100%; background:#0b101b; border:1px solid var(--border); color:var(--text); border-radius:8px; padding:9px 11px; margin-bottom:10px; font-size:13px; }
  label { display:block; font-size:12px; color:var(--muted); margin-bottom:4px; }
  .btns { display:flex; flex-wrap:wrap; gap:10px; margin-bottom:16px; }
  button { border:none; border-radius:9px; padding:10px 16px; font-weight:600; cursor:pointer; color:#fff; background:var(--accent); font-size:13px; }
  button.green { background:var(--green); color:#041b0b; }
  button.red { background:var(--red); }
  button.amber { background:var(--amber); color:#1a1000; }
  button.ghost { background:#1e293b; }
  button:disabled { opacity:.5; cursor:not-allowed; }
  .badge { display:inline-block; padding:3px 9px; border-radius:999px; font-size:11px; font-weight:700; }
  .on { background:#14532d; color:#86efac; }
  .off { background:#3f1d1d; color:#fca5a5; }
  pre { background:#070a10; border:1px solid var(--border); border-radius:10px; padding:12px; height:210px; overflow:auto; font-size:12px; color:#cbd5e1; margin:0; white-space:pre-wrap; }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th, td { text-align:left; padding:8px; border-bottom:1px solid var(--border); }
  th { color:var(--muted); font-size:11px; text-transform:uppercase; }
  a { color:#818cf8; }
</style>
</head>
<body>
<div class="wrap">
  <h1>Whop Clipping Auto-Pilot</h1>
  <div class="sub">1-Click Automation: Auto-fetch videos &rarr; Check campaign rules &rarr; Viral clips + Hormozi captions &rarr; Auto-upload &rarr; Track views &amp; payout</div>

  <div class="btns">
    <button id="btnAuto" class="green" onclick="toggleAutoPilot()">Start Auto-Pilot</button>
    <button onclick="runNow(false)">Run Full Pipeline Now</button>
    <button class="amber" onclick="runNow(true)">Test Clipping Only (Dry Run)</button>
    <button class="ghost" onclick="refreshAll()">Refresh</button>
    <span id="statusBadge" class="badge off">Auto-Pilot OFF</span>
    <span id="busyBadge" class="badge" style="display:none;background:#1e3a8a;color:#93c5fd;">Working...</span>
  </div>

  <div class="grid" id="statsGrid"></div>

  <div class="row">
    <div class="card">
      <h2>1. Add Whop Campaign (Auto-Parse Rules)</h2>
      <label>Campaign Name</label>
      <input id="cName" placeholder="e.g. Iman Gadzhi Clipping" />
      <label>Whop Campaign URL (optional)</label>
      <input id="cUrl" placeholder="https://whop.com/..." />
      <label>Creator YouTube Channel / Video URLs (1 per line)</label>
      <textarea id="cSources" rows="2" placeholder="https://www.youtube.com/@creator/videos"></textarea>
      <label>Paste Whop Campaign Requirements Text (CPM, hashtags, duration, style)</label>
      <textarea id="cRules" rows="4" placeholder="Paste rules from Whop here (e.g. $2 per 1k views, min 20-60s, TikTok + Reels + Shorts, #creator @creator, split screen or captions...)"></textarea>
      <button onclick="addCampaign()">Auto-Parse &amp; Save Campaign</button>
    </div>

    <div class="card">
      <h2>2. Auto-Upload Connections (.env)</h2>
      <label>Upload-Post API Key (Easiest: TikTok + IG + YouTube + X in 1 key!)</label>
      <input id="eUpKey" type="password" placeholder="Get from upload-post.com/dashboard" />
      <label>Upload-Post Profile Name</label>
      <input id="eUpUser" placeholder="e.g. bilal (profile name in Upload-Post)" />
      <label>Universal Posting Webhook URL (Optional: Zapier / Make / n8n)</label>
      <input id="eWebhook" placeholder="https://hooks.zapier.com/hooks/catch/..." />
      <label>TikTok Direct Access Token (Optional)</label>
      <input id="eTikTok" type="password" placeholder="Optional direct TikTok API token" />
      <label>Discord Webhook URL for Alerts (Optional)</label>
      <input id="eDiscord" placeholder="https://discord.com/api/webhooks/..." />
      <button onclick="saveEnv()">Save Connections</button>
      <div class="sub" style="margin-top:8px;margin-bottom:0;">YouTube Shorts also supports free official OAuth (<code>credentials/youtube_client_secret.json</code>).</div>
    </div>
  </div>

  <div class="card" style="margin-bottom:16px;">
    <h2>Active Campaigns</h2>
    <table id="campTable"><thead><tr><th>Name</th><th>CPM</th><th>Style</th><th>Platforms</th><th>Sources</th><th>Action</th></tr></thead><tbody></tbody></table>
  </div>

  <div class="card" style="margin-bottom:16px;">
    <h2>Posted Clips &amp; Whop Submission Queue</h2>
    <table id="postTable"><thead><tr><th>ID</th><th>Campaign</th><th>Platform</th><th>Views</th><th>Est. $</th><th>URL</th><th>Whop</th></tr></thead><tbody></tbody></table>
  </div>

  <div class="card">
    <h2>Live Activity Log</h2>
    <pre id="logBox">Ready.</pre>
  </div>
</div>

<script>
async function api(path, method='GET', body=null) {
  const opts = { method, headers: { 'Content-Type': 'application/json' } };
  if (body) opts.body = JSON.stringify(body);
  const res = await fetch(path, opts);
  return res.json();
}

async function refreshAll() {
  const data = await api('/api/state');
  const s = data.summary;
  document.getElementById('statsGrid').innerHTML = [
    ['Videos Processed', s.source_videos],
    ['Clips Generated', s.clips_generated],
    ['Posted', s.posted],
    ['Queued', s.queued],
    ['Total Views', s.total_views.toLocaleString()],
    ['Est. Earnings', '$' + s.estimated_earnings_usd.toFixed(2)]
  ].map(([k,v]) => `<div class="stat"><div class="k">${k}</div><div class="v">${v}</div></div>`).join('');

  const auto = data.autopilot_running;
  const btn = document.getElementById('btnAuto');
  btn.textContent = auto ? 'Stop Auto-Pilot' : 'Start Auto-Pilot';
  btn.className = auto ? 'red' : 'green';
  const badge = document.getElementById('statusBadge');
  badge.textContent = auto ? 'Auto-Pilot ON' : 'Auto-Pilot OFF';
  badge.className = 'badge ' + (auto ? 'on' : 'off');
  document.getElementById('busyBadge').style.display = data.busy ? 'inline-block' : 'none';

  document.querySelector('#campTable tbody').innerHTML = data.campaigns.map(c => `
    <tr>
      <td><b>${c.name}</b><br><span style="color:#8fa1bd;font-size:11px">${c.id}</span></td>
      <td>$${c.cpm_usd}/1k</td>
      <td>${c.requirements.style}</td>
      <td>${(c.requirements.platforms||[]).join(', ')}</td>
      <td>${(c.sources.youtube_channels||[]).length} ch, ${(c.sources.youtube_urls||[]).length} url<br><span style="color:#8fa1bd;font-size:11px">${c.sources.local_folder}</span></td>
      <td><button class="ghost" onclick="toggleCamp('${c.id}')">${c.enabled ? 'Enabled' : 'Paused'}</button></td>
    </tr>
  `).join('');

  document.querySelector('#postTable tbody').innerHTML = data.posts.map(p => `
    <tr>
      <td>#${p.id}</td>
      <td>${p.campaign_id}</td>
      <td>${p.platform}</td>
      <td>${p.views.toLocaleString()}</td>
      <td>$${Number(p.estimated_earnings_usd).toFixed(2)}</td>
      <td>${p.post_url ? `<a href="${p.post_url}" target="_blank">Open Link</a>` : p.status}</td>
      <td>${p.whop_submitted ? '<span class="badge on">Submitted</span>' : `<button class="ghost" onclick="markSub(${p.id})">Mark Submitted</button>`}</td>
    </tr>
  `).join('') || '<tr><td colspan="7" style="color:#8fa1bd">No posted clips yet.</td></tr>';

  const logBox = document.getElementById('logBox');
  logBox.textContent = (data.logs && data.logs.length) ? data.logs.join('\\n') : 'Ready. Add a campaign and click Start Auto-Pilot!';
  logBox.scrollTop = logBox.scrollHeight;
}

async function addCampaign() {
  const res = await api('/api/campaigns/import', 'POST', {
    name: document.getElementById('cName').value,
    url: document.getElementById('cUrl').value,
    sources: document.getElementById('cSources').value,
    rules: document.getElementById('cRules').value
  });
  alert(res.message || 'Saved!');
  refreshAll();
}

async function toggleCamp(id) {
  await api('/api/campaigns/toggle', 'POST', { id });
  refreshAll();
}

async function runNow(dryRun) {
  await api('/api/run', 'POST', { dry_run: dryRun });
  refreshAll();
}

async function toggleAutoPilot() {
  await api('/api/autopilot/toggle', 'POST');
  refreshAll();
}

async function markSub(id) {
  await api('/api/posts/submit', 'POST', { id });
  refreshAll();
}

async function saveEnv() {
  const res = await api('/api/env', 'POST', {
    UPLOAD_POST_API_KEY: document.getElementById('eUpKey').value,
    UPLOAD_POST_USER: document.getElementById('eUpUser').value,
    POSTING_WEBHOOK_URL: document.getElementById('eWebhook').value,
    TIKTOK_ACCESS_TOKEN: document.getElementById('eTikTok').value,
    DISCORD_WEBHOOK_URL: document.getElementById('eDiscord').value
  });
  alert(res.message || 'Saved!');
}

refreshAll();
setInterval(refreshAll, 4000);
</script>
</body>
</html>
"""


def _update_env_file(updates: dict[str, str]) -> None:
    env_path = BASE_DIR / ".env"
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    kv: dict[str, str] = {}
    order: list[str] = []
    for ln in lines:
        if "=" in ln and not ln.strip().startswith("#"):
            k, v = ln.split("=", 1)
            kv[k.strip()] = v.strip()
            order.append(k.strip())
    for k, v in updates.items():
        if v:
            kv[k] = v.strip()
            os.environ[k] = v.strip()
            if k not in order:
                order.append(k)
    env_path.write_text("\n".join(f"{k}={kv[k]}" for k in order) + "\n", encoding="utf-8")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, obj: Any, status: int = 200) -> None:
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if path == "/api/state":
            cfg = load_config()
            db = Database()
            with STATE_LOCK:
                st = {
                    "autopilot_running": STATE["autopilot_running"],
                    "busy": STATE["busy"],
                    "last_run": STATE["last_run"],
                    "logs": list(STATE["logs"]),
                }
            st["summary"] = db.get_dashboard_summary()
            st["campaigns"] = cfg.get("campaigns", [])
            st["posts"] = [dict(r) for r in db.get_posted_items()[:30]]
            self._send_json(st)
            return

        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        body = self._read_json()

        if path == "/api/campaigns/import":
            name = (body.get("name") or "").strip()
            url = (body.get("url") or "").strip()
            rules = (body.get("rules") or "").strip()
            sources_raw = (body.get("sources") or "").strip()

            if url and not rules:
                try:
                    fetched_title, rules = fetch_whop_page_text(url)
                    if not name:
                        name = fetched_title
                except Exception as exc:
                    log_msg(f"Could not fetch Whop URL directly ({exc}); using provided fields.")

            camp = parse_requirements_text(rules + "\n" + sources_raw, name=name, whop_url=url)
            for line in sources_raw.splitlines():
                u = line.strip()
                if not u:
                    continue
                if any(p in u for p in ["/@", "/channel/", "/c/", "/videos"]):
                    if u not in camp["sources"]["youtube_channels"]:
                        camp["sources"]["youtube_channels"].append(u)
                elif u.startswith("http"):
                    if u not in camp["sources"]["youtube_urls"]:
                        camp["sources"]["youtube_urls"].append(u)
            upsert_campaign(camp, CONFIG_PATH)
            log_msg(f"Imported campaign '{camp['name']}' (CPM=${camp['cpm_usd']}, style={camp['requirements']['style']}).")
            self._send_json({"ok": True, "message": f"Campaign '{camp['name']}' saved!", "campaign": camp})
            return

        if path == "/api/campaigns/toggle":
            cid = body.get("id")
            cfg = load_config()
            for c in cfg.get("campaigns", []):
                if c["id"] == cid:
                    c["enabled"] = not c.get("enabled", True)
            CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
            self._send_json({"ok": True})
            return

        if path == "/api/run":
            dry = bool(body.get("dry_run", False))
            threading.Thread(target=_run_job_thread, args=(dry,), daemon=True).start()
            self._send_json({"ok": True})
            return

        if path == "/api/autopilot/toggle":
            with STATE_LOCK:
                running = STATE["autopilot_running"]
                if running:
                    AUTOPILOT_STOP.set()
                    STATE["autopilot_running"] = False
                else:
                    AUTOPILOT_STOP.clear()
                    STATE["autopilot_running"] = True
                    threading.Thread(target=_autopilot_loop, daemon=True).start()
            self._send_json({"ok": True})
            return

        if path == "/api/posts/submit":
            db = Database()
            db.mark_whop_submitted(int(body["id"]))
            self._send_json({"ok": True})
            return

        if path == "/api/env":
            _update_env_file({k: str(v) for k, v in body.items()})
            log_msg("Updated .env platform connections.")
            self._send_json({"ok": True, "message": "Connections saved to .env!"})
            return

        self.send_error(HTTPStatus.NOT_FOUND)


def main() -> None:
    load_dotenv(BASE_DIR / ".env")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}"
    print(f"Whop Clipping Auto-Pilot Dashboard running at {url}")
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        AUTOPILOT_STOP.set()
        server.server_close()


if __name__ == "__main__":
    main()
