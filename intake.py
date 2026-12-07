"""Source video discovery and downloading via yt-dlp + local watch folders."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from db import Database

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}


def probe_duration(video_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def list_channel_recent_videos(channel_url: str, limit: int = 3) -> list[dict[str, str]]:
    """Fetch latest video URLs from a YouTube channel or playlist without downloading."""
    cmd = [
        "yt-dlp",
        "--flat-playlist",
        "--playlist-end",
        str(limit),
        "--dump-json",
        channel_url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    items: list[dict[str, str]] = []
    for line in res.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        vid = obj.get("id")
        if not vid:
            continue
        url = obj.get("webpage_url") or f"https://www.youtube.com/watch?v={vid}"
        items.append(
            {
                "source_key": f"yt:{vid}",
                "title": obj.get("title") or vid,
                "url": url,
            }
        )
    return items


def download_video(url: str, dest_dir: Path) -> tuple[Path, str, float]:
    """Download video in MP4 (up to 1080p) using yt-dlp."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    out_tpl = str(dest_dir / "%(id)s.%(ext)s")
    cmd = [
        "yt-dlp",
        "-f",
        "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/b",
        "--merge-output-format",
        "mp4",
        "--no-playlist",
        "--print",
        "after_move:filepath",
        "--print",
        "title",
        "-o",
        out_tpl,
        url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise RuntimeError(f"yt-dlp did not return title and filepath: {res.stdout}")
    title = lines[-2]
    filepath = Path(lines[-1])
    duration = probe_duration(filepath)
    return filepath, title, duration


def discover_campaign_videos(
    campaign: dict[str, Any],
    db: Database,
    base_dir: Path,
    max_new: int = 2,
) -> list[dict[str, Any]]:
    """Find new unprocessed videos from local folder, direct URLs, and YouTube channels."""
    discovered: list[dict[str, Any]] = []
    cid = campaign["id"]
    sources = campaign.get("sources", {})

    # 1. Local watch folder
    local_rel = sources.get("local_folder")
    if local_rel:
        folder = base_dir / local_rel
        folder.mkdir(parents=True, exist_ok=True)
        for path in sorted(folder.iterdir()):
            if len(discovered) >= max_new:
                break
            if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS:
                sig = hashlib.sha1(
                    f"{cid}:{path.name}:{path.stat().st_size}".encode("utf-8")
                ).hexdigest()[:16]
                key = f"local:{sig}"
                if not db.has_source_video(key):
                    discovered.append(
                        {
                            "source_key": key,
                            "title": path.stem,
                            "source_url": "",
                            "local_path": str(path),
                        }
                    )

    # 2. Direct YouTube URLs
    for url in sources.get("youtube_urls", []):
        if len(discovered) >= max_new:
            break
        key = f"url:{hashlib.sha1(f'{cid}:{url}'.encode('utf-8')).hexdigest()[:16]}"
        if not db.has_source_video(key):
            discovered.append(
                {
                    "source_key": key,
                    "title": url,
                    "source_url": url,
                    "local_path": "",
                }
            )

    # 3. YouTube channels / playlists
    for ch_url in sources.get("youtube_channels", []):
        if len(discovered) >= max_new:
            break
        for item in list_channel_recent_videos(ch_url, limit=max_new + 2):
            if len(discovered) >= max_new:
                break
            key = f"{cid}:{item['source_key']}"
            if not db.has_source_video(key):
                discovered.append(
                    {
                        "source_key": key,
                        "title": item["title"],
                        "source_url": item["url"],
                        "local_path": "",
                    }
                )

    return discovered
