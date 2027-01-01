"""Generate voiceover MP3 and exact word-boundary timings using edge-tts.

Usage:
    python scripts/generate_voiceover.py --text "Your script..." --out ep01/assets/audio/ep01-voice.mp3
    python scripts/generate_voiceover.py --script-file ep01/script.txt --out ep01/assets/audio/ep01-voice.mp3
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

import edge_tts

DEFAULT_VOICE = "en-IN-PrabhatNeural"
DEFAULT_RATE = "+14%"


async def synthesize(
    text: str,
    out_mp3: Path,
    out_timings: Path,
    voice: str,
    rate: str,
) -> dict:
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    out_timings.parent.mkdir(parents=True, exist_ok=True)

    for attempt in range(1, 6):
        words = []
        audio_chunks = bytearray()
        try:
            communicate = edge_tts.Communicate(
                text=text,
                voice=voice,
                rate=rate,
                boundary="WordBoundary",
            )
            async for chunk in communicate.stream():
                ctype = chunk.get("type")
                if ctype == "audio":
                    audio_chunks.extend(chunk["data"])
                elif ctype == "WordBoundary":
                    start_s = round(chunk["offset"] / 10_000_000, 3)
                    dur_s = round(chunk["duration"] / 10_000_000, 3)
                    words.append(
                        {
                            "word": chunk["text"],
                            "start": start_s,
                            "duration": dur_s,
                            "end": round(start_s + dur_s, 3),
                        }
                    )
            if audio_chunks:
                break
            raise RuntimeError("Empty audio received from edge-tts")
        except Exception:
            if attempt == 5:
                raise
            await asyncio.sleep(2.0 * attempt)

    out_mp3.write_bytes(bytes(audio_chunks))
    total_duration = round(words[-1]["end"] + 0.35, 3) if words else 0.0

    payload = {
        "voice": voice,
        "rate": rate,
        "duration": total_duration,
        "word_count": len(words),
        "words": words,
    }
    out_timings.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate voiceover + word timings")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--text", help="Inline voiceover script text")
    group.add_argument("--script-file", type=Path, help="Path to plain-text script")
    parser.add_argument("--out", type=Path, required=True, help="Output MP3 path")
    parser.add_argument("--timings", type=Path, help="Output JSON timings path")
    parser.add_argument("--voice", default=DEFAULT_VOICE, help="Edge TTS voice name")
    parser.add_argument("--rate", default=DEFAULT_RATE, help="Speech rate (e.g. +6%%)")
    args = parser.parse_args()

    text = args.text if args.text is not None else args.script_file.read_text(encoding="utf-8").strip()
    timings_path = args.timings or args.out.with_suffix(".timings.json")

    result = asyncio.run(synthesize(text, args.out, timings_path, args.voice, args.rate))
    print(f"Saved MP3: {args.out} ({result['word_count']} words, ~{result['duration']}s)")
    print(f"Saved timings: {timings_path}")


if __name__ == "__main__":
    main()
