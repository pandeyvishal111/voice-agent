import os
import subprocess
import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field


MODEL_PATH = Path(os.getenv("PIPER_MODEL", "/voices/en_US-lessac-medium.onnx"))
CONFIG_PATH = Path(os.getenv("PIPER_CONFIG", f"{MODEL_PATH}.json"))
PIPER_BIN = os.getenv("PIPER_BIN", "piper")
MAX_TEXT_CHARS = int(os.getenv("TTS_MAX_TEXT_CHARS", "1200"))

app = FastAPI(title="Local Piper TTS")


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1)
    length_scale: float = Field(1.0, ge=0.65, le=1.5)
    noise_scale: float = Field(0.667, ge=0.1, le=1.2)
    noise_w: float = Field(0.8, ge=0.1, le=1.2)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "model": str(MODEL_PATH),
        "model_exists": MODEL_PATH.exists(),
        "config_exists": CONFIG_PATH.exists(),
    }


@app.post("/tts")
async def tts(req: TTSRequest):
    text = " ".join(req.text.strip().split())
    if not text:
        raise HTTPException(status_code=400, detail="Text is empty")
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS]

    if not MODEL_PATH.exists():
        raise HTTPException(status_code=500, detail=f"Piper model not found: {MODEL_PATH}")

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        out_path = Path(tmp.name)

    cmd = [
        PIPER_BIN,
        "--model",
        str(MODEL_PATH),
        "--output_file",
        str(out_path),
        "--length_scale",
        str(req.length_scale),
        "--noise_scale",
        str(req.noise_scale),
        "--noise_w",
        str(req.noise_w),
    ]
    if CONFIG_PATH.exists():
        cmd.extend(["--config", str(CONFIG_PATH)])

    try:
        completed = subprocess.run(
            cmd,
            input=text,
            text=True,
            capture_output=True,
            timeout=45,
            check=False,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "piper failed").strip()
            raise HTTPException(status_code=500, detail=detail[-1000:])

        wav = out_path.read_bytes()
        return Response(content=wav, media_type="audio/wav")
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(status_code=504, detail="TTS timed out") from exc
    finally:
        out_path.unlink(missing_ok=True)

