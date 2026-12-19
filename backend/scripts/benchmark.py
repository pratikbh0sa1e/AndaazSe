"""Independent ASR and visual benchmarks. One engine per process to isolate peak memory."""

from __future__ import annotations

import argparse
import json
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def speech(video: Path, engine: str, model: str, seconds: int) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "audio.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-i",
                str(video),
                "-t",
                str(seconds),
                "-ac",
                "1",
                "-ar",
                "16000",
                str(wav),
            ],
            check=True,
        )
        if engine.startswith("mlx"):
            import mlx_whisper

            start = time.monotonic()
            from mlx_whisper.audio import load_audio

            audio = load_audio(str(wav))
            window = 12 * 16000 if engine == "mlx-windowed" else len(audio)
            rows = []
            for offset in range(0, len(audio), window):
                result = mlx_whisper.transcribe(
                    audio[offset : offset + window],
                    path_or_hf_repo=model,
                    language="hi",
                    word_timestamps=True,
                    temperature=0.0,
                    condition_on_previous_text=False,
                )
                for segment in result["segments"]:
                    if segment["text"].strip():
                        rows.append(
                            {
                                "start": float(segment["start"]) + offset / 16000,
                                "end": float(segment["end"]) + offset / 16000,
                                "text": segment["text"],
                            }
                        )
        else:
            from faster_whisper import WhisperModel

            from andaaz.providers.stt_local import HINDI_CONTEXT

            start = time.monotonic()
            whisper = WhisperModel(model, device="cpu", compute_type="int8", local_files_only=True)
            segments, _ = whisper.transcribe(
                str(wav),
                language="hi",
                beam_size=3,
                temperature=0.0,
                vad_filter=True,
                word_timestamps=True,
                condition_on_previous_text=False,
                repetition_penalty=1.1,
                no_repeat_ngram_size=4,
                chunk_length=12,
                initial_prompt=HINDI_CONTEXT,
            )
            rows = [
                {"text": s.text, "start": float(s.start), "end": float(s.end)} for s in segments
            ]
        return {
            "seconds": round(time.monotonic() - start, 2),
            "segments": [{k: row[k] for k in ("start", "end", "text")} for row in rows],
        }


def vision(video: Path, model: str) -> dict[str, Any]:
    from andaaz.config import Settings
    from andaaz.providers.vision_local import LocalVisionProvider

    gold = json.loads((ROOT / "eval/gold/sample-visual.json").read_text())["frames"]
    provider = LocalVisionProvider(Settings(local_vision_mode="ollama", local_vision_model=model))
    with tempfile.TemporaryDirectory() as tmp:
        frames = []
        for row in gold:
            path = Path(tmp) / f"{row['second']}.jpg"
            subprocess.run(
                [
                    "ffmpeg",
                    "-loglevel",
                    "error",
                    "-ss",
                    str(row["second"]),
                    "-i",
                    str(video),
                    "-frames:v",
                    "1",
                    str(path),
                ],
                check=True,
            )
            frames.append((row["second"], path))
        start = time.monotonic()
        result = provider.analyze_frames(frames, "benchmark")
        elapsed = time.monotonic() - start
        events = {e.timestamp: e for e in result.events if e.confidence > 0}
        hits = 0
        for annotation in gold:
            event = events.get(annotation["second"])
            if event:
                labels = " ".join(
                    [
                        event.description,
                        *event.ingredients_seen,
                        *event.actions,
                        *event.utensils,
                        *event.cues,
                    ]
                ).lower()
                hits += int(any(label in labels for label in annotation["labels"]))
        return {
            "seconds": round(elapsed, 2),
            "hits": hits,
            "frames": len(frames),
            "analyzed": len(events),
            "failed": result.n_failed_frames,
            "events": [e.model_dump(exclude={"frame_path"}) for e in events.values()],
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["faster", "mlx", "mlx-windowed", "vision"])
    parser.add_argument("model")
    parser.add_argument("--video", type=Path, default=ROOT / "data/sample.mp4")
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    if args.engine == "vision":
        result = vision(args.video, args.model)
    else:
        result = speech(args.video, args.engine, args.model, args.seconds)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    result.update(
        engine=args.engine,
        model=args.model,
        client_peak_mib=round(peak / (1024**2 if sys.platform == "darwin" else 1024)),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
