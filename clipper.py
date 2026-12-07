"""Multi-style 9:16 FFmpeg video clipper with animated Hormozi ASS captions and watermarks."""

from __future__ import annotations

import random
import subprocess
from pathlib import Path
from typing import Any

from viral_detector import ViralClipCandidate, WordTiming

BROLL_EXTS = {".mp4", ".mov", ".mkv", ".webm"}


def _fmt_ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape a Windows path for FFmpeg's ass/subtitles filter."""
    posix = path.resolve().as_posix()
    return posix.replace(":", "\\:").replace("'", "\\'")


def generate_hormozi_ass(
    words: list[WordTiming],
    clip_start: float,
    out_ass: Path,
    caption_cfg: dict[str, Any],
) -> Path:
    """Create word-by-word highlighted ASS subtitles for 1080x1920 vertical video."""
    font_name = caption_cfg.get("font_name", "Arial Black")
    font_size = int(caption_cfg.get("font_size", 76))
    primary = caption_cfg.get("primary_color", "&H00FFFFFF")
    highlight = caption_cfg.get("highlight_color", "&H0000FFFF")
    chunk_size = max(1, int(caption_cfg.get("words_per_chunk", 3)))

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},{primary},{highlight},&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,3,2,80,80,380,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]

    # Group words into short punchy chunks (2-4 words)
    chunks: list[list[WordTiming]] = []
    for idx in range(0, len(words), chunk_size):
        chunks.append(words[idx : idx + chunk_size])

    for chunk in chunks:
        for active_idx, active_w in enumerate(chunk):
            st = max(0.0, active_w.start - clip_start)
            en = max(st + 0.08, active_w.end - clip_start)
            rendered_tokens = []
            for j, w in enumerate(chunk):
                token = _escape_ass_text(w.word.upper())
                if j == active_idx:
                    rendered_tokens.append(f"{{\\c{highlight}\\fscx112\\fscy112}}{token}{{\\c{primary}\\fscx100\\fscy100}}")
                else:
                    rendered_tokens.append(token)
            text = " ".join(rendered_tokens)
            lines.append(
                f"Dialogue: 0,{_fmt_ass_time(st)},{_fmt_ass_time(en)},Default,,0,0,0,,{text}\n"
            )

    out_ass.parent.mkdir(parents=True, exist_ok=True)
    out_ass.write_text("".join(lines), encoding="utf-8")
    return out_ass


def _pick_broll(broll_dir: Path) -> Path | None:
    if not broll_dir.exists():
        return None
    files = [p for p in broll_dir.iterdir() if p.is_file() and p.suffix.lower() in BROLL_EXTS]
    return random.choice(files) if files else None


def _watermark_xy(position: str) -> str:
    mapping = {
        "top_left": "40:120",
        "top_right": "W-w-40:120",
        "bottom_left": "40:H-h-220",
        "bottom_right": "W-w-40:H-h-220",
        "center_top": "(W-w)/2:110",
    }
    return mapping.get(position, "W-w-40:120")


def build_caption_post_text(title: str, reqs: dict[str, Any]) -> str:
    hashtags = " ".join(reqs.get("required_hashtags", []))
    mentions = " ".join(reqs.get("required_mentions", []))
    template = reqs.get("caption_template", "{title}\n\n{mentions} {hashtags}")
    text = template.format(title=title, mentions=mentions, hashtags=hashtags)
    return "\n".join(line.strip() for line in text.splitlines()).strip()


def render_clip(
    source_video: Path,
    candidate: ViralClipCandidate,
    out_mp4: Path,
    reqs: dict[str, Any],
    base_dir: Path,
    broll_dir: Path,
) -> Path:
    """Render a 1080x1920 vertical clip matching campaign style, captions, and watermark rules."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    duration = max(1.0, candidate.end - candidate.start)
    style = reqs.get("style", "center_crop")
    caption_cfg = reqs.get("captions", {})
    watermark_cfg = reqs.get("watermark", {})

    broll_path = _pick_broll(broll_dir) if style == "split_screen" else None
    if style == "split_screen" and broll_path is None:
        style = "center_crop"

    inputs: list[str] = [
        "-ss",
        f"{candidate.start:.3f}",
        "-t",
        f"{duration:.3f}",
        "-i",
        str(source_video),
    ]
    next_idx = 1
    broll_idx: int | None = None
    wm_idx: int | None = None

    if broll_path is not None:
        inputs += ["-stream_loop", "-1", "-t", f"{duration:.3f}", "-i", str(broll_path)]
        broll_idx = next_idx
        next_idx += 1

    wm_image = None
    if watermark_cfg.get("enabled") and watermark_cfg.get("image_path"):
        cand_wm = base_dir / watermark_cfg["image_path"]
        if cand_wm.exists():
            wm_image = cand_wm
            inputs += ["-i", str(wm_image)]
            wm_idx = next_idx
            next_idx += 1

    filter_parts: list[str] = []

    if style == "split_screen" and broll_idx is not None:
        filter_parts.append(
            "[0:v]scale=1080:960:force_original_aspect_ratio=increase,crop=1080:960,setsar=1[top]"
        )
        filter_parts.append(
            f"[{broll_idx}:v]scale=1080:960:force_original_aspect_ratio=increase,crop=1080:960,setsar=1[bot]"
        )
        filter_parts.append("[top][bot]vstack=inputs=2[vbase]")
    elif style == "blur_bg":
        filter_parts.append(
            "[0:v]split=2[bg_in][fg_in];"
            "[bg_in]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:6,setsar=1[bg];"
            "[fg_in]scale=1080:-2:force_original_aspect_ratio=decrease,setsar=1[fg];"
            "[bg][fg]overlay=(W-w)/2:(H-h)/2[vbase]"
        )
    else:
        # center_crop (default 9:16)
        filter_parts.append(
            "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1[vbase]"
        )

    cur_label = "vbase"

    # Optional animated ASS captions
    if caption_cfg.get("enabled", True) and candidate.words:
        ass_path = out_mp4.with_suffix(".ass")
        generate_hormozi_ass(candidate.words, candidate.start, ass_path, caption_cfg)
        escaped_ass = _escape_ffmpeg_filter_path(ass_path)
        filter_parts.append(f"[{cur_label}]ass='{escaped_ass}'[vcap]")
        cur_label = "vcap"

    # Optional image watermark
    if wm_idx is not None:
        pos = _watermark_xy(watermark_cfg.get("position", "top_right"))
        opacity = float(watermark_cfg.get("opacity", 0.85))
        filter_parts.append(
            f"[{wm_idx}:v]scale=220:-1,format=rgba,colorchannelmixer=aa={opacity:.2f}[wm];"
            f"[{cur_label}][wm]overlay={pos}[vwm]"
        )
        cur_label = "vwm"
    elif watermark_cfg.get("enabled") and watermark_cfg.get("text"):
        wm_text = watermark_cfg["text"].replace(":", "\\:").replace("'", "\\'")
        font_opt = ""
        for cand_font in (Path("C:/Windows/Fonts/arialbd.ttf"), Path("C:/Windows/Fonts/arial.ttf")):
            if cand_font.exists():
                font_opt = f"fontfile='{_escape_ffmpeg_filter_path(cand_font)}':"
                break
        filter_parts.append(
            f"[{cur_label}]drawtext={font_opt}text='{wm_text}':fontcolor=white@0.75:fontsize=38:"
            f"borderw=2:bordercolor=black@0.8:x=w-tw-40:y=110[vwm]"
        )
        cur_label = "vwm"

    filter_complex = ";".join(filter_parts)

    cmd = [
        "ffmpeg",
        "-y",
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        f"[{cur_label}]",
        "-map",
        "0:a?",
        "-r",
        "30",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True)
    return out_mp4
