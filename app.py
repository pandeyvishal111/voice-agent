import io
import os
import time
import asyncio
from typing import Optional
from fastapi import FastAPI, UploadFile, File, Form, Query, Response
from fastapi.responses import JSONResponse
from prometheus_client import Gauge, Histogram, generate_latest, CONTENT_TYPE_LATEST
import numpy as np
import soundfile as sf
import torch
import torchaudio
from pynvml import nvmlInit, nvmlDeviceGetHandleByIndex, nvmlDeviceGetMemoryInfo, nvmlDeviceGetUtilizationRates
from fastapi.middleware.cors import CORSMiddleware
# Initialize NVML for GPU metrics
try:
    nvmlInit()
    NVML_AVAILABLE = True
except Exception:
    NVML_AVAILABLE = False

app = FastAPI(title="Ultravox Inference")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# Prometheus metrics
gpu_mem_used = Gauge('gpu_memory_used_bytes', 'GPU memory used in bytes', ['gpu_index'])
gpu_mem_total = Gauge('gpu_memory_total_bytes', 'GPU memory total in bytes', ['gpu_index'])
gpu_util = Gauge('gpu_utilization_percent', 'GPU utilization percent', ['gpu_index'])
inference_latency = Histogram('inference_latency_seconds', 'Inference latency seconds')

MODEL = None
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
TARGET_SAMPLE_RATE = 16000
DEFAULT_SYSTEM_PROMPT = (
    "You are a concise, helpful assistant. Answer in one or two complete sentences. Do not stop mid-sentence."
)

def load_model():
    global MODEL
    if MODEL is not None:
        return MODEL

    model_id = os.getenv("ULTRAVOX_MODEL_ID", "fixie-ai/ultravox-v0_5-llama-3_1-8b")
    if os.getenv("ULTRAVOX_SKIP_MODEL_LOAD", "").lower() in {"1", "true", "yes"}:
        MODEL = {"pipeline": None, "model_id": model_id, "skipped": True}
        return MODEL

    import transformers

    pipeline_kwargs = {
        "model": model_id,
        "trust_remote_code": True,
        "model_kwargs": {
            "torch_dtype": torch.float16 if DEVICE.type == "cuda" else torch.float32,
        },
    }
    if DEVICE.type == "cuda":
        pipeline_kwargs["device_map"] = "auto"

    pipe = transformers.pipeline(**pipeline_kwargs)
    if hasattr(pipe, "model"):
        pipe.model.eval()

    MODEL = {"pipeline": pipe, "model_id": model_id, "skipped": False}
    return MODEL

def _prepare_audio(audio_tensor: torch.Tensor, sample_rate: int) -> np.ndarray:
    audio = audio_tensor.detach().float().cpu()
    if audio.ndim == 2:
        audio = audio.mean(dim=0)
    elif audio.ndim > 2:
        audio = audio.reshape(-1)

    if sample_rate != TARGET_SAMPLE_RATE:
        audio = torchaudio.functional.resample(audio, sample_rate, TARGET_SAMPLE_RATE)

    return audio.contiguous().numpy().astype(np.float32, copy=False)

def _model_accepts_audio(model_id: str) -> bool:
    return "ultravox" in model_id.lower()

def _extract_generated_text(result) -> str:
    """Safely extract text from pipeline result, handling various formats."""
    if result is None:
        return ""

    if isinstance(result, str):
        return result

    if isinstance(result, list) and result:
        # Recursively extract from first item in list
        return _extract_generated_text(result[0])

    if isinstance(result, dict):
        # Try common keys for text output
        for key in ("generated_text", "text", "answer", "content", "response"):
            if key in result:
                val = result[key]
                # Skip if value is a dict (avoid infinite recursion)
                if isinstance(val, dict):
                    continue
                return _extract_generated_text(val)

        # If no recognized key found, try dict_keys method
        if hasattr(result, 'keys'):
            keys_list = list(result.keys())
            if keys_list:
                # Use first key's value
                return _extract_generated_text(result[keys_list[0]])

        # Fallback: try repr instead of str to avoid concatenation issues
        try:
            return repr(result)
        except Exception:
            try:
                return str(type(result))
            except Exception:
                return "[Unknown dict result]"

    # For torch tensors and other types
    try:
        result_str = repr(result)
        # Limit length to avoid huge outputs
        if len(result_str) > 1000:
            result_str = result_str[:1000] + "..."
        return result_str
    except Exception:
        try:
            return str(type(result).__name__)
        except Exception:
            return "[Unknown result type]"

async def run_inference(
    audio_tensor: torch.Tensor,
    sample_rate: int,
    system_prompt: str,
    max_new_tokens: int,
) -> str:
    model_state = load_model()
    pipe = model_state["pipeline"]
    if pipe is None:
        raise RuntimeError("Model loading is disabled by ULTRAVOX_SKIP_MODEL_LOAD.")

    model_id = model_state.get("model_id", "")
    if not _model_accepts_audio(model_id):
        raise RuntimeError(
            f"/s2s requires an audio-capable Ultravox model, but ULTRAVOX_MODEL_ID is {model_id!r}. "
            "Set ULTRAVOX_MODEL_ID=fixie-ai/ultravox-v0_5-llama-3_1-8b or another Ultravox audio model."
        )

    audio = _prepare_audio(audio_tensor, sample_rate)
    turns = [{"role": "system", "content": system_prompt}]
    payload = {"audio": audio, "turns": turns, "sampling_rate": TARGET_SAMPLE_RATE}

    print(f"[DEBUG] Starting inference with max_new_tokens={max_new_tokens}")

    try:
        with torch.inference_mode():
            result = await asyncio.to_thread(pipe, payload, max_new_tokens=max_new_tokens)
    except Exception as e:
        print(f"[DEBUG] Pipeline error: {type(e).__name__}: {e}")
        raise RuntimeError(f"Pipeline inference failed: {type(e).__name__}: {str(e)}")

    print(f"[DEBUG] Pipeline returned type: {type(result).__name__}")
    if isinstance(result, dict):
        print(f"[DEBUG] Result keys: {list(result.keys())}")
    elif isinstance(result, list):
        print(f"[DEBUG] Result list length: {len(result)}, first item type: {type(result[0]).__name__ if result else 'empty'}")

    try:
        text = _extract_generated_text(result)
        print(f"[DEBUG] Extracted text (first 100 chars): {text[:100]}")
        return text
    except Exception as e:
        print(f"[DEBUG] Text extraction error: {type(e).__name__}: {e}")
        # Try a basic conversion without any extraction
        try:
            fallback_text = f"[Result type: {type(result).__name__}]"
            print(f"[DEBUG] Using fallback: {fallback_text}")
            return fallback_text
        except Exception as fallback_e:
            raise RuntimeError(f"Complete failure to extract text: {str(fallback_e)}")

def update_gpu_metrics():
    if not NVML_AVAILABLE:
        return
    try:
        # iterate GPUs
        i = 0
        while True:
            handle = nvmlDeviceGetHandleByIndex(i)
            mem = nvmlDeviceGetMemoryInfo(handle)
            util = nvmlDeviceGetUtilizationRates(handle)
            gpu_mem_used.labels(gpu_index=str(i)).set(mem.used)
            gpu_mem_total.labels(gpu_index=str(i)).set(mem.total)
            gpu_util.labels(gpu_index=str(i)).set(util.gpu)
            i += 1
    except Exception:
        # done or error
        pass

@app.on_event("startup")
async def startup_event():
    load_model()

@app.get("/health")
async def health():
    model_loaded = MODEL is not None and MODEL.get("pipeline") is not None
    return {
        "status": "ok",
        "device": str(DEVICE),
        "model_id": os.getenv("ULTRAVOX_MODEL_ID", "fixie-ai/ultravox-v0_5-llama-3_1-8b"),
        "model_loaded": model_loaded,
        "model_load_skipped": MODEL is not None and MODEL.get("skipped", False),
    }

@app.get("/metrics")
async def metrics():
    update_gpu_metrics()
    data = generate_latest()
    return Response(content=data, media_type=CONTENT_TYPE_LATEST)

@app.post("/s2s")
async def s2s(
    file: UploadFile = File(...),
    system_prompt: Optional[str] = Form(None),
    max_new_tokens: Optional[int] = Form(None),
    system_prompt_query: Optional[str] = Query(None, alias="system_prompt"),
    max_new_tokens_query: Optional[int] = Query(None, alias="max_new_tokens", ge=1, le=1024),
):
    """
    Accepts an uploaded audio file and returns Ultravox's generated text.
    """
    start = time.time()
    # read bytes
    data = await file.read()
    # Try to decode with soundfile (wav/pcm)
    try:
        bio = io.BytesIO(data)
        waveform, sr = sf.read(bio, dtype='float32')
        # waveform shape: (samples, channels) or (samples,)
        if waveform.ndim == 1:
            waveform = np.expand_dims(waveform, 1)
        # convert to torch tensor (channels, samples)
        tensor = torch.from_numpy(waveform.T).to(DEVICE)
    except Exception:
        # fallback: try torchaudio (handles more formats)
        try:
            bio = io.BytesIO(data)
            waveform, sr = torchaudio.load(bio)
            tensor = waveform.to(DEVICE)
        except Exception as e:
            return JSONResponse(status_code=400, content={"error": "Could not decode audio", "detail": str(e)})

    with inference_latency.time():
        try:
            requested_max_tokens = max_new_tokens if max_new_tokens is not None else max_new_tokens_query
            requested_max_tokens = min(1024, max(1, requested_max_tokens or 128))
            generated_text = await run_inference(
                tensor,
                sr,
                system_prompt=system_prompt or system_prompt_query or DEFAULT_SYSTEM_PROMPT,
                max_new_tokens=requested_max_tokens,
            )
        except Exception as e:
            try:
                error_msg = str(e)
            except Exception:
                error_msg = f"[{type(e).__name__}]"

            try:
                error_type = type(e).__name__
            except Exception:
                error_type = "UnknownError"

            return JSONResponse(
                status_code=500,
                content={
                    "error": "Inference failed",
                    "error_type": error_type,
                    "detail": error_msg
                }
            )

    update_gpu_metrics()
    latency = time.time() - start

    headers = {
        "X-Inference-Latency-Seconds": str(latency)
    }
    return JSONResponse(
        content={
            "text": generated_text,
            "sample_rate": sr,
            "latency_seconds": latency,
        },
        headers=headers,
    )
