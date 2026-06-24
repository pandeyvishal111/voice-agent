# 🎤 Voice Assistant - Speech-to-Speech Demo

Complete voice assistant implementations for the Ultravox S2S (Speech-to-Speech) API. Choose between a modern web UI or a command-line interface.

---

## 🚀 Quick Start

### Prerequisites
- Running Ultravox API server on `http://localhost:8000` (or your server URL)
- Python 3.8+ with dependencies from `requirements.txt`

### Option 1: Streaming Web UI (Recommended for demos)

The Docker deployment serves the browser demo from the WebSocket proxy and nginx:

```bash
docker compose up --build
```

Then open:

- HTTPS/TLS path: `https://<your-vm-domain-or-ip>/`
- Direct proxy path for quick testing: `http://<your-vm-ip>:4000/voice-assistant.html`

The browser streams microphone PCM frames over WebSocket to `/ws`. The proxy detects utterance flushes from the browser, wraps the PCM as WAV, uploads it to FastAPI `/s2s` as `multipart/form-data`, sends generated text to the local Piper TTS service, then streams WAV audio back to the browser for playback.

For microphone access from a remote browser, use HTTPS unless you are testing on `localhost`.

**Launch the web interface:**
1. Open the demo URL in your browser
2. Grant microphone permissions when prompted
3. Click **Start** and speak
4. The assistant will process and respond with both text and voice

**Features:**
- 🎙️ Low-latency microphone streaming over WebSocket
- 🛑 Barge-in support: user speech cancels browser TTS and aborts active model requests
- 🔇 Adaptive silence detection with pre-roll so short pauses and first syllables are handled better
- 🎧 Browser echo cancellation, noise suppression, and auto gain control enabled for demo audio
- 🗣️ Local server-side neural TTS/vocoder through Piper; browser TTS is only a fallback
- 📊 Beautiful conversation history display
- 🔊 Automatic text-to-speech response playback
- ⚙️ Configurable API URL, system prompt, and max tokens
- 💬 Clear chat history button
- ⏱️ Latency display

**Important POC note:** the deployed Ultravox model endpoint currently returns generated text, so local speech output is produced by the bundled Piper TTS/vocoder service. This is a true server-side speech-out path for browser latency testing, but it is not the same voice/audio codec as Ultravox hosted speech-to-speech unless those exact hosted audio-generation weights/runtime are available locally.

**Configuration:**
- **API URL**: Change from `http://localhost:8000` to your server
- **System Prompt**: Customize the assistant's behavior
- **Max Tokens**: Adjust response length (1-1024)

---

### Option 2: Command-Line Interface

**Install CLI dependencies:**
```bash
pip install requests sounddevice soundfile pyttsx3
```

**Run the CLI assistant:**
```bash
python voice_assistant_cli.py
```

**With custom settings:**
```bash
python voice_assistant_cli.py \
  --api-url http://your-server:8000 \
  --system-prompt "You are a helpful coding assistant" \
  --max-tokens 256
```

**CLI Features:**
- 🎙️ Automatic silence detection (stops recording when you pause)
- 📝 Real-time recording status with time elapsed
- 🔊 Text-to-speech output using system TTS engine
- 📊 Latency and performance metrics
- 🔄 Multi-turn conversations
- ⌨️ Easy exit with Ctrl+C

**CLI Options:**
```
--api-url URL              API base URL (default: http://localhost:8000)
--system-prompt TEXT       System prompt for the assistant
--max-tokens NUM           Max tokens in response (default: 128)
--sample-rate NUM          Audio sample rate in Hz (default: 16000)
```

---

## 📋 Architecture

### Web Interface (`voice-assistant.html`)
```
User speaks → Browser records → WAV conversion → Upload to API
                                                     ↓
                                            API processes & responds
                                                     ↓
                                    Browser speaks response + displays text
```

**Key Technologies:**
- Web Audio API for recording and resampling
- FormData for multipart file upload
- Web Speech API for text-to-speech
- Fetch API for server communication

### CLI Interface (`voice_assistant_cli.py`)
```
User speaks → sounddevice records → Silence detection → Upload to API
                                                           ↓
                                                  API processes & responds
                                                           ↓
                                          pyttsx3 speaks response + displays text
```

**Key Technologies:**
- `sounddevice`: Low-latency audio I/O
- `soundfile`: WAV file handling
- `pyttsx3`: Offline text-to-speech
- `requests`: HTTP API communication

---

## 🔧 Configuration & Troubleshooting

### Web UI Troubleshooting

**"Microphone permission denied"**
- Check browser permissions for microphone access
- Some browsers require HTTPS for microphone access
- Try a different browser

**"API request failed"**
- Verify API URL is correct (check `http://localhost:8000/health`)
- Ensure the server is running
- Check CORS settings if on a different domain

**"Audio upload fails with 'Could not decode audio'"**
- The WAV conversion may need adjustment
- Try a shorter recording first
- Check server logs for detailed error

### CLI Troubleshooting

**"ModuleNotFoundError: No module named 'sounddevice'"**
```bash
pip install sounddevice soundfile pyttsx3 requests
```

**"No audio devices found"**
- Check your system audio input devices
- On Linux, you may need: `sudo apt install portaudio19-dev`
- Rebuild: `pip install --upgrade --force-reinstall sounddevice`

**"pyttsx3 not available (TTS skipped)"**
- Install: `pip install pyttsx3`
- On macOS/Windows, this is usually bundled
- On Linux, you may need: `sudo apt install espeak libespeak1`

**"Connection refused to API"**
```bash
# Check if API is running:
curl http://localhost:8000/health

# If not, start the FastAPI server:
python app.py
# or: uvicorn app:app --host 0.0.0.0 --port 8000
```

---

## 📊 API Response Format

Both interfaces expect the `/s2s` endpoint to return:

```json
{
  "text": "Assistant's response text",
  "sample_rate": 16000,
  "latency_seconds": 0.523
}
```

Parameters sent to the endpoint:
- `file`: Audio WAV file (multipart upload)
- `system_prompt`: System instruction (query param)
- `max_new_tokens`: Max response tokens (query param, 1-1024)

---

## 🎯 Usage Examples

### Web UI
1. Open `voice-assistant.html` in browser
2. Verify API URL is correct
3. Click **Start Recording**
4. Speak clearly
5. Click **Stop Recording** or wait for silence
6. Assistant responds with text + voice

### CLI
```bash
# Simple usage
python voice_assistant_cli.py

# Custom system prompt
python voice_assistant_cli.py --system-prompt "You are a Python expert"

# Remote API server
python voice_assistant_cli.py --api-url http://20.46.170.186:8080

# Longer responses
python voice_assistant_cli.py --max-tokens 512
```

---

## 📝 Requirements

### Web UI
- Modern browser with:
  - Web Audio API support
  - Web Speech API support (for TTS)
  - Microphone access
  - Fetch API

### CLI
```
requests>=2.28.0
sounddevice>=0.4.5
soundfile>=0.12.0
pyttsx3>=2.90
numpy>=1.20.0
```

Install all:
```bash
pip install requests sounddevice soundfile pyttsx3 numpy
```

---

## 🔐 Security Notes

- Microphone access requires user permission
- Audio is sent to the configured API server
- No local storage of audio files (except temp WAV during processing)
- For production, use HTTPS and authenticate API requests

---

## 💡 Tips & Best Practices

1. **Audio Quality**
   - Speak clearly and at normal volume
   - Reduce background noise
   - Use a microphone close to your mouth

2. **Performance**
   - Longer responses take more time
   - Latency shown includes network + inference
   - Try `--max-tokens 128` for faster responses

3. **Customization**
   - Modify `system_prompt` to change assistant behavior
   - Adjust TTS speed/pitch in CLI (see `voice_assistant_cli.py`)
   - Modify HTML styles in web UI for custom appearance

4. **Debugging**
   - Check browser console (F12) for JavaScript errors
   - Run CLI with verbose output by adding print statements
   - Check API server logs for inference errors

---

## 📄 File Reference

- **`voice-assistant.html`** - Modern web UI with conversation history
- **`voice_assistant_cli.py`** - Command-line interface
- **`app.py`** - FastAPI backend (Ultravox inference server)
- **`requirements.txt`** - Python dependencies

---

## 🤝 Support

For issues with:
- **Web UI**: Check browser console, CORS settings
- **CLI**: Verify audio devices and dependencies
- **API**: Check FastAPI server logs
- **Audio Format**: Ensure 16kHz mono PCM WAV

---

Enjoy your voice assistant! 🎉
