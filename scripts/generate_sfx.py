"""Synthesize clean, subtle UI sound effects for AI Signal Studio reels.

Generates royalty-free WAV files using Python's standard library (math + wave):
- pop.wav: tactile card / badge pop
- whoosh.wav: smooth scene / card transition sweep
- tick.wav: crisp stepper / counter click
- chime.wav: warm two-tone highlight / CTA chime
"""

from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 44100


def write_wav(path: Path, samples: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for s in samples:
            clamped = max(-1.0, min(1.0, s))
            frames.extend(struct.pack("<h", int(clamped * 32767)))
        wf.writeframes(bytes(frames))


def make_pop(duration: float = 0.09) -> list[float]:
    n = int(SAMPLE_RATE * duration)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.exp(-t * 48.0) * min(1.0, t / 0.004)
        freq = 520.0 * math.exp(-t * 14.0) + 140.0
        out.append(0.55 * env * math.sin(2.0 * math.pi * freq * t))
    return out


def make_tick(duration: float = 0.045) -> list[float]:
    n = int(SAMPLE_RATE * duration)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.exp(-t * 95.0) * min(1.0, t / 0.002)
        val = math.sin(2.0 * math.pi * 1350.0 * t) + 0.4 * math.sin(2.0 * math.pi * 2400.0 * t)
        out.append(0.4 * env * val)
    return out


def make_whoosh(duration: float = 0.28) -> list[float]:
    rng = random.Random(42)
    n = int(SAMPLE_RATE * duration)
    out = []
    prev = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        norm = t / duration
        env = math.sin(math.pi * norm) ** 1.4
        noise = rng.uniform(-1.0, 1.0)
        alpha = 0.05 + 0.28 * math.sin(math.pi * norm)
        prev = prev + alpha * (noise - prev)
        tone = 0.12 * math.sin(2.0 * math.pi * (160.0 + 380.0 * norm) * t)
        out.append(0.45 * env * (prev * 1.8 + tone))
    return out


def make_chime(duration: float = 0.55) -> list[float]:
    n = int(SAMPLE_RATE * duration)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env1 = math.exp(-t * 7.5) * min(1.0, t / 0.008)
        t2 = max(0.0, t - 0.075)
        env2 = (math.exp(-t2 * 6.5) * min(1.0, t2 / 0.008)) if t >= 0.075 else 0.0
        v1 = math.sin(2.0 * math.pi * 587.33 * t)  # D5
        v2 = math.sin(2.0 * math.pi * 880.00 * t2)  # A5
        out.append(0.32 * (env1 * v1 + 0.9 * env2 * v2))
    return out


def main() -> None:
    out_dir = Path("assets/sfx")
    write_wav(out_dir / "pop.wav", make_pop())
    write_wav(out_dir / "tick.wav", make_tick())
    write_wav(out_dir / "whoosh.wav", make_whoosh())
    write_wav(out_dir / "chime.wav", make_chime())
    print(f"Generated UI SFX in {out_dir.resolve()}")


if __name__ == "__main__":
    main()
