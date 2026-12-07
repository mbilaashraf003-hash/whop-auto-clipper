"""Whop Clipping End-to-End Automation — Main CLI & Background Scheduler."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from campaign_parser import fetch_whop_page_text, parse_requirements_text, upsert_campaign
from clipper import build_caption_post_text, render_clip
from db import Database
from intake import discover_campaign_videos, download_video, probe_duration
from posters import publish_to_platform
from tracker import send_alert, track_all_posts
from viral_detector import find_viral_clips, transcribe_local

BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "campaigns.json"


def load_config() -> dict[str, Any]:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def run_pipeline(dry_run: bool = False, only_campaign: str | None = None) -> None:
    cfg = load_config()
    settings = cfg.get("settings", {})
    db = Database()

    downloads_dir = BASE_DIR / settings.get("downloads_dir", "downloads")
    output_dir = BASE_DIR / settings.get("output_dir", "output")
    broll_dir = BASE_DIR / settings.get("broll_folder", "assets/broll")
    max_new = int(settings.get("max_new_videos_per_run", 2))

    campaigns = [c for c in cfg.get("campaigns", []) if c.get("enabled", True)]
    if only_campaign:
        campaigns = [c for c in campaigns if c["id"] == only_campaign]

    if not campaigns:
        print("[!] No enabled campaigns found in campaigns.json")
        return

    for camp in campaigns:
        cid = camp["id"]
        reqs = camp.get("requirements", {})
        print(f"\n=== Campaign: {camp['name']} ({cid}) ===")

        new_videos = discover_campaign_videos(camp, db, BASE_DIR, max_new=max_new)
        print(f"  Discovered {len(new_videos)} new source video(s).")

        for item in new_videos:
            vid_row_id = db.add_source_video(
                campaign_id=cid,
                source_key=item["source_key"],
                title=item["title"],
                source_url=item["source_url"],
                local_path=item["local_path"],
            )
            try:
                if item["local_path"]:
                    video_path = Path(item["local_path"])
                    title = item["title"]
                    duration = probe_duration(video_path)
                else:
                    print(f"  Downloading: {item['source_url']}")
                    video_path, title, duration = download_video(
                        item["source_url"], downloads_dir / cid
                    )
                db.update_source_video(
                    vid_row_id,
                    status="processing",
                    local_path=str(video_path),
                    duration_sec=duration,
                )

                print(f"  Transcribing locally with Whisper: {video_path.name} ({duration:.1f}s)")
                work_dir = downloads_dir / cid / "_work"
                segments, energies = transcribe_local(video_path, work_dir)

                candidates = find_viral_clips(
                    segments=segments,
                    energies=energies,
                    min_dur=float(reqs.get("min_duration_sec", 20)),
                    max_dur=float(reqs.get("max_duration_sec", 58)),
                    top_n=int(reqs.get("clips_per_video", settings.get("default_clips_per_video", 3))),
                    total_duration=duration,
                )
                print(f"  Selected {len(candidates)} viral clip(s).")

                clip_out_dir = output_dir / cid / video_path.stem
                for idx, cand in enumerate(candidates, start=1):
                    out_mp4 = clip_out_dir / f"clip_{idx:02d}.mp4"
                    print(
                        f"    Rendering clip {idx}/{len(candidates)} "
                        f"[{cand.start:.1f}s - {cand.end:.1f}s] score={cand.score} style={reqs.get('style', 'center_crop')}"
                    )
                    render_clip(
                        source_video=video_path,
                        candidate=cand,
                        out_mp4=out_mp4,
                        reqs=reqs,
                        base_dir=BASE_DIR,
                        broll_dir=broll_dir,
                    )
                    caption_text = build_caption_post_text(cand.title, reqs)
                    out_mp4.with_suffix(".txt").write_text(caption_text, encoding="utf-8")

                    clip_id = db.add_clip(
                        campaign_id=cid,
                        source_video_id=vid_row_id,
                        clip_index=idx,
                        title=cand.title,
                        hook_text=cand.hook_text,
                        start_sec=cand.start,
                        end_sec=cand.end,
                        score=cand.score,
                        style=reqs.get("style", "center_crop"),
                        file_path=str(out_mp4),
                        caption_text=caption_text,
                    )
                    print(f"    Saved clip #{clip_id}: {out_mp4}")

                db.update_source_video(vid_row_id, status="done")
            except Exception as exc:
                print(f"  [ERROR] Failed processing {item['title']}: {exc}")
                db.update_source_video(vid_row_id, status="failed", error=str(exc))

        # Auto-post all ready unposted clips for each required platform
        for platform in reqs.get("platforms", []):
            unposted = [r for r in db.get_unposted_clips(platform) if r["campaign_id"] == cid]
            for clip_row in unposted:
                clip_path = Path(clip_row["file_path"])
                if not clip_path.exists():
                    continue
                print(f"  Publishing clip #{clip_row['id']} -> {platform} (dry_run={dry_run})")
                res = publish_to_platform(
                    platform=platform,
                    video_path=clip_path,
                    title=clip_row["title"],
                    caption=clip_row["caption_text"],
                    campaign_id=cid,
                    dry_run=dry_run,
                )
                db.record_post(
                    clip_id=clip_row["id"],
                    campaign_id=cid,
                    platform=platform,
                    status=res.status,
                    post_id=res.post_id,
                    post_url=res.post_url,
                    error=res.error,
                )
                print(f"    -> {res.status} {res.post_url or res.error}")
                if res.status == "posted":
                    send_alert(
                        f"New Whop Clip Posted!\nCampaign: {camp['name']}\nPlatform: {platform}\nURL: {res.post_url}"
                    )

    queue = db.export_whop_submission_queue(output_dir / "whop_submission_queue.json")
    print(f"\nDone. Pending Whop submission links exported: {len(queue)} -> {output_dir / 'whop_submission_queue.json'}")


def cmd_import_campaign(args: argparse.Namespace) -> None:
    text = ""
    title = args.name or ""
    if args.text_file:
        text = Path(args.text_file).read_text(encoding="utf-8")
    elif args.url:
        print(f"Fetching Whop page: {args.url}")
        try:
            fetched_title, text = fetch_whop_page_text(args.url)
            if not title:
                title = fetched_title
        except Exception as exc:
            print(f"[!] Could not fetch page directly ({exc}). Paste campaign requirements below and press Ctrl+Z then Enter:")
            text = sys.stdin.read()
    else:
        print("Paste Whop campaign requirements text below, then press Ctrl+Z + Enter (Windows):")
        text = sys.stdin.read()

    campaign = parse_requirements_text(text=text, name=title, whop_url=args.url or "")
    upsert_campaign(campaign, CONFIG_PATH)
    print(f"\nImported campaign '{campaign['name']}' (id={campaign['id']}) into {CONFIG_PATH}:")
    print(json.dumps(campaign, indent=2))


def cmd_track(_args: argparse.Namespace) -> None:
    cfg = load_config()
    db = Database()
    out_dir = BASE_DIR / cfg.get("settings", {}).get("output_dir", "output")
    campaigns_by_id = {c["id"]: c for c in cfg.get("campaigns", [])}
    updated = track_all_posts(db, campaigns_by_id, out_dir)
    print(f"Updated metrics for {updated} posted clip(s). Report: {out_dir / 'whop_report.csv'}")


def cmd_status(_args: argparse.Namespace) -> None:
    db = Database()
    summary = db.get_dashboard_summary()
    print("\n=== Whop Clipping Automation Dashboard ===")
    for k, v in summary.items():
        print(f"  {k:24s}: {v}")
    posts = db.get_posted_items()
    if posts:
        print("\nRecent Posted Clips:")
        for r in posts[:15]:
            sub = "SUBMITTED" if r["whop_submitted"] else "PENDING_WHOP"
            print(
                f"  [#{r['id']}] {r['campaign_id']} | {r['platform']} | "
                f"views={r['views']} | ${r['estimated_earnings_usd']:.2f} | {sub} | {r['post_url']}"
            )


def cmd_mark_submitted(args: argparse.Namespace) -> None:
    db = Database()
    db.mark_whop_submitted(args.post_id)
    print(f"Marked post #{args.post_id} as submitted on Whop.")


def cmd_daemon(args: argparse.Namespace) -> None:
    import schedule

    cfg = load_config()
    settings = cfg.get("settings", {})
    check_mins = int(settings.get("check_interval_minutes", 60))
    track_mins = int(settings.get("track_views_interval_minutes", 180))

    print(
        f"Starting Whop Clipping Background Daemon "
        f"(clip/post every {check_mins}m, track views every {track_mins}m)..."
    )

    def job_clip_and_post() -> None:
        try:
            run_pipeline(dry_run=args.dry_run)
        except Exception as exc:
            print(f"[Daemon Error - Pipeline] {exc}")

    def job_track() -> None:
        try:
            cmd_track(args)
        except Exception as exc:
            print(f"[Daemon Error - Tracker] {exc}")

    job_clip_and_post()
    schedule.every(check_mins).minutes.do(job_clip_and_post)
    schedule.every(track_mins).minutes.do(job_track)

    while True:
        schedule.run_pending()
        time.sleep(15)


def main() -> None:
    load_dotenv(BASE_DIR / ".env")
    parser = argparse.ArgumentParser(description="Whop Clipping End-to-End Automation")
    sub = parser.add_subparsers(dest="command", required=True)

    p_imp = sub.add_parser("import-campaign", help="Auto-parse a Whop campaign URL or rules text")
    p_imp.add_argument("--name", default="", help="Campaign name")
    p_imp.add_argument("--url", default="", help="Whop campaign URL")
    p_imp.add_argument("--text-file", default="", help="Path to text file with Whop rules")
    p_imp.set_defaults(func=cmd_import_campaign)

    p_run = sub.add_parser("run", help="Run one full clipping + posting cycle")
    p_run.add_argument("--dry-run", action="store_true", help="Generate clips without uploading")
    p_run.add_argument("--campaign", default=None, help="Only run one campaign ID")
    p_run.set_defaults(func=lambda a: run_pipeline(dry_run=a.dry_run, only_campaign=a.campaign))

    p_trk = sub.add_parser("track", help="Refresh views & estimated Whop earnings")
    p_trk.set_defaults(func=cmd_track)

    p_st = sub.add_parser("status", help="Show automation dashboard & earnings")
    p_st.set_defaults(func=cmd_status)

    p_sub = sub.add_parser("mark-submitted", help="Mark a posted clip as submitted on Whop")
    p_sub.add_argument("post_id", type=int, help="Post row ID from status")
    p_sub.set_defaults(func=cmd_mark_submitted)

    p_dm = sub.add_parser("daemon", help="Run continuously on a background schedule")
    p_dm.add_argument("--dry-run", action="store_true", help="Generate clips without uploading")
    p_dm.set_defaults(func=cmd_daemon)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
