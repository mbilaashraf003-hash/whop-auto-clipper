"""View count tracker, Whop earnings estimator, CSV report exporter, and Discord/Telegram alerts."""

from __future__ import annotations

import csv
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import requests

from db import Database


def fetch_url_metrics(post_url: str) -> tuple[int, int] | None:
    """Use yt-dlp metadata extraction (free, no API key) to read views & likes for YT/TikTok/IG."""
    if not post_url.startswith("http"):
        return None
    cmd = [
        "yt-dlp",
        "--skip-download",
        "--dump-json",
        "--no-warnings",
        post_url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=45)
    if res.returncode != 0 or not res.stdout.strip():
        return None
    try:
        data = json.loads(res.stdout.splitlines()[0])
    except json.JSONDecodeError:
        return None
    views = int(data.get("view_count") or 0)
    likes = int(data.get("like_count") or 0)
    return views, likes


def send_alert(message: str) -> None:
    """Send optional status notification to Discord and/or Telegram."""
    discord_url = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
    if discord_url:
        try:
            requests.post(discord_url, json={"content": message[:1900]}, timeout=10)
        except Exception:
            pass

    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if tg_token and tg_chat:
        try:
            requests.post(
                f"https://api.telegram.org/bot{tg_token}/sendMessage",
                json={"chat_id": tg_chat, "text": message[:4000]},
                timeout=10,
            )
        except Exception:
            pass


def track_all_posts(db: Database, campaigns_by_id: dict[str, dict[str, Any]], out_dir: Path) -> int:
    """Refresh views & estimated Whop payout for all posted clips and export CSV report."""
    posts = db.get_posted_items()
    updated = 0
    for row in posts:
        metrics = fetch_url_metrics(row["post_url"])
        if metrics is None:
            continue
        views, likes = metrics
        camp = campaigns_by_id.get(row["campaign_id"], {})
        cpm = float(camp.get("cpm_usd", 1.5))
        min_views = int(camp.get("min_views_for_payout", 1000))
        db.update_post_metrics(row["id"], views, likes, cpm, min_views)
        updated += 1

    export_report_csv(db, out_dir / "whop_report.csv")
    db.export_whop_submission_queue(out_dir / "whop_submission_queue.json")
    return updated


def export_report_csv(db: Database, csv_path: Path) -> Path:
    posts = db.get_posted_items()
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "post_row_id",
                "campaign_id",
                "platform",
                "clip_title",
                "post_url",
                "views",
                "likes",
                "estimated_earnings_usd",
                "whop_submitted",
                "last_tracked_at",
            ]
        )
        for r in posts:
            writer.writerow(
                [
                    r["id"],
                    r["campaign_id"],
                    r["platform"],
                    r["clip_title"],
                    r["post_url"],
                    r["views"],
                    r["likes"],
                    r["estimated_earnings_usd"],
                    "YES" if r["whop_submitted"] else "NO",
                    r["last_tracked_at"] or "",
                ]
            )
    return csv_path
