"""Run the official Fun-CosyVoice3 zero-shot path on a Modal GPU.

The Mac uploads a short reference clip and the reference transcript. Model
weights are downloaded once into a Modal Volume and reused by later jobs.
This is the same zero-shot API used by the official CosyVoice3 demo, but
wrapped as a batch Modal function for the Eianun ReCut pipeline.

Example:

  modal run modal/cosyvoice3_tts.py \
    --reference-audio ../assets/user_assets/voice/reference.wav \
    --prompt-text "各个类型的免费 API，哪个可以用，可以用什么模型，这个仓库全部给它进行收集了，包括生图、语音、OCR" \
    --script-file outputs/<project>/rewrite/script.srt \
    --preview-seconds 10 \
    --output outputs/<project>/voice/preview_cosyvoice3_0_10s.wav
"""

from __future__ import annotations

import io
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import modal


APP_NAME = "eianun-auto-recut-cosyvoice3"
MODEL_VOLUME_NAME = "eianun-cosyvoice3-models"
MODEL_MOUNT = "/models"
MODEL_DIR = f"{MODEL_MOUNT}/Fun-CosyVoice3-0.5B"
REPO_DIR = "/opt/CosyVoice"


image = (
    modal.Image.debian_slim(python_version="3.10")
    .apt_install("ffmpeg", "git", "unzip")
    .run_commands(
        f"git clone --recursive --depth 1 https://github.com/FunAudioLLM/CosyVoice.git {REPO_DIR}"
    )
    .uv_pip_install(
        "torch==2.3.1",
        "torchaudio==2.3.1",
        "diffusers==0.29.0",
        "hyperpyyaml==1.2.3",
        "hydra-core==1.3.2",
        "lightning==2.2.5",
        "gdown==5.2.0",
        "inflect==7.3.1",
        "librosa==0.10.2",
        "matplotlib==3.7.5",
        "modelscope==1.20.0",
        "numpy==1.26.4",
        "omegaconf==2.3.0",
        "onnx==1.16.0",
        "onnxruntime-gpu==1.18.0",
        "openai-whisper==20231117",
        "pyarrow==18.1.0",
        "pyworld==0.3.4",
        "soundfile==0.12.1",
        "transformers==4.51.3",
        "x-transformers==2.11.24",
        "conformer==0.3.2",
        "wetext==0.0.4",
        "wget==3.2",
        "rich==13.7.1",
        index_url="https://pypi.org/simple",
        extra_index_url="https://download.pytorch.org/whl/cu121",
    )
)

model_volume = modal.Volume.from_name(MODEL_VOLUME_NAME, create_if_missing=True)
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
    for block in re.split(r"\n\s*\n", raw):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        timing = next((line for line in lines if _TIMING_RE.search(line)), "")
        if max_seconds > 0 and timing:
            match = _TIMING_RE.search(timing)
            if match and _clock_seconds(match.group("start")) >= max_seconds:
                break
        for line in lines:
            if line.isdigit() or "-->" in line:
                continue
            parts.append(re.sub(r"<\/?[^>]+>", "", line))
    return " ".join(parts).strip()


def _reference_bytes(path: Path, seconds: float = 10.0) -> bytes:
    if not path.exists():
        raise FileNotFoundError(path)
    with tempfile.TemporaryDirectory(prefix="eianun-cosyvoice-ref-") as tmp:
        target = Path(tmp) / "reference.wav"
        result = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(path),
                "-t",
                str(seconds),
                "-ac",
                "1",
                "-ar",
                "24000",
                str(target),
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg 提取参考音频失败: {result.stderr[-800:]}")
        return target.read_bytes()


@app.cls(
    image=image,
    gpu="A10G",
    timeout=1200,
    scaledown_window=300,
    volumes={MODEL_MOUNT: model_volume},
)
class CosyVoice3:
    @modal.enter()
    def load(self) -> None:
        import os

        sys.path.insert(0, REPO_DIR)
        sys.path.insert(0, f"{REPO_DIR}/third_party/Matcha-TTS")
        from huggingface_hub import snapshot_download
        from cosyvoice.cli.cosyvoice import AutoModel

        model_path = Path(MODEL_DIR)
        # The CosyVoice3-2512 snapshot uses cosyvoice3.yaml as its marker.
        # Checking it avoids re-running the Hugging Face snapshot scan on each
        # new Modal container after the Volume has already been populated.
        if not (model_path / "cosyvoice3.yaml").exists():
            print("下载 Fun-CosyVoice3-0.5B 模型到 Modal Volume...")
            snapshot_download(
                "FunAudioLLM/Fun-CosyVoice3-0.5B-2512",
                local_dir=str(model_path),
            )
        self.model = AutoModel(model_dir=str(model_path), load_trt=False, fp16=False)
        self.sample_rate = 24000

    @modal.method()
    def generate(
        self,
        text: str,
        prompt_text: str,
        reference_audio: bytes,
        speed: float = 1.0,
    ) -> bytes:
        import torchaudio

        with tempfile.NamedTemporaryFile(suffix=".wav") as ref:
            ref.write(reference_audio)
            ref.flush()
            prompt = f"You are a helpful assistant.<|endofprompt|>{prompt_text}"
            chunks = [
                item["tts_speech"]
                for item in self.model.inference_zero_shot(
                    text,
                    prompt,
                    ref.name,
                    stream=False,
                    speed=speed,
                )
            ]
        if not chunks:
            raise RuntimeError("CosyVoice3 没有返回音频")
        audio = __import__("torch").cat(chunks, dim=1)
        buffer = io.BytesIO()
        torchaudio.save(buffer, audio, self.sample_rate, format="wav")
        return buffer.getvalue()


@app.local_entrypoint()
def main(
    reference_audio: str = "../assets/user_assets/voice/reference.wav",
    prompt_text: str = "",
    script_file: str = "outputs/example-project/rewrite/script.srt",
    output: str = "outputs/example-project/voice/narration_cosyvoice3.wav",
    preview_seconds: float = 0.0,
    speed: float = 1.0,
) -> None:
    text = _spoken_text(Path(script_file), max_seconds=preview_seconds)
    if not text:
        raise ValueError("脚本没有可合成的文字")
    if not prompt_text.strip():
        raise ValueError("CosyVoice3 需要提供参考音频对应的 prompt_text")
    reference = _reference_bytes(Path(reference_audio), seconds=10.0)
    audio_bytes = CosyVoice3().generate.remote(
        text,
        prompt_text,
        reference,
        speed=speed,
    )
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(audio_bytes)
    print(f"Modal CosyVoice3 音频已写入: {output_path}")
