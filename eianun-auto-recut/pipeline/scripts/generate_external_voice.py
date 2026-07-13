#!/usr/bin/env python3
"""External voice-clone/TTS adapter for the Eianun ReCut pipeline.

The script intentionally uses the standard library only. API keys are read from
environment variables and are never written to the project or printed.

Examples:
  # Validate the request shape without making a network call.
  python3 generate_external_voice.py --dry-run --provider stepfun --mode preview \
    --reference-audio ../assets/user_assets/voice/reference.wav \
    --script-file outputs/<project>/rewrite/script.srt \
    --output outputs/<project>/voice/preview.wav

  # StepFun: upload a temporary 8s reference, preview the cloned voice.
  STEPFUN_API_KEY=... python3 generate_external_voice.py \
    --provider stepfun --mode preview ...

  # SiliconFlow: create a user voice from the temporary reference and synthesize.
  SILICONFLOW_API_KEY=... python3 generate_external_voice.py \
    --provider siliconflow --mode preview ...
"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any


STEPFUN_BASE = "https://api.stepfun.com/v1"
SILICONFLOW_BASE = "https://api.siliconflow.cn/v1"


def parse_srt(path: Path) -> str:
    """Return spoken text from an SRT while dropping cue numbers/timestamps."""
    raw = path.read_text(encoding="utf-8-sig")
    lines: list[str] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.isdigit() or "-->" in stripped:
            continue
        stripped = re.sub(r"<\/?[^>]+>", "", stripped)
        lines.append(stripped)
    return " ".join(lines)


def read_script(path: Path) -> str:
    return parse_srt(path) if path.suffix.lower() == ".srt" else path.read_text(encoding="utf-8-sig").strip()


def compact_text(text: str, limit: int | None = None) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit] if limit else text


def require_key(provider: str) -> str:
    names = {
        "stepfun": ("STEPFUN_API_KEY", "STEP_API_KEY"),
        "siliconflow": ("SILICONFLOW_API_KEY",),
    }[provider]
    for name in names:
        if os.getenv(name):
            return os.environ[name]
    raise RuntimeError(f"缺少 {provider} API Key。请在当前终端设置 {', '.join(names)}，不要把密钥写入项目文件。")


def load_local_env() -> None:
    """Load an ignored local env file without adding a dotenv dependency."""
    candidates = [Path.cwd() / ".env", Path(__file__).resolve().parents[1] / ".env.local"]
    for path in candidates:
        if not path.exists():
            continue
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            name = name.strip()
            value = value.strip().strip("'\"")
            if name and value and name not in os.environ:
                os.environ[name] = value


def http_request(url: str, *, method: str, headers: dict[str, str], body: bytes) -> tuple[bytes, str]:
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            return response.read(), response.headers.get("content-type", "")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"外部 API 返回 HTTP {exc.code}: {detail[:800]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接外部 API: {exc.reason}") from exc


def json_request(url: str, *, api_key: str, payload: dict[str, Any]) -> Any:
    raw, content_type = http_request(
        url,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
    )
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"接口返回的不是 JSON（Content-Type: {content_type or 'unknown'}）") from exc


def multipart_body(fields: dict[str, str], file_field: str, file_path: Path) -> tuple[bytes, str]:
    boundary = f"----eianun-recut-{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
            value.encode("utf-8"),
            b"\r\n",
        ])
    mime = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    chunks.extend([
        f"--{boundary}\r\n".encode(),
        f'Content-Disposition: form-data; name="{file_field}"; filename="{file_path.name}"\r\n'.encode(),
        f"Content-Type: {mime}\r\n\r\n".encode(),
        file_path.read_bytes(),
        b"\r\n",
        f"--{boundary}--\r\n".encode(),
    ])
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def upload_stepfun(api_key: str, audio_path: Path) -> str:
    body, content_type = multipart_body({"purpose": "storage"}, "file", audio_path)
    raw, _ = http_request(
        f"{STEPFUN_BASE}/files",
        method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": content_type},
        body=body,
    )
    result = json.loads(raw.decode("utf-8"))
    file_id = result.get("id")
    if not file_id:
        raise RuntimeError(f"StepFun 文件上传成功但没有返回 file id: {json.dumps(result, ensure_ascii=False)[:500]}")
    return str(file_id)


def delete_stepfun_file(api_key: str, file_id: str) -> None:
    """Remove the temporary reference upload after a preview request."""
    try:
        http_request(
            f"{STEPFUN_BASE}/files/{file_id}",
            method="DELETE",
            headers={"Authorization": f"Bearer {api_key}"},
            body=b"",
        )
    except RuntimeError as exc:
        # Do not hide a successful preview because cleanup was rejected; surface
        # the cleanup issue without printing credentials.
        print(f"警告：StepFun 临时参考文件删除失败，请到控制台手动删除（{exc}）", file=sys.stderr)


def upload_siliconflow(api_key: str, audio_path: Path, *, model: str, custom_name: str, reference_text: str) -> str:
    body, content_type = multipart_body(
        {"model": model, "customName": custom_name, "text": reference_text},
        "file",
        audio_path,
    )
    raw, _ = http_request(
        f"{SILICONFLOW_BASE}/uploads/audio/voice",
        method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": content_type},
        body=body,
    )
    result = json.loads(raw.decode("utf-8"))
    voice_id = result.get("uri") or result.get("id")
    if not voice_id:
        raise RuntimeError(f"硅基流动音色上传成功但没有返回 uri: {json.dumps(result, ensure_ascii=False)[:500]}")
    return str(voice_id)


def prepare_reference(source: Path, seconds: float) -> tuple[Path, tempfile.TemporaryDirectory[str] | None]:
    """Create a clean 5–10s mono reference when ffmpeg is available."""
    if not source.exists():
        raise FileNotFoundError(source)
    if source.suffix.lower() in {".wav", ".mp3"} and shutil.which("ffmpeg"):
        temp_dir = tempfile.TemporaryDirectory(prefix="eianun-voice-")
        target = Path(temp_dir.name) / "reference_8s.wav"
        command = [
            "ffmpeg", "-y", "-i", str(source), "-t", str(seconds),
            "-ac", "1", "-ar", "24000", str(target),
        ]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            temp_dir.cleanup()
            raise RuntimeError(f"ffmpeg 提取参考音频失败: {result.stderr[-500:]}")
        return target, temp_dir
    return source, None


def write_stepfun_preview(result: dict[str, Any], output: Path) -> None:
    audio_b64 = result.get("sample_audio")
    if not isinstance(audio_b64, str):
        raise RuntimeError(f"StepFun 试听响应没有 sample_audio: {json.dumps(result, ensure_ascii=False)[:800]}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(base64.b64decode(audio_b64))


def write_binary(result: bytes, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(result)


def synthesize_stepfun(
    api_key: str,
    *,
    model: str,
    voice: str,
    text: str,
    output: Path,
    speed: float,
    instruction: str,
) -> None:
    payload: dict[str, Any] = {
        "model": model,
        "voice": voice,
        "input": text,
        "response_format": "mp3",
        "speed": speed,
        "sample_rate": 24000,
    }
    if model == "stepaudio-2.5-tts":
        payload["instruction"] = instruction
    raw, _ = http_request(
        f"{STEPFUN_BASE}/audio/speech",
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
    )
    write_binary(raw, output)


def synthesize_siliconflow(
    api_key: str,
    *,
    model: str,
    voice: str,
    text: str,
    output: Path,
    speed: float,
    instruction: str,
) -> None:
    # SiliconFlow/CosyVoice2 accepts a natural-language prompt before
    # <|endofprompt|>; keep the spoken text after the separator.
    prompted_text = f"{instruction}<|endofprompt|>{text}" if instruction else text
    payload = {
        "model": model,
        "voice": voice,
        "input": prompted_text,
        "response_format": "mp3",
        "stream": False,
        "speed": speed,
    }
    raw, _ = http_request(
        f"{SILICONFLOW_BASE}/audio/speech",
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
    )
    write_binary(raw, output)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Eianun ReCut 外部 API 声音复刻 / TTS")
    parser.add_argument("--provider", choices=("stepfun", "siliconflow"), required=True)
    parser.add_argument("--mode", choices=("preview", "create-voice", "synthesize"), default="preview")
    parser.add_argument("--reference-audio", type=Path, help="5–10 秒参考音频；传入长音频时脚本会提取开头片段")
    parser.add_argument("--reference-text", default="", help="参考音频中的原文；不传时由服务商自动识别")
    parser.add_argument("--script-file", type=Path, required=True, help="SRT/TXT 重写稿")
    parser.add_argument("--sample-text", default="", help="试听文本；StepFun 建议不超过 50 字")
    parser.add_argument("--voice-id", default="", help="已有的外部音色 ID；synthesize 模式可直接使用")
    parser.add_argument("--model", default="", help="模型名；默认按服务商选择")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--speed", type=float, default=0.92)
    parser.add_argument(
        "--instruction",
        default="中文科技教程口播，语气自然从容，句间有短暂停顿，清晰，不要赶。",
        help="StepAudio 2.5 的全局语气指令",
    )
    parser.add_argument("--reference-seconds", type=float, default=8.0)
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    load_local_env()
    model = args.model or ("stepaudio-2.5-tts" if args.provider == "stepfun" else "FunAudioLLM/CosyVoice2-0.5B")
    script_text = compact_text(read_script(args.script_file))
    sample_text = compact_text(args.sample_text or script_text, 50)

    if args.mode in {"preview", "create-voice"} and not args.reference_audio:
        raise SystemExit(f"{args.mode} 模式需要 --reference-audio")
    if not script_text:
        raise SystemExit("--script-file 没有可合成文本")
    if args.speed < 0.5 or args.speed > 2:
        raise SystemExit("--speed 必须在 0.5–2 之间")

    print(json.dumps({
        "provider": args.provider,
        "mode": args.mode,
        "model": model,
        "script_chars": len(script_text),
        "sample_chars": len(sample_text),
        "output": str(args.output),
        "network": not args.dry_run,
    }, ensure_ascii=False, indent=2))
    if args.dry_run:
        return 0

    api_key = require_key(args.provider)
    if args.mode in {"preview", "create-voice"}:
        reference, temp_dir = prepare_reference(args.reference_audio, args.reference_seconds)
        stepfun_file_id = ""
        try:
            if args.provider == "stepfun":
                stepfun_file_id = upload_stepfun(api_key, reference)
                if args.mode == "preview":
                    preview_payload = {
                        "model": model,
                        "file_id": stepfun_file_id,
                        "text": args.reference_text or None,
                        "sample_text": sample_text,
                        "response_format": "wav",
                        "speed": args.speed,
                        "instruction": args.instruction if model == "stepaudio-2.5-tts" else None,
                    }
                    result = json_request(
                        f"{STEPFUN_BASE}/audio/voices/preview",
                        api_key=api_key,
                        payload={key: value for key, value in preview_payload.items() if value is not None},
                    )
                    result = {key: value for key, value in result.items() if value is not None}
                    write_stepfun_preview(result, args.output)
                    print(f"StepFun 试听已写入: {args.output}")
                else:
                    create_payload = {
                        "model": model,
                        "file_id": stepfun_file_id,
                        "text": args.reference_text or None,
                    }
                    result = json_request(
                        f"{STEPFUN_BASE}/audio/voices",
                        api_key=api_key,
                        payload={key: value for key, value in create_payload.items() if value is not None},
                    )
                    voice_id = result.get("id") if isinstance(result, dict) else None
                    if not voice_id:
                        raise RuntimeError(f"StepFun 创建音色未返回 id: {json.dumps(result, ensure_ascii=False)[:600]}")
                    print(f"StepFun 音色已创建，voice_id={voice_id}。请把它作为 --voice-id 传给 synthesize。")
            else:
                voice_id = upload_siliconflow(
                    api_key,
                    reference,
                    model=model,
                    custom_name="eianun-auto-recut-preview",
                    reference_text=args.reference_text or sample_text,
                )
                if args.mode == "preview":
                    synthesize_siliconflow(
                        api_key,
                        model=model,
                        voice=voice_id,
                        text=sample_text,
                        output=args.output,
                        speed=args.speed,
                        instruction=args.instruction,
                    )
                    print(f"硅基流动试听已写入: {args.output}（音色 ID 已返回但不写入日志）")
                else:
                    print(f"硅基流动音色已创建，voice_id={voice_id}。请把它作为 --voice-id 传给 synthesize。")
        finally:
            if stepfun_file_id:
                delete_stepfun_file(api_key, stepfun_file_id)
            if temp_dir:
                temp_dir.cleanup()
        return 0

    voice_id = args.voice_id
    if not voice_id:
        raise SystemExit("synthesize 模式需要 --voice-id；先运行 preview 并在服务商返回的音色资产中取得 ID")
    if len(script_text) > 1000:
        raise SystemExit("当前脚本超过单次 1000 字限制，请先按章节拆分后分别合成；不会在这里静默截断")
    if args.provider == "stepfun":
        synthesize_stepfun(
            api_key,
            model=model,
            voice=voice_id,
            text=script_text,
            output=args.output,
            speed=args.speed,
            instruction=args.instruction,
        )
    else:
        synthesize_siliconflow(
            api_key,
            model=model,
            voice=voice_id,
            text=script_text,
            output=args.output,
            speed=args.speed,
            instruction=args.instruction,
        )
    print(f"外部 API 合成已写入: {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, RuntimeError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        raise SystemExit(1)
