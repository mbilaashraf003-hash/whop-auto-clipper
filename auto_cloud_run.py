"""Zero-touch Cloud Runner (GitHub Actions / Local):
Generates 1 fresh Whop-compliant AI Lucia clip.
If PUBLIC_VIDEO_URL is provided (e.g. from GitHub Releases CDN), posts that URL
directly to Zapier -> Buffer (TikTok + Instagram Reel) with zero third-party hosts!
"""

from __future__ import annotations

import argparse
import json
import os
import random
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

from gta_lucia_generator import (
    ASSETS_DIR,
    AUDIO_EXTS,
    BOTTOM_LINES,
    DEFAULT_HASHTAGS,
    OUT_DIR,
    TOP_HOOKS,
    VIDEO_EXTS,
    generate_black_bars_clip,
)
from posters import publish_to_platform

BASE_DIR = Path(__file__).parent
META_FILE = OUT_DIR / "latest_meta.json"


def step_generate() -> dict[str, str]:
    ai_files = [p for p in (ASSETS_DIR / "ai_lucia").glob("*") if p.suffix.lower() in VIDEO_EXTS]
    ec_files = [p for p in (ASSETS_DIR / "endcard").glob("*") if p.suffix.lower() in VIDEO_EXTS]
    music_files = [p for p in (ASSETS_DIR / "music").glob("*") if p.suffix.lower() in AUDIO_EXTS]

    if not ai_files:
        raise SystemExit(f"No AI Lucia clips found in {ASSETS_DIR / 'ai_lucia'}")

    ai_clip = random.choice(ai_files)
    endcard = ec_files[0] if ec_files else None
    music = random.choice(music_files) if music_files else None
    top_hook = random.choice(TOP_HOOKS)
    bottom_line = random.choice(BOTTOM_LINES)

    stamp = time.strftime("%Y%m%d_%H%M%S")
    filename = f"auto_ai_lucia_{stamp}.mp4"
    out_mp4 = OUT_DIR / filename

    print(f"[1/2] Generating fresh clip from '{ai_clip.name}'")
    print(f"      Top:    {top_hook}")
    print(f"      Bottom: {bottom_line}")
    generate_black_bars_clip(ai_clip, endcard, music, top_hook, bottom_line, out_mp4)

    meta = {
        "filename": filename,
        "file_path": str(out_mp4),
        "title": top_hook,
        "caption": f"{top_hook} — try creatorinseconds.com\n\n{DEFAULT_HASHTAGS}",
    }
    META_FILE.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def step_post(video_url: str = "") -> None:
    load_dotenv(BASE_DIR / ".env")
    webhook = os.getenv("POSTING_WEBHOOK_URL", "").strip()
    if not webhook:
        raise SystemExit("ERROR: POSTING_WEBHOOK_URL secret is missing!")

    meta = json.loads(META_FILE.read_text(encoding="utf-8"))
    if video_url:
        payload = {
            "platform": "tiktok",
            "campaign_id": "gta-vi-lucia-fanvue",
            "title": meta["title"],
            "caption": meta["caption"],
            "video_url": video_url,
            "public_video_url": video_url,
        }
        print(f"[2/2] Sending official CDN video_url -> Zapier -> Buffer (TikTok + IG Reel)...")
        print(f"      URL: {video_url}")
        resp = requests.post(webhook, json=payload, timeout=30)
        resp.raise_for_status()
        print(f"RESULT: HTTP {resp.status_code} OK -> {resp.text[:200]}")
    else:
        res = publish_to_platform(
            platform="tiktok",
            video_path=Path(meta["file_path"]),
            title=meta["title"],
            caption=meta["caption"],
            campaign_id="gta-vi-lucia-fanvue",
            dry_run=False,
        )
        print(f"RESULT: status={res.status} | info={res.post_url or res.error}")
        if res.status == "failed":
            raise SystemExit(f"Upload failed: {res.error}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--generate-only", action="store_true")
    parser.add_argument("--post-url", default="", help="Official public MP4 URL to send to Zapier")
    args = parser.parse_args()

    if args.generate_only:
        step_generate()
    elif args.post_url:
        step_post(video_url=args.post_url)
    else:
        step_generate()
        step_post()


if __name__ == "__main__":
    main()
