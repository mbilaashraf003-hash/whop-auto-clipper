# Whop Clipping End-to-End Automation

100% free local clipping + multi-platform auto-posting + view/earnings tracking + background scheduling, tailored to **per-campaign Whop requirements**.

## Features
- **Per-Campaign Whop Rule Profiles (`campaigns.json`)**: Every Whop campaign has its own CPM, minimum views, allowed platforms, clip duration limits, visual style (`center_crop`, `split_screen`, `blur_bg`), Hormozi captions, watermark, required hashtags, and required mentions.
- **Auto Campaign Importer**: Paste a Whop campaign URL or copy-pasted requirements text and automatically generate its config.
- **100% Free Local Clipping**:
  - Downloads new videos automatically from YouTube channels/URLs (`yt-dlp`) or local `inbox/<campaign_id>/` folders.
  - Transcribes locally with word-level timestamps (`faster-whisper`).
  - Finds top viral moments using local hook + speaking-pace + audio-energy scoring (no paid LLM API required).
  - Renders `1080x1920` (9:16) H.264 MP4 clips with animated Hormozi word-by-word captions, optional split-screen B-roll (`assets/broll/`), and campaign watermarks.
- **Multi-Platform Auto-Posting**:
  - **YouTube Shorts** via official YouTube Data API v3 (free quota).
  - **TikTok** via Official Content Posting API v2.
  - **Instagram Reels** via Official Instagram Graph API.
  - **Universal Webhook (`POSTING_WEBHOOK_URL`)**: Route any/all platforms through Zapier, Make.com, n8n, Upload-Post, or Ayrshare.
- **Views & Whop Payout Tracker**:
  - Refreshes views & likes across YouTube/TikTok/Instagram using `yt-dlp`.
  - Calculates estimated Whop payouts (`views / 1000 * cpm_usd`).
  - Exports `output/whop_submission_queue.json` & `output/whop_report.csv` and sends optional Discord/Telegram alerts.

## Quick Start
1. Double-click `setup.bat` (creates `.venv`, installs dependencies, creates `.env`).
2. Import a Whop campaign's requirements:
   ```powershell
   .venv\Scripts\python.exe main.py import-campaign --name "Creator Name" --url "https://whop.com/..."
   ```
   (Or edit `campaigns.json` directly and add YouTube channel/video URLs or drop MP4 files into `inbox/<campaign_id>/`.)
3. Test clipping without uploading (`--dry-run`):
   ```powershell
   .venv\Scripts\python.exe main.py run --dry-run
   ```
4. Add your platform credentials in `.env` (YouTube OAuth JSON, TikTok token, Instagram token, or a Zapier/Upload-Post webhook).
5. Run continuously in background:
   - Option A: Double-click `start_background_daemon.bat`
   - Option B: Install as a Windows Scheduled Task (auto-runs every hour even after reboot):
     ```powershell
     powershell -ExecutionPolicy Bypass -File install_windows_task.ps1
     ```
6. Check dashboard & views anytime:
   ```powershell
   .venv\Scripts\python.exe main.py track
   .venv\Scripts\python.exe main.py status
   ```
