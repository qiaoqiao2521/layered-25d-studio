"""Audio loudness normalization, automatic Chinese/English viseme timing, and BGM ducking."""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path
import subprocess
from typing import Any

import numpy as np
from scipy.io import wavfile
from scipy.ndimage import uniform_filter1d

from ..core.manifest import write_json
from ..core.runtime import detect_runtime


_VOWEL_ORDER = ("a", "o", "e", "i", "u")


def _pinyin_to_visemes(text: str) -> list[str]:
    """Map arbitrary Chinese/Latin text into a sequence of A/E/I/O/U viseme symbols."""
    has_pypinyin = importlib.util.find_spec("pypinyin") is not None
    tokens: list[str] = []
    if has_pypinyin:
        from pypinyin import Style, lazy_pinyin  # type: ignore

        for item in lazy_pinyin(text, style=Style.NORMAL):
            tokens.append(item.lower())
    else:
        for ch in text:
            if ch.isascii() and ch.isalpha():
                tokens.append(ch.lower())
            elif "\u4e00" <= ch <= "\u9fff":
                # Deterministic fallback distribution when pypinyin is not installed
                tokens.append(_VOWEL_ORDER[ord(ch) % len(_VOWEL_ORDER)])

    visemes: list[str] = []
    for tok in tokens:
        found = [v.upper() for v in _VOWEL_ORDER if v in tok]
        if found:
            visemes.append(found[0])
    return visemes or ["A", "E", "O", "I", "U"]


def _read_wav_mono_f32(path: Path, sample_rate: int = 48000) -> np.ndarray:
    rt = detect_runtime()
    if rt.ffmpeg:
        raw = subprocess.check_output(
            [
                rt.ffmpeg, "-nostdin", "-hide_banner", "-v", "error",
                "-i", str(path), "-f", "f32le", "-acodec", "pcm_f32le",
                "-ac", "1", "-ar", str(sample_rate), "-",
            ]
        )
        return np.frombuffer(raw, dtype="<f4").copy()
    sr, data = wavfile.read(path)
    if data.ndim > 1:
        data = data.mean(axis=1)
    if np.issubdtype(data.dtype, np.integer):
        data = data.astype(np.float32) / float(np.iinfo(data.dtype).max)
    else:
        data = data.astype(np.float32)
    if sr != sample_rate:
        new_len = max(1, round(len(data) * sample_rate / sr))
        data = np.interp(np.linspace(0, len(data) - 1, new_len), np.arange(len(data)), data).astype(np.float32)
    return data


def _synth_dark_ambient_bed(length: int, sample_rate: int = 48000) -> np.ndarray:
    """Deterministic gentle dark ambient stereo pad for voice ducking when no custom BGM is provided."""
    t = np.arange(length, dtype=np.float32) / float(sample_rate)
    env = np.minimum(1.0, t / 0.8) * np.minimum(1.0, (length / sample_rate - t) / 1.2)
    left = (
        0.045 * np.sin(2 * np.pi * 110.0 * t)
        + 0.028 * np.sin(2 * np.pi * 164.81 * t + 0.4)
        + 0.018 * np.sin(2 * np.pi * 220.0 * t + 0.3 * np.sin(0.6 * t))
    ) * env
    right = (
        0.045 * np.sin(2 * np.pi * 110.35 * t + 0.3)
        + 0.028 * np.sin(2 * np.pi * 164.81 * t + 1.1)
        + 0.018 * np.sin(2 * np.pi * 261.63 * t + 0.3 * np.cos(0.5 * t))
    ) * env
    return np.stack([left, right], axis=-1).astype(np.float32)


def build_audio_timing(
    voice_wav: str | Path,
    out_dir: str | Path,
    *,
    dialogue_text: str = "",
    fps: int = 30,
    lead_sec: float = 0.45,
    tail_sec: float = 0.75,
    bgm_wav: str | Path | None = None,
) -> dict[str, Any]:
    """Normalize voice audio, compute per-frame viseme + RMS/energy timing.json, and mix ducked BGM."""
    sr = 48000
    step = sr // fps
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    raw_voice = _read_wav_mono_f32(Path(voice_wav), sr)
    peak = float(np.max(np.abs(raw_voice))) if len(raw_voice) else 1.0
    if peak > 1e-6:
        raw_voice = raw_voice * (0.72 / peak)

    lead = int(round(lead_sec * sr))
    tail = int(round(tail_sec * sr))
    total_frames = max(fps * 2, math.ceil((lead + len(raw_voice) + tail) / step))
    total_samples = total_frames * step
    mono = np.zeros(total_samples, dtype=np.float32)
    mono[lead : lead + len(raw_voice)] = raw_voice

    # Per-frame RMS and speech gate
    frames_rms = np.array(
        [float(np.sqrt(np.mean(mono[i * step : (i + 1) * step] ** 2))) for i in range(total_frames)],
        dtype=np.float32,
    )
    rms_max = float(frames_rms.max()) if len(frames_rms) else 1.0
    norm_rms = np.clip(frames_rms / max(rms_max, 1e-5), 0.0, 1.0)
    speech_mask = norm_rms > 0.09

    viseme_seq = _pinyin_to_visemes(dialogue_text)
    active_indices = np.flatnonzero(speech_mask)
    frame_rows: list[dict[str, Any]] = []
    for i in range(total_frames):
        is_sp = bool(speech_mask[i])
        if is_sp and len(active_indices):
            progress = float(np.searchsorted(active_indices, i)) / max(1.0, float(len(active_indices)))
            vis = viseme_seq[min(len(viseme_seq) - 1, int(progress * len(viseme_seq)))]
        else:
            vis = "REST"
        breath = float(0.5 - 0.5 * math.cos(2 * math.pi * (i / fps) / 3.8))
        frame_rows.append(
            {
                "f": i,
                "time": round(i / fps, 5),
                "rms": round(float(norm_rms[i]), 5),
                "energy": round(float(norm_rms[i] ** 1.25), 5),
                "speech": is_sp,
                "viseme": vis,
                "mouth_open": round(float(np.clip(norm_rms[i] * 1.18, 0.0, 1.0)) if is_sp else 0.0, 4),
                "breath": round(breath, 4),
            }
        )

    # Smooth ducking gain for stereo BGM bed
    env_samples = uniform_filter1d(np.abs(mono), size=int(0.18 * sr))
    env_norm = np.clip(env_samples / max(float(env_samples.max()), 1e-5), 0.0, 1.0)
    duck = 1.0 - 0.62 * np.clip(env_norm * 1.8, 0.0, 1.0)

    if bgm_wav and Path(bgm_wav).is_file():
        b_mono = _read_wav_mono_f32(Path(bgm_wav), sr)
        tiled = np.resize(b_mono, total_samples)
        bgm = np.stack([tiled, tiled], axis=-1) * 0.25
    else:
        bgm = _synth_dark_ambient_bed(total_samples, sr)
    mixed = bgm * duck[:, None] + np.stack([mono, mono], axis=-1) * 0.92
    mixed = np.clip(mixed, -0.96, 0.96)

    wavfile.write(out / "voice.wav", sr, (np.clip(mono, -1.0, 1.0) * 32767.0).astype(np.int16))
    wavfile.write(out / "mix.wav", sr, (mixed * 32767.0).astype(np.int16))

    segments = []
    if len(active_indices):
        segments.append(
            {
                "start": round(float(active_indices[0]) / fps, 3),
                "end": round(float(active_indices[-1]) / fps, 3),
                "text": dialogue_text or "(voice)",
            }
        )
    timing = {
        "fps": fps,
        "frame_count": total_frames,
        "duration_sec": round(total_frames / fps, 4),
        "segments": segments,
        "frames": frame_rows,
    }
    write_json(out / "timing.json", timing, compact=True)
    if dialogue_text:
        srt = f"1\n00:00:00,450 --> 00:00:{total_frames / fps:06.3f}\n{dialogue_text}\n".replace(".", ",")
        (out / "dialogue.srt").write_text(srt, encoding="utf-8")
    return timing
