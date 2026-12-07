"""Upload generated GTA Lucia clips from output/gta-lucia/ to TikTok, Instagram Reels, or X."""

from __future__ import annotations

import argparse
from pathlib import Path

from dotenv import load_dotenv

from posters import publish_to_platform

BASE_DIR = Path(__file__).parent
OUT_DIR = BASE_DIR / "output" / "gta-lucia"


def _read_caption(mp4: Path) -> str:
    txt = mp4.with_suffix(".txt")
    if not txt.exists():
        return "You can make your own AI Lucia in seconds #gta6 #gtavi #lucia"
    raw = txt.read_text(encoding="utf-8")
    if "=== REQUIRED FIRST COMMENT" in raw:
        raw = raw.split("=== REQUIRED FIRST COMMENT")[0]
    return raw.replace("=== CAPTION ===", "").strip()


def main() -> None:
    load_dotenv(BASE_DIR / ".env")
    parser = argparse.ArgumentParser(description="Auto-upload GTA Lucia clips")
    parser.add_argument("--platform", default="tiktok", choices=["tiktok", "instagram_reels", "x"])
    parser.add_argument("--limit", type=int, default=1, help="How many clips to upload in this run")
    args = parser.parse_args()

    clips = sorted(OUT_DIR.glob("*.mp4"))
    if not clips:
        raise SystemExit(f"No clips found in {OUT_DIR}. Run GENERATE_GTA_LUCIA_CLIPS.bat first.")

    for clip in clips[: args.limit]:
        caption = _read_caption(clip)
        print(f"Uploading {clip.name} -> {args.platform} ...")
        res = publish_to_platform(
            platform=args.platform,
            video_path=clip,
            title=clip.stem,
            caption=caption,
            campaign_id="gta-vi-lucia-fanvue",
            dry_run=False,
        )
        print(f"  Result: status={res.status} | url={res.post_url or res.error}")
        if res.status == "posted":
            print("  REMINDER: Post the First Comment CTA from the .txt file & submit on Whop within 30 mins!")


if __name__ == "__main__":
    main()
