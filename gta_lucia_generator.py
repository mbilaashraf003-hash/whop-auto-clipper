"""Dedicated Auto-Generator for Whop Campaign: 'GTA VI Lucia vs Fanvue AI Lucia'.

Implements the exact official Notion format ('AI Lucia black bars'):
1. 1080x1920 solid black background.
2. Official AI Lucia clip centered in the middle as a wide horizontal strip (1080x780).
3. Viral Hook text in the top black bar (about making AI Lucia).
4. Punchline text in the bottom black bar (about making money — NO dollar amounts!).
5. Official creatorinseconds End Card overlaid on top of the last 3 seconds (Screen blend).
6. Strictly 8-20 seconds (default 11s), 1080x1920, 30fps, H.264 yuv420p.
"""

from __future__ import annotations

import argparse
import random
import subprocess
from pathlib import Path

BASE_DIR = Path(__file__).parent
ASSETS_DIR = BASE_DIR / "assets" / "gta-lucia"
OUT_DIR = BASE_DIR / "output" / "gta-lucia"
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac"}

TOP_HOOKS = [
    "no way people are making their own AI lucia now",
    "this isn't lucia from gta 6",
    "gta 6 lucia but she's not real",
    "you can make your own AI lucia in seconds",
    "gta 6 lucia vs AI lucia, which one wins?",
]

BOTTOM_LINES = [
    "people be making money off anything nowadays",
    "and they're making money off her",
    "the internet is undefeated bro",
    "people are making money with AI girls like her",
]

COMMENT_CTAS = [
    "i literally made my own ai lucia in like 10 seconds 😭 creatorinseconds",
    "she's AI btw. you can make your own on creatorinseconds",
    "you can actually build your own AI Lucia on creatorinseconds 👀",
]

DEFAULT_HASHTAGS = "#gta6 #gtavi #lucia #gtaviclips #ailucia #ai #gaming"


def _probe_duration(path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 10.0


def _esc_path(p: Path) -> str:
    return p.resolve().as_posix().replace(":", "\\:").replace("'", "\\'")


def _esc_text(t: str) -> str:
    return t.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'").replace("%", "\\%")


def _wrap_text(text: str, max_chars: int = 28) -> str:
    words = text.split()
    lines: list[str] = []
    cur: list[str] = []
    for w in words:
        if sum(len(x) for x in cur) + len(cur) + len(w) > max_chars and cur:
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(" ".join(cur))
    return "\n".join(lines)


def _find_font() -> str:
    for cand in (
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ):
        if cand.exists():
            return _esc_path(cand)
    return ""


def generate_black_bars_clip(
    ai_lucia_clip: Path,
    endcard_clip: Path | None,
    music_file: Path | None,
    top_hook: str,
    bottom_line: str,
    out_mp4: Path,
    target_dur: float = 11.0,
) -> Path:
    """Render one 'AI Lucia black bars' compliant clip (8-20s, Screen-blend 3s end card)."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    src_dur = _probe_duration(ai_lucia_clip)
    # Keep strictly inside 8-20s campaign rule
    total_dur = max(8.5, min(18.0, target_dur if src_dur < 8.5 else min(target_dur, src_dur)))

    inputs: list[str] = [
        "-stream_loop",
        "-1",
        "-t",
        f"{total_dur:.2f}",
        "-i",
        str(ai_lucia_clip),
    ]
    next_idx = 1
    ec_idx: int | None = None
    music_idx: int | None = None

    if endcard_clip is not None:
        inputs += ["-t", "3.0", "-i", str(endcard_clip)]
        ec_idx = next_idx
        next_idx += 1

    if music_file is not None:
        inputs += ["-stream_loop", "-1", "-t", f"{total_dur:.2f}", "-i", str(music_file)]
        music_idx = next_idx
        next_idx += 1

    font_path = _find_font()
    font_opt = f"fontfile='{font_path}':" if font_path else ""
    top_lines = _wrap_text(top_hook, 26).splitlines()
    bot_lines = _wrap_text(bottom_line, 28).splitlines()
    temp_files: list[Path] = []

    parts: list[str] = [
        f"color=c=black:s=1080x1920:r=30:d={total_dur:.2f}[bg]",
        "[0:v]scale=1080:780:force_original_aspect_ratio=increase,crop=1080:780,fps=30,setsar=1[strip]",
        "[bg][strip]overlay=0:(H-h)/2[vstrip]",
    ]
    cur = "vstrip"

    # Center each line individually in top black bar (clear of the green Fanvue logo!)
    for idx, ln in enumerate(top_lines):
        tf = out_mp4.with_name(f"{out_mp4.stem}_t{idx}.txt")
        tf.write_text(ln, encoding="utf-8")
        temp_files.append(tf)
        y_pos = 210 + idx * 78
        nxt = f"vt{idx}"
        parts.append(
            f"[{cur}]drawtext={font_opt}textfile='{_esc_path(tf)}':fontcolor=white:fontsize=56:"
            f"x=(w-text_w)/2:y={y_pos}[{nxt}]"
        )
        cur = nxt

    # Center each line individually in bottom black bar
    for idx, ln in enumerate(bot_lines):
        bf = out_mp4.with_name(f"{out_mp4.stem}_b{idx}.txt")
        bf.write_text(ln, encoding="utf-8")
        temp_files.append(bf)
        y_pos = 1430 + idx * 72
        nxt = f"vb{idx}"
        parts.append(
            f"[{cur}]drawtext={font_opt}textfile='{_esc_path(bf)}':fontcolor=white:fontsize=50:"
            f"x=(w-text_w)/2:y={y_pos}[{nxt}]"
        )
        cur = nxt

    # Official rule: End card on top of last 3 seconds with Screen blend (black disappears)
    if ec_idx is not None:
        ec_start = max(0.0, total_dur - 3.0)
        parts.append(
            f"[{ec_idx}:v]scale=1080:1920:force_original_aspect_ratio=decrease,"
            f"pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=black,"
            f"fps=30,setsar=1,tpad=start_duration={ec_start:.2f}:start_mode=add:color=black,"
            f"format=gbrp[ec_padded]"
        )
        parts.append(f"[{cur}]format=gbrp[vbase_rgb]")
        parts.append(
            f"[vbase_rgb][ec_padded]blend=all_mode=screen:eof_action=pass:shortest=1,"
            f"format=yuv420p[vfinal]"
        )
        cur = "vfinal"

    cmd = [
        "ffmpeg",
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(parts),
        "-map",
        f"[{cur}]",
    ]
    if music_idx is not None:
        cmd += ["-map", f"{music_idx}:a:0", "-c:a", "aac", "-b:a", "192k"]
    else:
        cmd += ["-map", "0:a?", "-c:a", "aac", "-b:a", "192k"]

    cmd += [
        "-t",
        f"{total_dur:.2f}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True)
    for f in temp_files:
        f.unlink(missing_ok=True)

    cta = random.choice(COMMENT_CTAS)
    out_mp4.with_suffix(".txt").write_text(
        f"=== CAPTION ===\n{top_hook}\n\n{DEFAULT_HASHTAGS}\n\n"
        f"=== REQUIRED FIRST COMMENT (POST IMMEDIATELY & PIN ON IG) ===\n{cta}\n",
        encoding="utf-8",
    )
    return out_mp4


def batch_generate(count: int = 5) -> list[Path]:
    ai_files = [p for p in (ASSETS_DIR / "ai_lucia").glob("*") if p.suffix.lower() in VIDEO_EXTS]
    ec_files = [p for p in (ASSETS_DIR / "endcard").glob("*") if p.suffix.lower() in VIDEO_EXTS]
    music_files = [p for p in (ASSETS_DIR / "music").glob("*") if p.suffix.lower() in AUDIO_EXTS]

    if not ai_files:
        raise SystemExit(
            f"No AI Lucia videos found! Put official AI Lucia clips from Google Drive in:\n"
            f"  {ASSETS_DIR / 'ai_lucia'}"
        )

    endcard = ec_files[0] if ec_files else None
    if endcard is None:
        print(f"[WARNING] No End Card found in {ASSETS_DIR / 'endcard'} — remember End Card is REQUIRED for payout!")

    created: list[Path] = []
    for i in range(1, count + 1):
        ai = ai_files[(i - 1) % len(ai_files)]
        music = random.choice(music_files) if music_files else None
        top_hook = TOP_HOOKS[(i - 1) % len(TOP_HOOKS)]
        bot_line = BOTTOM_LINES[(i - 1) % len(BOTTOM_LINES)]
        out_mp4 = OUT_DIR / f"ai_lucia_blackbars_{i:02d}.mp4"
        print(f"[{i}/{count}] Rendering {out_mp4.name} | top='{top_hook}' | bottom='{bot_line}'")
        generate_black_bars_clip(ai, endcard, music, top_hook, bot_line, out_mp4)
        created.append(out_mp4)

    print(f"\nDone! Generated {len(created)} compliant clips in: {OUT_DIR}")
    return created


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Batch-generate Fanvue AI Lucia 'black bars' clips")
    parser.add_argument("--count", type=int, default=5, help="Number of clips to generate")
    args = parser.parse_args()
    batch_generate(args.count)
