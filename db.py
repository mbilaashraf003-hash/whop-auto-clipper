"""SQLite persistence layer for Whop Clipping Automation."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

DB_PATH = Path(__file__).parent / "whop_clipper.db"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS source_videos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    campaign_id TEXT NOT NULL,
                    source_key TEXT NOT NULL UNIQUE,
                    title TEXT,
                    source_url TEXT,
                    local_path TEXT,
                    duration_sec REAL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    error TEXT,
                    created_at TEXT NOT NULL,
                    processed_at TEXT
                );

                CREATE TABLE IF NOT EXISTS clips (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    campaign_id TEXT NOT NULL,
                    source_video_id INTEGER NOT NULL,
                    clip_index INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    hook_text TEXT,
                    start_sec REAL NOT NULL,
                    end_sec REAL NOT NULL,
                    duration_sec REAL NOT NULL,
                    score REAL NOT NULL,
                    style TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    caption_text TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ready',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (source_video_id) REFERENCES source_videos(id)
                );

                CREATE TABLE IF NOT EXISTS posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    clip_id INTEGER NOT NULL,
                    campaign_id TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    post_id TEXT,
                    post_url TEXT,
                    status TEXT NOT NULL DEFAULT 'queued',
                    whop_submitted INTEGER NOT NULL DEFAULT 0,
                    whop_submitted_at TEXT,
                    views INTEGER NOT NULL DEFAULT 0,
                    likes INTEGER NOT NULL DEFAULT 0,
                    estimated_earnings_usd REAL NOT NULL DEFAULT 0.0,
                    last_tracked_at TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    UNIQUE(clip_id, platform),
                    FOREIGN KEY (clip_id) REFERENCES clips(id)
                );

                CREATE TABLE IF NOT EXISTS view_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    post_id_ref INTEGER NOT NULL,
                    views INTEGER NOT NULL,
                    likes INTEGER NOT NULL DEFAULT 0,
                    captured_at TEXT NOT NULL,
                    FOREIGN KEY (post_id_ref) REFERENCES posts(id)
                );
                """
            )

    def has_source_video(self, source_key: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM source_videos WHERE source_key = ?", (source_key,)
            ).fetchone()
            return row is not None

    def add_source_video(
        self,
        campaign_id: str,
        source_key: str,
        title: str,
        source_url: str = "",
        local_path: str = "",
        duration_sec: float = 0.0,
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO source_videos
                (campaign_id, source_key, title, source_url, local_path, duration_sec, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (campaign_id, source_key, title, source_url, local_path, duration_sec, utc_now()),
            )
            return int(cur.lastrowid)

    def update_source_video(
        self,
        video_id: int,
        status: str,
        local_path: str | None = None,
        duration_sec: float | None = None,
        error: str | None = None,
    ) -> None:
        fields = ["status = ?"]
        values: list[Any] = [status]
        if local_path is not None:
            fields.append("local_path = ?")
            values.append(local_path)
        if duration_sec is not None:
            fields.append("duration_sec = ?")
            values.append(duration_sec)
        if error is not None:
            fields.append("error = ?")
            values.append(error)
        if status in ("done", "failed"):
            fields.append("processed_at = ?")
            values.append(utc_now())
        values.append(video_id)
        with self._connect() as conn:
            conn.execute(f"UPDATE source_videos SET {', '.join(fields)} WHERE id = ?", values)

    def add_clip(
        self,
        campaign_id: str,
        source_video_id: int,
        clip_index: int,
        title: str,
        hook_text: str,
        start_sec: float,
        end_sec: float,
        score: float,
        style: str,
        file_path: str,
        caption_text: str,
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO clips
                (campaign_id, source_video_id, clip_index, title, hook_text,
                 start_sec, end_sec, duration_sec, score, style, file_path,
                 caption_text, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', ?)
                """,
                (
                    campaign_id,
                    source_video_id,
                    clip_index,
                    title,
                    hook_text,
                    start_sec,
                    end_sec,
                    round(end_sec - start_sec, 2),
                    round(score, 3),
                    style,
                    file_path,
                    caption_text,
                    utc_now(),
                ),
            )
            return int(cur.lastrowid)

    def get_unposted_clips(self, platform: str) -> list[sqlite3.Row]:
        with self._connect() as conn:
            return conn.execute(
                """
                SELECT c.*
                FROM clips c
                LEFT JOIN posts p ON p.clip_id = c.id AND p.platform = ?
                WHERE c.status = 'ready' AND (p.id IS NULL OR p.status = 'failed')
                ORDER BY c.id ASC
                """,
                (platform,),
            ).fetchall()

    def record_post(
        self,
        clip_id: int,
        campaign_id: str,
        platform: str,
        status: str,
        post_id: str = "",
        post_url: str = "",
        error: str = "",
    ) -> int:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO posts
                (clip_id, campaign_id, platform, post_id, post_url, status, error, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(clip_id, platform) DO UPDATE SET
                    post_id = excluded.post_id,
                    post_url = excluded.post_url,
                    status = excluded.status,
                    error = excluded.error
                """,
                (clip_id, campaign_id, platform, post_id, post_url, status, error, utc_now()),
            )
            row = conn.execute(
                "SELECT id FROM posts WHERE clip_id = ? AND platform = ?",
                (clip_id, platform),
            ).fetchone()
            return int(row["id"])

    def get_posted_items(self) -> list[sqlite3.Row]:
        with self._connect() as conn:
            return conn.execute(
                """
                SELECT p.*, c.title AS clip_title, c.file_path
                FROM posts p
                JOIN clips c ON c.id = p.clip_id
                WHERE p.status = 'posted' AND p.post_url != ''
                ORDER BY p.id DESC
                """
            ).fetchall()

    def update_post_metrics(
        self, post_row_id: int, views: int, likes: int, cpm_usd: float, min_views: int
    ) -> None:
        earnings = round((views / 1000.0) * cpm_usd, 4) if views >= min_views else 0.0
        now = utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE posts
                SET views = ?, likes = ?, estimated_earnings_usd = ?, last_tracked_at = ?
                WHERE id = ?
                """,
                (views, likes, earnings, now, post_row_id),
            )
            conn.execute(
                """
                INSERT INTO view_snapshots (post_id_ref, views, likes, captured_at)
                VALUES (?, ?, ?, ?)
                """,
                (post_row_id, views, likes, now),
            )

    def mark_whop_submitted(self, post_row_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE posts SET whop_submitted = 1, whop_submitted_at = ? WHERE id = ?",
                (utc_now(), post_row_id),
            )

    def get_dashboard_summary(self) -> dict[str, Any]:
        with self._connect() as conn:
            videos = conn.execute("SELECT COUNT(*) AS n FROM source_videos").fetchone()["n"]
            clips = conn.execute("SELECT COUNT(*) AS n FROM clips").fetchone()["n"]
            posts_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_posts,
                    SUM(CASE WHEN status = 'posted' THEN 1 ELSE 0 END) AS posted,
                    SUM(CASE WHEN status = 'queued' THEN 1 ELSE 0 END) AS queued,
                    SUM(CASE WHEN whop_submitted = 1 THEN 1 ELSE 0 END) AS submitted,
                    COALESCE(SUM(views), 0) AS total_views,
                    COALESCE(SUM(estimated_earnings_usd), 0.0) AS total_earnings
                FROM posts
                """
            ).fetchone()
            return {
                "source_videos": videos,
                "clips_generated": clips,
                "total_posts": posts_row["total_posts"] or 0,
                "posted": posts_row["posted"] or 0,
                "queued": posts_row["queued"] or 0,
                "whop_submitted": posts_row["submitted"] or 0,
                "total_views": posts_row["total_views"] or 0,
                "estimated_earnings_usd": round(posts_row["total_earnings"] or 0.0, 2),
            }

    def export_whop_submission_queue(self, out_path: Path) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT p.id, p.campaign_id, p.platform, p.post_url, p.views,
                       p.estimated_earnings_usd, p.whop_submitted, c.title
                FROM posts p
                JOIN clips c ON c.id = p.clip_id
                WHERE p.status = 'posted' AND p.whop_submitted = 0
                ORDER BY p.campaign_id, p.id
                """
            ).fetchall()
        data = [dict(r) for r in rows]
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return data
