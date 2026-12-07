"""Parse Whop campaign requirements from pasted text or a public Whop URL."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

CAMPAIGNS_FILE = Path(__file__).parent / "campaigns.json"


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:48] or "whop-campaign"


def parse_requirements_text(
    text: str, name: str = "", whop_url: str = ""
) -> dict[str, Any]:
    """Extract Whop clipping campaign rules from raw description/requirements text."""
    lower = text.lower()

    # 1. CPM rate (e.g. "$2 / 1k", "$1.50 per 1,000 views", "$3 CPM")
    cpm = 1.5
    cpm_match = re.search(
        r"\$\s*(\d+(?:\.\d+)?)\s*(?:/|per)?\s*(?:1k|1,000|1000|cpm|thousand)",
        lower,
    )
    if cpm_match:
        cpm = float(cpm_match.group(1))

    # 2. Minimum views for payout
    min_views = 1000
    min_v_match = re.search(
        r"(?:min(?:imum)?\s*views?[:\s]*|at least\s*)(\d+(?:,\d+)*)(k)?",
        lower,
    )
    if min_v_match:
        raw_num = int(min_v_match.group(1).replace(",", ""))
        min_views = raw_num * 1000 if min_v_match.group(2) else raw_num

    # 3. Platforms mentioned
    platforms: list[str] = []
    if any(k in lower for k in ["youtube", "shorts", "yt"]):
        platforms.append("youtube_shorts")
    if "tiktok" in lower or "tik tok" in lower:
        platforms.append("tiktok")
    if any(k in lower for k in ["instagram", "reels", "ig"]):
        platforms.append("instagram_reels")
    if not platforms:
        platforms = ["youtube_shorts", "tiktok", "instagram_reels"]

    # 4. Duration bounds (e.g. "15-60 seconds", "min 30s")
    min_dur, max_dur = 20, 58
    range_match = re.search(r"(\d{1,2})\s*[-to]+\s*(\d{2,3})\s*(?:s|sec|seconds)", lower)
    if range_match:
        min_dur = max(10, int(range_match.group(1)))
        max_dur = min(180, int(range_match.group(2)))
    else:
        min_m = re.search(r"min(?:imum)?\s*(\d{1,2})\s*(?:s|sec|seconds)", lower)
        max_m = re.search(r"max(?:imum)?\s*(\d{2,3})\s*(?:s|sec|seconds)", lower)
        if min_m:
            min_dur = max(10, int(min_m.group(1)))
        if max_m:
            max_dur = min(180, int(max_m.group(1)))

    # 5. Visual style
    style = "center_crop"
    if any(k in lower for k in ["split screen", "split-screen", "gameplay", "subway", "minecraft", "b-roll"]):
        style = "split_screen"
    elif any(k in lower for k in ["blur", "landscape", "full frame", "no crop"]):
        style = "blur_bg"

    # 6. Required hashtags & mentions
    hashtags = sorted(set(re.findall(r"#[A-Za-z0-9_]+", text)))
    mentions = sorted(set(re.findall(r"@[A-Za-z0-9_.]+", text)))
    if not hashtags:
        hashtags = ["#clips", "#shorts", "#viral"]

    # 7. Captions & watermark hints
    captions_enabled = "no captions" not in lower and "no subtitles" not in lower
    watermark_required = any(k in lower for k in ["watermark", "logo", "overlay", "branding"])

    # 8. YouTube URLs found in the campaign text
    yt_urls = sorted(
        set(
            re.findall(
                r"https?://(?:www\.)?(?:youtube\.com/[^\s\"'<>]+|youtu\.be/[^\s\"'<>]+)",
                text,
            )
        )
    )
    yt_channels = [u for u in yt_urls if any(p in u for p in ["/@", "/channel/", "/c/"])]
    yt_videos = [u for u in yt_urls if u not in yt_channels]

    campaign_name = name.strip() or "Whop Campaign"
    campaign_id = slugify(campaign_name)

    return {
        "id": campaign_id,
        "name": campaign_name,
        "enabled": True,
        "whop_url": whop_url,
        "cpm_usd": cpm,
        "min_views_for_payout": min_views,
        "sources": {
            "youtube_channels": yt_channels,
            "youtube_urls": yt_videos,
            "local_folder": f"inbox/{campaign_id}",
        },
        "requirements": {
            "platforms": platforms,
            "min_duration_sec": min_dur,
            "max_duration_sec": max_dur,
            "clips_per_video": 3,
            "style": style,
            "captions": {
                "enabled": captions_enabled,
                "style": "hormozi",
                "font_name": "Arial Black",
                "font_size": 76,
                "highlight_color": "&H0000FFFF",
                "primary_color": "&H00FFFFFF",
                "words_per_chunk": 3,
            },
            "watermark": {
                "enabled": watermark_required,
                "image_path": "",
                "text": mentions[0] if (watermark_required and mentions) else "",
                "position": "top_right",
                "opacity": 0.85,
            },
            "hook_banner": {
                "enabled": False,
                "bg_color": "#FFD700",
                "text_color": "#000000",
            },
            "required_hashtags": hashtags,
            "required_mentions": mentions,
            "caption_template": "{title}\n\n{mentions} {hashtags}",
        },
    }


def fetch_whop_page_text(url: str) -> tuple[str, str]:
    """Fetch public Whop campaign page text (best-effort; some pages require login)."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
    }
    resp = requests.get(url, headers=headers, timeout=20)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    title = soup.title.string.strip() if soup.title and soup.title.string else "Whop Campaign"
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = " ".join(soup.get_text(" ", strip=True).split())
    return title, text


def upsert_campaign(campaign: dict[str, Any], config_path: Path = CAMPAIGNS_FILE) -> Path:
    data = json.loads(config_path.read_text(encoding="utf-8"))
    campaigns: list[dict[str, Any]] = data.get("campaigns", [])
    replaced = False
    for idx, existing in enumerate(campaigns):
        if existing["id"] == campaign["id"]:
            campaigns[idx] = campaign
            replaced = True
            break
    if not replaced:
        campaigns.append(campaign)
    data["campaigns"] = campaigns
    config_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    (config_path.parent / campaign["sources"]["local_folder"]).mkdir(parents=True, exist_ok=True)
    return config_path
