#!/usr/bin/env python3
"""Chunk a local audio file and transcribe each chunk with SiliconFlow ASR.

The transcription endpoint returns text only, so chunk boundaries are kept in
the output JSON/SRT as coarse timestamps for downstream pacing analysis.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import subprocess
import tempfile
import urllib.error
import urllib.request
import uuid
from pathlib import Path


ENDPOINT = "https://api.siliconflow.cn/v1/audio/transcriptions"
MODEL = "FunAudioLLM/SenseVoiceSmall"


def multipart(fields: dict[str, str], file_path: Path) -> tuple[bytes, str]:
    boundary = f"----eianun-siliconflow-{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                value.encode(),
                b"\r\n",
            ]
        )
    mime = mimetypes.guess_type(file_path.name)[0] or "audio/mpeg"
    chunks.extend(
        [
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="file"; filename="{file_path.name}"\r\n'.encode(),
            f"Content-Type: {mime}\r\n\r\n".encode(),
            file_path.read_bytes(),
            b"\r\n",
            f"--{boundary}--\r\n".encode(),
        ]
    )
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def transcribe(api_key: str, audio: Path) -> str:
    body, content_type = multipart({"model": MODEL}, audio)
    request = urllib.request.Request(
        ENDPOINT,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": content_type,
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"SiliconFlow HTTP {exc.code}: {detail[:600]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接 SiliconFlow: {exc.reason}") from exc
    text = payload.get("text")
    if not isinstance(text, str):
        raise RuntimeError(f"响应缺少 text 字段: {json.dumps(payload, ensure_ascii=False)[:600]}")
    return text.strip()


def make_chunks(source: Path, chunk_dir: Path, seconds: int) -> list[Path]:
    chunk_dir.mkdir(parents=True, exist_ok=True)
    for old in chunk_dir.glob("chunk_*.mp3"):
        old.unlink()
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(source),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "64k",
        "-f",
        "segment",
        "-segment_time",
        str(seconds),
        "-reset_timestamps",
        "1",
        "-y",
        str(chunk_dir / "chunk_%03d.mp3"),
    ]
    subprocess.run(command, check=True)
    return sorted(chunk_dir.glob("chunk_*.mp3"))


def srt_time(value: float) -> str:
    millis = int(round(value * 1000))
    hours, millis = divmod(millis, 3_600_000)
    minutes, millis = divmod(millis, 60_000)
    seconds, millis = divmod(millis, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("audio", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--chunk-seconds", type=int, default=30)
    args = parser.parse_args()

    api_key = os.getenv("SILICONFLOW_API_KEY")
    if not api_key:
        raise SystemExit("缺少 SILICONFLOW_API_KEY")
    if not args.audio.exists():
        raise SystemExit(f"音频不存在: {args.audio}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    chunk_dir = args.output_dir / "chunks"
    chunks = make_chunks(args.audio, chunk_dir, args.chunk_seconds)
    rows: list[dict[str, object]] = []
    for index, chunk in enumerate(chunks):
        start = index * args.chunk_seconds
        print(f"transcribe chunk {index + 1}/{len(chunks)} ({start}s)", flush=True)
        text = transcribe(api_key, chunk)
        rows.append({"index": index, "start": start, "end": start + args.chunk_seconds, "text": text})

    (args.output_dir / "transcript_chunks.json").write_text(
        json.dumps({"model": MODEL, "chunk_seconds": args.chunk_seconds, "chunks": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    full_text = "\n".join(str(row["text"]) for row in rows)
    (args.output_dir / "transcript.txt").write_text(full_text, encoding="utf-8")
    srt_blocks = []
    for index, row in enumerate(rows, 1):
        srt_blocks.append(
            f"{index}\n{srt_time(float(row['start']))} --> {srt_time(float(row['end']))}\n{row['text']}\n"
        )
    (args.output_dir / "transcript.srt").write_text("\n".join(srt_blocks), encoding="utf-8")
    print(f"wrote {args.output_dir / 'transcript_chunks.json'}", flush=True)


if __name__ == "__main__":
    main()
