"""100% Free Local Transcription (faster-whisper) + Viral Moment Detector."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HOOK_PHRASES = [
    "nobody talks about",
    "the secret",
    "stop doing",
    "here's why",
    "here is why",
    "biggest mistake",
    "million",
    "billion",
    "crazy",
    "insane",
    "never",
    "always",
    "truth is",
    "most people",
    "listen to this",
    "wait until",
    "do not",
    "don't",
    "how to",
    "why you",
    "secret to",
    "broke",
    "rich",
    "money",
    "viral",
    "hack",
    "rule",
    "warning",
    "actually",
    "literally",
    "unbelievable",
]


@dataclass
class WordTiming:
    word: str
    start: float
    end: float


@dataclass
class ViralClipCandidate:
    start: float
    end: float
    score: float
    title: str
    hook_text: str
    words: list[WordTiming]


def extract_audio_wav(video_path: Path, wav_path: Path) -> Path:
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(wav_path),
    ]
    subprocess.run(cmd, capture_output=True, check=True)
    return wav_path


def compute_audio_energy_per_second(wav_path: Path) -> list[float]:
    """Read 16kHz mono 16-bit PCM WAV and compute RMS energy per second."""
    import array
    import math
    import wave

    energies: list[float] = []
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        n_frames = wf.getnframes()
        for offset in range(0, n_frames, sr):
            raw = wf.readframes(sr)
            if not raw:
                break
            samples = array.array("h")
            samples.frombytes(raw)
            if not samples:
                energies.append(0.0)
                continue
            rms = math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768.0
            energies.append(rms)
    return energies


def load_wav_float32(wav_path: Path):
    """Load 16kHz mono 16-bit PCM WAV directly as float32 numpy array (avoids PyAV version issues)."""
    import wave
    import numpy as np

    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def transcribe_local(video_path: Path, work_dir: Path) -> tuple[list[dict[str, Any]], list[float]]:
    """Transcribe locally with faster-whisper and word-level timestamps."""
    wav_path = work_dir / f"{video_path.stem}_16k.wav"
    extract_audio_wav(video_path, wav_path)
    energies = compute_audio_energy_per_second(wav_path)
    audio_np = load_wav_float32(wav_path)

    from faster_whisper import WhisperModel

    model_name = os.getenv("WHISPER_MODEL", "base")
    device = os.getenv("WHISPER_DEVICE", "auto")
    compute_type = os.getenv("WHISPER_COMPUTE_TYPE", "int8")

    model = WhisperModel(model_name, device=device, compute_type=compute_type)
    seg_iter, _info = model.transcribe(
        audio_np,
        word_timestamps=True,
        vad_filter=True,
    )

    segments: list[dict[str, Any]] = []
    for seg in seg_iter:
        words = []
        if seg.words:
            for w in seg.words:
                txt = (w.word or "").strip()
                if txt:
                    words.append(WordTiming(word=txt, start=float(w.start), end=float(w.end)))
        segments.append(
            {
                "start": float(seg.start),
                "end": float(seg.end),
                "text": (seg.text or "").strip(),
                "words": words,
            }
        )
    return segments, energies


def _make_title(text: str) -> str:
    clean = re.sub(r"\s+", " ", text).strip()
    first_sentence = re.split(r"[.!?]", clean)[0].strip()
    words = first_sentence.split()[:10]
    title = " ".join(words).strip(" ,;:-")
    if not title:
        title = "Viral Clip"
    return title[:85]


def _score_window(
    text: str,
    start: float,
    end: float,
    words: list[WordTiming],
    energies: list[float],
) -> float:
    dur = max(1.0, end - start)
    lower = text.lower()
    score = 0.0

    # 1. Opening 4-second hook strength
    opening = " ".join(w.word for w in words if w.start <= start + 4.5).lower()
    if "?" in opening:
        score += 3.0
    if any(p in opening for p in HOOK_PHRASES):
        score += 4.0
    if re.search(r"\b\d+(?:%|k|m|x|\$)?\b", opening):
        score += 2.0

    # 2. Full-clip high-retention cues
    hook_hits = sum(1 for p in HOOK_PHRASES if p in lower)
    score += min(6.0, hook_hits * 1.2)
    score += min(3.0, text.count("?") * 1.0 + text.count("!") * 0.8)

    # 3. Speaking pace (2.3 - 3.6 words/sec is ideal for retention)
    wps = len(words) / dur
    if 2.2 <= wps <= 3.8:
        score += 3.0
    elif 1.6 <= wps < 2.2 or 3.8 < wps <= 4.5:
        score += 1.5

    # 4. Audio energy peak vs average
    if energies:
        i0 = max(0, int(start))
        i1 = min(len(energies), max(i0 + 1, int(end)))
        clip_energy = sum(energies[i0:i1]) / max(1, i1 - i0)
        avg_energy = sum(energies) / max(1, len(energies))
        if avg_energy > 0:
            score += min(4.0, (clip_energy / avg_energy) * 2.0)

    # 5. Clean ending bonus
    if text.rstrip().endswith((".", "!", "?")):
        score += 1.5

    return round(score, 3)


def find_viral_clips(
    segments: list[dict[str, Any]],
    energies: list[float],
    min_dur: float = 20.0,
    max_dur: float = 58.0,
    top_n: int = 3,
    total_duration: float = 0.0,
) -> list[ViralClipCandidate]:
    """Select top non-overlapping viral clips from transcript segments."""
    if not segments:
        # Fallback if video has no speech (e.g. music/gameplay): pick highest-energy windows
        return _energy_only_fallback(energies, min_dur, max_dur, top_n, total_duration)

    candidates: list[ViralClipCandidate] = []
    n = len(segments)
    for i in range(n):
        start = segments[i]["start"]
        acc_text: list[str] = []
        acc_words: list[WordTiming] = []
        for j in range(i, n):
            end = segments[j]["end"]
            dur = end - start
            acc_text.append(segments[j]["text"])
            acc_words.extend(segments[j]["words"])
            if dur < min_dur:
                continue
            if dur > max_dur:
                break
            full_text = " ".join(acc_text).strip()
            score = _score_window(full_text, start, end, acc_words, energies)
            hook_text = " ".join(w.word for w in acc_words[:12]).strip()
            candidates.append(
                ViralClipCandidate(
                    start=start,
                    end=end,
                    score=score,
                    title=_make_title(full_text),
                    hook_text=hook_text,
                    words=list(acc_words),
                )
            )

    # If the source video itself is shorter than min_dur, take the whole video
    if not candidates and segments:
        start = segments[0]["start"]
        end = segments[-1]["end"]
        all_words = [w for s in segments for w in s["words"]]
        full_text = " ".join(s["text"] for s in segments).strip()
        return [
            ViralClipCandidate(
                start=start,
                end=end,
                score=5.0,
                title=_make_title(full_text),
                hook_text=" ".join(w.word for w in all_words[:12]),
                words=all_words,
            )
        ]

    candidates.sort(key=lambda c: c.score, reverse=True)
    selected: list[ViralClipCandidate] = []
    for cand in candidates:
        overlaps = any(
            not (cand.end <= s.start + 3.0 or cand.start >= s.end - 3.0) for s in selected
        )
        if not overlaps:
            selected.append(cand)
        if len(selected) >= top_n:
            break

    selected.sort(key=lambda c: c.start)
    return selected


def _energy_only_fallback(
    energies: list[float],
    min_dur: float,
    max_dur: float,
    top_n: int,
    total_duration: float,
) -> list[ViralClipCandidate]:
    dur = int(min(max_dur, max(min_dur, 30)))
    total = int(total_duration or len(energies))
    if total <= dur:
        return [
            ViralClipCandidate(
                start=0.0,
                end=float(max(1, total)),
                score=5.0,
                title="Highlight Clip 1",
                hook_text="",
                words=[],
            )
        ]
    windows = []
    step = max(5, dur // 3)
    for s in range(0, total - dur + 1, step):
        e = s + dur
        score = sum(energies[s:e]) / max(1, e - s) if energies else 1.0
        windows.append((score, float(s), float(e)))
    windows.sort(reverse=True)
    picked: list[ViralClipCandidate] = []
    for idx, (sc, s, e) in enumerate(windows):
        if any(not (e <= p.start or s >= p.end) for p in picked):
            continue
        picked.append(
            ViralClipCandidate(
                start=s,
                end=e,
                score=round(sc * 100, 2),
                title=f"Highlight Clip {idx + 1}",
                hook_text="",
                words=[],
            )
        )
        if len(picked) >= top_n:
            break
    return picked
