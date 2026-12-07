"""Zero-touch Cloud Runner (GitHub Actions / Local Cron):
Generates 1 fresh Whop-compliant AI Lucia clip and immediately auto-uploads it
to TikTok + Instagram + YouTube via Zapier -> Buffer webhook.
"""

from __future__ import annotations

import os
import random
import time
from pathlib import Path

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


def main() -> None:
    load_dotenv(BASE_DIR / ".env")
    webhook = os.getenv("POSTING_WEBHOOK_URL", "").strip()
    if not webhook:
        raise SystemExit("ERROR: POSTING_WEBHOOK_URL secret is missing!")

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
    out_mp4 = OUT_DIR / f"auto_ai_lucia_{stamp}.mp4"

    print(f"[1/2] Generating fresh clip from '{ai_clip.name}'")
    print(f"      Top:    {top_hook}")
    print(f"      Bottom: {bottom_line}")
    generate_black_bars_clip(ai_clip, endcard, music, top_hook, bottom_line, out_mp4)

    caption = f"{top_hook} — try creatorinseconds.com\n\n{DEFAULT_HASHTAGS}"
    print(f"[2/2] Auto-uploading {out_mp4.name} -> Zapier -> Buffer (TikTok + IG + YouTube)...")
    res = publish_to_platform(
        platform="tiktok",
        video_path=out_mp4,
        title=top_hook,
        caption=caption,
        campaign_id="gta-vi-lucia-fanvue",
        dry_run=False,
    )
    print(f"RESULT: status={res.status} | info={res.post_url or res.error}")
    if res.status == "failed":
        raise SystemExit(f"Upload failed: {res.error}")


if __name__ == "__main__":
    main()
