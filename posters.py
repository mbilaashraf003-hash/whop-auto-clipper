"""Multi-platform auto-posting: YouTube Shorts, TikTok, Instagram Reels + Webhook fallback."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests


@dataclass
class PostResult:
    status: str  # posted | queued | failed
    post_id: str = ""
    post_url: str = ""
    error: str = ""


def _post_via_upload_post(
    platform: str,
    video_path: Path,
    title: str,
    caption: str,
) -> PostResult | None:
    """Direct local MP4 upload via Upload-Post API (supports tiktok, instagram, youtube, x)."""
    api_key = os.getenv("UPLOAD_POST_API_KEY", "").strip()
    user_profile = os.getenv("UPLOAD_POST_USER", "").strip()
    if not (api_key and user_profile):
        return None

    platform_map = {
        "tiktok": "tiktok",
        "instagram_reels": "instagram",
        "youtube_shorts": "youtube",
        "x": "x",
    }
    target = platform_map.get(platform)
    if not target:
        return None

    try:
        headers = {"Authorization": f"Apikey {api_key}"}
        data = {
            "user": user_profile,
            "platform[]": target,
            "title": (caption or title)[:2200],
        }
        with video_path.open("rb") as f:
            files = {"video": (video_path.name, f, "video/mp4")}
            resp = requests.post(
                "https://api.upload-post.com/api/upload",
                headers=headers,
                data=data,
                files=files,
                timeout=180,
            )
        resp.raise_for_status()
        body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        results = body.get("results", {})
        plat_res = results.get(target, {}) if isinstance(results, dict) else {}
        post_url = str(plat_res.get("url") or plat_res.get("share_url") or body.get("url") or "")
        post_id = str(plat_res.get("publish_id") or plat_res.get("id") or body.get("request_id") or "")
        return PostResult(status="posted", post_id=post_id, post_url=post_url)
    except Exception as exc:
        return PostResult(status="failed", error=f"Upload-Post error: {exc}")


def _upload_temp_public_video(video_path: Path) -> str:
    """Upload local MP4 to a free direct video/mp4 host for Zapier/Buffer."""
    ua = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    # 1. litterbox.catbox.moe (24h direct video/mp4)
    try:
        with video_path.open("rb") as f:
            resp = requests.post(
                "https://litterbox.catbox.moe/resources/internals/api.php",
                data={"reqtype": "fileupload", "time": "24h"},
                files={"fileToUpload": (video_path.name, f, "video/mp4")},
                headers=ua,
                timeout=90,
            )
        resp.raise_for_status()
        url = resp.text.strip()
        if url.startswith("http"):
            print(f"  [host] litterbox OK -> {url}")
            return url
    except Exception as exc:
        print(f"  [host] litterbox failed: {exc}")

    # 2. uguu.se (3h direct video/mp4)
    try:
        with video_path.open("rb") as f:
            resp = requests.post(
                "https://uguu.se/upload",
                files={"files[]": (video_path.name, f, "video/mp4")},
                headers=ua,
                timeout=90,
            )
        resp.raise_for_status()
        url = str(resp.json()["files"][0]["url"]).strip()
        if url.startswith("http"):
            print(f"  [host] uguu.se OK -> {url}")
            return url
    except Exception as exc:
        print(f"  [host] uguu.se failed: {exc}")

    # 3. catbox.moe (permanent direct video/mp4)
    try:
        with video_path.open("rb") as f:
            resp = requests.post(
                "https://catbox.moe/user/api.php",
                data={"reqtype": "fileupload"},
                files={"fileToUpload": (video_path.name, f, "video/mp4")},
                headers=ua,
                timeout=90,
            )
        resp.raise_for_status()
        url = resp.text.strip()
        if url.startswith("http"):
            print(f"  [host] catbox OK -> {url}")
            return url
    except Exception as exc:
        print(f"  [host] catbox failed: {exc}")

    # 4. file.io (direct download)
    try:
        with video_path.open("rb") as f:
            resp = requests.post(
                "https://file.io/?expires=1d",
                files={"file": (video_path.name, f, "video/mp4")},
                headers=ua,
                timeout=90,
            )
        resp.raise_for_status()
        url = str(resp.json().get("link", "")).strip()
        if url.startswith("http"):
            print(f"  [host] file.io OK -> {url}")
            return url
    except Exception as exc:
        print(f"  [host] file.io failed: {exc}")

    return ""


def _post_via_webhook(
    platform: str,
    video_path: Path,
    title: str,
    caption: str,
    campaign_id: str,
) -> PostResult | None:
    webhook_url = os.getenv("POSTING_WEBHOOK_URL", "").strip()
    if not webhook_url:
        return None
    headers = {"Content-Type": "application/json"}
    secret = os.getenv("POSTING_WEBHOOK_SECRET", "").strip()
    if secret:
        headers["X-Webhook-Secret"] = secret

    public_base = os.getenv("PUBLIC_MEDIA_BASE_URL", "").rstrip("/")
    public_url = f"{public_base}/{video_path.name}" if public_base else _upload_temp_public_video(video_path)
    if not public_url:
        return PostResult(status="failed", error="Could not obtain a public video URL for webhook upload")

    payload = {
        "platform": platform,
        "campaign_id": campaign_id,
        "title": title,
        "caption": caption,
        "local_file_path": str(video_path.resolve()),
        "public_video_url": public_url,
        "video_url": public_url,
    }
    try:
        resp = requests.post(webhook_url, json=payload, headers=headers, timeout=30)
        resp.raise_for_status()
        data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        return PostResult(
            status="posted" if data.get("post_url") else "queued",
            post_id=str(data.get("post_id", "")),
            post_url=str(data.get("post_url") or public_url),
        )
    except Exception as exc:
        return PostResult(status="failed", error=f"Webhook error: {exc}")


def post_youtube_shorts(video_path: Path, title: str, caption: str, campaign_id: str) -> PostResult:
    """Upload a vertical clip to YouTube Shorts using official YouTube Data API v3."""
    client_secrets = Path(os.getenv("YOUTUBE_CLIENT_SECRETS", "credentials/youtube_client_secret.json"))
    token_file = Path(os.getenv("YOUTUBE_TOKEN_FILE", "credentials/youtube_token.json"))

    if not client_secrets.exists() and not token_file.exists():
        wh = _post_via_webhook("youtube_shorts", video_path, title, caption, campaign_id)
        if wh:
            return wh
        return PostResult(
            status="queued",
            error="YouTube OAuth not configured (add credentials/youtube_client_secret.json)",
        )

    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload

        scopes = ["https://www.googleapis.com/auth/youtube.upload"]
        creds = None
        if token_file.exists():
            creds = Credentials.from_authorized_user_file(str(token_file), scopes)
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(str(client_secrets), scopes)
                creds = flow.run_local_server(port=0)
            token_file.parent.mkdir(parents=True, exist_ok=True)
            token_file.write_text(creds.to_json(), encoding="utf-8")

        youtube = build("youtube", "v3", credentials=creds)
        yt_title = title if "#shorts" in title.lower() else f"{title[:90]} #Shorts"
        body = {
            "snippet": {
                "title": yt_title[:100],
                "description": caption[:4900],
                "categoryId": "24",  # Entertainment
            },
            "status": {
                "privacyStatus": "public",
                "selfDeclaredMadeForKids": False,
            },
        }
        media = MediaFileUpload(str(video_path), mimetype="video/mp4", resumable=True)
        request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
        response = None
        while response is None:
            _status, response = request.next_chunk()
        vid = response["id"]
        return PostResult(
            status="posted",
            post_id=vid,
            post_url=f"https://www.youtube.com/shorts/{vid}",
        )
    except Exception as exc:
        return PostResult(status="failed", error=f"YouTube upload failed: {exc}")


def post_tiktok(video_path: Path, title: str, caption: str, campaign_id: str) -> PostResult:
    """Upload a clip to TikTok via Official Content Posting API v2 (or webhook fallback)."""
    token = os.getenv("TIKTOK_ACCESS_TOKEN", "").strip()
    if not token:
        wh = _post_via_webhook("tiktok", video_path, title, caption, campaign_id)
        if wh:
            return wh
        return PostResult(
            status="queued",
            error="TIKTOK_ACCESS_TOKEN not configured (set in .env or configure POSTING_WEBHOOK_URL)",
        )

    try:
        file_size = video_path.stat().st_size
        init_url = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
        }
        init_body = {
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": file_size,
                "chunk_size": file_size,
                "total_chunk_count": 1,
            }
        }
        r = requests.post(init_url, json=init_body, headers=headers, timeout=30)
        r.raise_for_status()
        data = r.json().get("data", {})
        upload_url = data["upload_url"]
        publish_id = data.get("publish_id", "")

        with video_path.open("rb") as f:
            up_headers = {
                "Content-Range": f"bytes 0-{file_size - 1}/{file_size}",
                "Content-Type": "video/mp4",
            }
            up_resp = requests.put(upload_url, data=f, headers=up_headers, timeout=180)
            up_resp.raise_for_status()

        return PostResult(
            status="posted",
            post_id=publish_id,
            post_url=f"tiktok:publish:{publish_id}",
        )
    except Exception as exc:
        return PostResult(status="failed", error=f"TikTok upload failed: {exc}")


def post_instagram_reels(video_path: Path, title: str, caption: str, campaign_id: str) -> PostResult:
    """Publish a Reel via Official Instagram Graph API (requires PUBLIC_MEDIA_BASE_URL) or webhook."""
    ig_user_id = os.getenv("INSTAGRAM_USER_ID", "").strip()
    ig_token = os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip()
    public_base = os.getenv("PUBLIC_MEDIA_BASE_URL", "").rstrip("/")

    if not (ig_user_id and ig_token and public_base):
        wh = _post_via_webhook("instagram_reels", video_path, title, caption, campaign_id)
        if wh:
            return wh
        return PostResult(
            status="queued",
            error="Instagram Graph API not configured (set INSTAGRAM_USER_ID, INSTAGRAM_ACCESS_TOKEN, PUBLIC_MEDIA_BASE_URL or POSTING_WEBHOOK_URL)",
        )

    try:
        video_url = f"{public_base}/{video_path.name}"
        create_resp = requests.post(
            f"https://graph.facebook.com/v21.0/{ig_user_id}/media",
            data={
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption[:2200],
                "access_token": ig_token,
            },
            timeout=30,
        )
        create_resp.raise_for_status()
        creation_id = create_resp.json()["id"]

        # Poll container processing status
        for _ in range(20):
            status_resp = requests.get(
                f"https://graph.facebook.com/v21.0/{creation_id}",
                params={"fields": "status_code", "access_token": ig_token},
                timeout=15,
            )
            code = status_resp.json().get("status_code")
            if code == "FINISHED":
                break
            if code == "ERROR":
                return PostResult(status="failed", error="Instagram media container failed")
            time.sleep(5)

        pub_resp = requests.post(
            f"https://graph.facebook.com/v21.0/{ig_user_id}/media_publish",
            data={"creation_id": creation_id, "access_token": ig_token},
            timeout=30,
        )
        pub_resp.raise_for_status()
        media_id = pub_resp.json()["id"]

        perm_resp = requests.get(
            f"https://graph.facebook.com/v21.0/{media_id}",
            params={"fields": "permalink", "access_token": ig_token},
            timeout=15,
        )
        permalink = perm_resp.json().get("permalink", "")
        return PostResult(status="posted", post_id=media_id, post_url=permalink)
    except Exception as exc:
        return PostResult(status="failed", error=f"Instagram upload failed: {exc}")


def publish_to_platform(
    platform: str,
    video_path: Path,
    title: str,
    caption: str,
    campaign_id: str,
    dry_run: bool = False,
) -> PostResult:
    if dry_run:
        return PostResult(status="queued", error="dry-run enabled")
    # 1. If Upload-Post is configured, use it for direct local MP4 upload to any platform!
    up = _post_via_upload_post(platform, video_path, title, caption)
    if up is not None:
        return up
    if platform == "youtube_shorts":
        return post_youtube_shorts(video_path, title, caption, campaign_id)
    if platform == "tiktok":
        return post_tiktok(video_path, title, caption, campaign_id)
    if platform == "instagram_reels":
        return post_instagram_reels(video_path, title, caption, campaign_id)
    return PostResult(status="failed", error=f"Unsupported platform: {platform}")
