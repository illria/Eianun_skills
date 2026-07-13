"""Request Chatterbox Multilingual V3 on a Modal A10 GPU.

The pinned Modal image tries the V3 selector first and automatically falls
back to Multilingual V2 when the installed package predates that selector.

This is intentionally a batch-style Modal Function rather than a permanent
public endpoint. It uploads only a short reference clip and returns one WAV;
the model weights stay in a Modal Volume, not on the Mac.

Run from the project root after `modal setup` and creating the cache volume:

  modal volume create eianun-chatterbox-hf-cache
  modal run modal/chatterbox_v3_tts.py \
    --reference-audio ../assets/user_assets/voice/reference.wav \
    --script-file outputs/<project>/rewrite/script.srt \
    --output outputs/<project>/voice/narration_chatterbox_v3.wav
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

import modal


APP_NAME = "eianun-auto-recut-chatterbox-v3"
CACHE_VOLUME_NAME = "eianun-chatterbox-hf-cache"
CACHE_MOUNT = "/root/.cache/huggingface"

image = (
    modal.Image.debian_slim(python_version="3.10")
    .apt_install("ffmpeg")
    .uv_pip_install(
        "chatterbox-tts==0.1.6",
        "fastapi[standard]==0.124.4",
        "peft==0.18.0",
    )
)

cache_volume = modal.Volume.from_name(CACHE_VOLUME_NAME)
app = modal.App(APP_NAME, image=image)


_TIMING_RE = re.compile(
    r"(?P<start>\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*"
    r"(?P<end>\d{2}:\d{2}:\d{2},\d{3})"
)


def _clock_seconds(value: str) -> float:
    hours, minutes, rest = value.split(":")
    seconds, millis = rest.split(",")
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000


def _spoken_text(path: Path, max_seconds: float = 0.0) -> str:
    raw = path.read_text(encoding="utf-8-sig")
    parts: list[str] = []
    blocks = re.split(r"\n\s*\n", raw)
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        timing = next((line for line in lines if _TIMING_RE.search(line)), "")
        if max_seconds > 0 and timing:
            match = _TIMING_RE.search(timing)
            if match and _clock_seconds(match.group("start")) >= max_seconds:
                break
        for line in lines:
            if not line or line.isdigit() or "-->" in line:
                continue
            line = re.sub(r"<\/?[^>]+>", "", line)
            parts.append(line)
    return " ".join(parts).strip()


def _reference_bytes(path: Path, seconds: float = 30.0) -> bytes:
    """Extract a clean 30-second mono reference locally before sending it to Modal."""
    if not path.exists():
        raise FileNotFoundError(path)
    with tempfile.TemporaryDirectory(prefix="eianun-modal-ref-") as tmp:
        target = Path(tmp) / "reference.wav"
        command = [
            "ffmpeg", "-y", "-i", str(path), "-t", str(seconds),
            "-ac", "1", "-ar", "24000", str(target),
        ]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg 提取参考音频失败: {result.stderr[-600:]}")
        return target.read_bytes()


@app.cls(
    image=image,
    gpu="A10G",
    timeout=900,
    scaledown_window=300,
    volumes={CACHE_MOUNT: cache_volume},
)
class ChatterboxV3:
    @modal.enter()
    def load(self) -> None:
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS

        try:
            self.model = ChatterboxMultilingualTTS.from_pretrained(
                device="cuda",
                t3_model="v3",
            )
            self.model_variant = "v3"
        except TypeError as exc:
            # chatterbox-tts 0.1.6 in the Modal example predates the V3
            # selector. Keep the cloud job usable with its multilingual V2
            # checkpoint instead of failing before the first preview.
            print(f"V3 参数不可用，回退到 Multilingual V2: {exc}")
            self.model = ChatterboxMultilingualTTS.from_pretrained(device="cuda")
            self.model_variant = "v2"

    @modal.method()
    def generate(
        self,
        text: str,
        reference_audio: bytes,
        language_id: str = "zh",
        exaggeration: float = 0.4,
        cfg_weight: float = 0.3,
    ) -> bytes:
        import io

        import tempfile as _tempfile
        import torchaudio as ta

        with _tempfile.NamedTemporaryFile(suffix=".wav") as ref:
            ref.write(reference_audio)
            ref.flush()
            try:
                wav = self.model.generate(
                    text,
                    language_id=language_id,
                    audio_prompt_path=ref.name,
                    exaggeration=exaggeration,
                    cfg_weight=cfg_weight,
                )
            except TypeError:
                # Older multilingual builds accept the same controls except
                # for language_id when the model is already language-specific.
                wav = self.model.generate(
                    text,
                    audio_prompt_path=ref.name,
                    exaggeration=exaggeration,
                    cfg_weight=cfg_weight,
                )
        buffer = io.BytesIO()
        ta.save(buffer, wav, self.model.sr, format="wav")
        return buffer.getvalue()


@app.local_entrypoint()
def main(
    reference_audio: str = "../assets/user_assets/voice/reference.wav",
    script_file: str = "outputs/example-project/rewrite/script.srt",
    output: str = "outputs/example-project/voice/narration_chatterbox_v3.wav",
    language_id: str = "zh",
    exaggeration: float = 0.4,
    cfg_weight: float = 0.3,
    preview_seconds: float = 0.0,
) -> None:
    text = _spoken_text(Path(script_file), max_seconds=preview_seconds)
    if not text:
        raise ValueError("脚本没有可合成的文字")
    reference = _reference_bytes(Path(reference_audio))
    audio_bytes = ChatterboxV3().generate.remote(
        text,
        reference,
        language_id=language_id,
        exaggeration=exaggeration,
        cfg_weight=cfg_weight,
    )
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(audio_bytes)
    print(f"Modal Chatterbox 音频已写入: {output_path}")
