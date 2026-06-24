const fs = require('fs');
const http = require('http');
const path = require('path');
const { URL } = require('url');
const WebSocket = require('ws');

const S2S_URL = process.env.S2S_URL || 'http://localhost:8000/s2s';
const TTS_URL = process.env.TTS_URL || '';
const PORT = Number(process.env.PORT || 4000);
const MIN_AUDIO_MS = Number(process.env.MIN_AUDIO_MS || 250);
const MAX_AUDIO_SECONDS = Number(process.env.MAX_AUDIO_SECONDS || 25);
const DEFAULT_SYSTEM_PROMPT =
  "You are a concise, helpful voice assistant. Answer naturally in one or two complete sentences. Do not stop mid-sentence.";

function json(ws, payload) {
  if (ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(payload));
  }
}

function wavFromPcm16(chunks, sampleRate) {
  const pcm = Buffer.concat(chunks);
  const header = Buffer.alloc(44);
  const dataLength = pcm.length;
  const byteRate = sampleRate * 2;

  header.write('RIFF', 0);
  header.writeUInt32LE(36 + dataLength, 4);
  header.write('WAVE', 8);
  header.write('fmt ', 12);
  header.writeUInt32LE(16, 16);
  header.writeUInt16LE(1, 20);
  header.writeUInt16LE(1, 22);
  header.writeUInt32LE(sampleRate, 24);
  header.writeUInt32LE(byteRate, 28);
  header.writeUInt16LE(2, 32);
  header.writeUInt16LE(16, 34);
  header.write('data', 36);
  header.writeUInt32LE(dataLength, 40);

  return Buffer.concat([header, pcm]);
}

async function callS2S(wavBuffer, config, signal) {
  if (!globalThis.fetch || !globalThis.FormData || !globalThis.Blob) {
    throw new Error('Node 18+ with global fetch/FormData/Blob is required');
  }

  const endpoint = new URL(S2S_URL);

  const form = new FormData();
  form.append('system_prompt', config.systemPrompt || DEFAULT_SYSTEM_PROMPT);
  form.append('max_new_tokens', String(config.maxNewTokens || 96));
  form.append('file', new Blob([wavBuffer], { type: 'audio/wav' }), 'utterance.wav');

  const started = Date.now();
  const resp = await fetch(endpoint, { method: 'POST', body: form, signal });
  const text = await resp.text();
  const elapsedMs = Date.now() - started;

  if (!resp.ok) {
    throw new Error(`s2s ${resp.status}: ${text.slice(0, 500)}`);
  }

  let payload;
  try {
    payload = JSON.parse(text);
  } catch (err) {
    throw new Error(`s2s returned non-JSON response: ${text.slice(0, 500)}`);
  }

  return { payload, elapsedMs };
}

async function callTTS(text, signal) {
  if (!TTS_URL || !text.trim()) return null;

  const started = Date.now();
  const resp = await fetch(TTS_URL, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ text }),
    signal,
  });

  if (!resp.ok) {
    const detail = await resp.text();
    throw new Error(`tts ${resp.status}: ${detail.slice(0, 500)}`);
  }

  const audio = Buffer.from(await resp.arrayBuffer());
  return { audio, elapsedMs: Date.now() - started };
}

const server = http.createServer((req, res) => {
  if (req.url === '/health') {
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify({ status: 'ok', s2sUrl: S2S_URL, ttsEnabled: Boolean(TTS_URL) }));
    return;
  }

  if (req.url === '/' || req.url === '/voice-assistant.html') {
    const demoPath = path.join(__dirname, 'voice-assistant.html');
    fs.readFile(demoPath, (err, data) => {
      if (err) {
        res.writeHead(404, { 'content-type': 'text/plain' });
        res.end('voice-assistant.html not found\n');
        return;
      }
      res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
      res.end(data);
    });
    return;
  }

  res.writeHead(404, { 'content-type': 'text/plain' });
  res.end('not found\n');
});

const wss = new WebSocket.Server({ server });

wss.on('connection', (ws, req) => {
  const remote = req.socket.remoteAddress;
  let sampleRate = 48000;
  let pcmChunks = [];
  let pcmBytes = 0;
  let utteranceId = 0;
  let queue = Promise.resolve();
  let activeAbort = null;
  let config = {
    systemPrompt: DEFAULT_SYSTEM_PROMPT,
    maxNewTokens: 96,
    ttsMode: 'browser',
  };

  json(ws, {
    type: 'ready',
    minAudioMs: MIN_AUDIO_MS,
    maxAudioSeconds: MAX_AUDIO_SECONDS,
    s2sUrl: S2S_URL,
    ttsEnabled: Boolean(TTS_URL),
  });
  console.log(`client connected ${remote || ''}`);

  ws.on('message', (msg, isBinary) => {
    if (isBinary) {
      const chunk = Buffer.from(msg);
      const maxBytes = sampleRate * 2 * MAX_AUDIO_SECONDS;
      if (pcmBytes + chunk.length > maxBytes) {
        json(ws, { type: 'warning', message: 'Utterance too long; flushing current audio.' });
        queue = queue.then(() => flush('max_duration')).catch((err) => json(ws, { type: 'error', message: err.message }));
      }
      pcmChunks.push(chunk);
      pcmBytes += chunk.length;
      return;
    }

    let event;
    try {
      event = JSON.parse(msg.toString());
    } catch (err) {
      json(ws, { type: 'error', message: 'Invalid JSON control message' });
      return;
    }

    if (event.type === 'config') {
      if (Number.isFinite(event.sampleRate) && event.sampleRate > 0) sampleRate = Math.round(event.sampleRate);
      if (typeof event.systemPrompt === 'string') config.systemPrompt = event.systemPrompt.slice(0, 4000);
      if (Number.isFinite(event.maxNewTokens)) {
        config.maxNewTokens = Math.min(1024, Math.max(1, Math.round(event.maxNewTokens)));
      }
      if (event.ttsMode === 'server' || event.ttsMode === 'browser') config.ttsMode = event.ttsMode;
      json(ws, { type: 'configured', sampleRate, maxNewTokens: config.maxNewTokens, ttsMode: config.ttsMode });
      return;
    }

    if (event.type === 'cancel') {
      pcmChunks = [];
      pcmBytes = 0;
      if (activeAbort) activeAbort.abort();
      json(ws, { type: 'canceled', reason: event.reason || 'client_cancel' });
      return;
    }

    if (event.type === 'flush' || event.type === 'end') {
      queue = queue.then(() => flush(event.type)).catch((err) => {
        if (err.name === 'AbortError') {
          json(ws, { type: 'canceled', reason: 'request_aborted' });
          return;
        }
        json(ws, { type: 'error', message: err.message });
      });
    }
  });

  ws.on('close', () => {
    console.log(`client disconnected ${remote || ''}`);
  });

  async function flush(reason) {
    const durationMs = pcmBytes / 2 / sampleRate * 1000;
    if (durationMs < MIN_AUDIO_MS) {
      pcmChunks = [];
      pcmBytes = 0;
      json(ws, { type: 'skipped', reason: 'too_short', durationMs: Math.round(durationMs) });
      return;
    }

    const currentId = ++utteranceId;
    const chunks = pcmChunks;
    const bytes = pcmBytes;
    pcmChunks = [];
    pcmBytes = 0;

    json(ws, {
      type: 'inference_start',
      utteranceId: currentId,
      reason,
      durationMs: Math.round(bytes / 2 / sampleRate * 1000),
    });

    const wav = wavFromPcm16(chunks, sampleRate);
    activeAbort = new AbortController();
    try {
      const { payload, elapsedMs } = await callS2S(wav, config, activeAbort.signal);
      const text = payload.text || '';
      const useServerTts = Boolean(TTS_URL) && config.ttsMode === 'server';
      console.log(
        `utterance ${currentId}: audio=${Math.round(bytes / 2 / sampleRate * 1000)}ms ` +
        `s2s=${elapsedMs}ms model=${Math.round(Number(payload.latency_seconds || 0) * 1000)}ms ` +
        `tts=${useServerTts ? 'server' : 'browser'}`
      );

      json(ws, {
        type: 'result',
        utteranceId: currentId,
        text,
        sampleRate: payload.sample_rate,
        modelLatencySeconds: payload.latency_seconds,
        roundTripMs: elapsedMs,
        audioMode: useServerTts ? 'server' : 'browser',
      });

      if (useServerTts && text) {
        const tts = await callTTS(text, activeAbort.signal);
        if (tts && ws.readyState === WebSocket.OPEN) {
          console.log(`utterance ${currentId}: server_tts=${tts.elapsedMs}ms bytes=${tts.audio.length}`);
          json(ws, {
            type: 'audio_start',
            utteranceId: currentId,
            latencyMs: tts.elapsedMs,
            bytes: tts.audio.length,
            contentType: 'audio/wav',
          });
          ws.send(tts.audio, { binary: true });
          json(ws, { type: 'audio_done', utteranceId: currentId });
        }
      }
    } catch (err) {
      if (err.name === 'AbortError') throw err;
      if (TTS_URL && err.message.startsWith('tts ')) {
        json(ws, {
          type: 'tts_error',
          utteranceId: currentId,
          message: err.message,
          fallback: 'browser',
        });
        return;
      }
      throw err;
    } finally {
      activeAbort = null;
    }
  }
});

server.listen(PORT, () => {
  console.log(`Speech WebSocket proxy listening on ${PORT}`);
  console.log(`Forwarding utterances to ${S2S_URL}`);
  console.log(TTS_URL ? `Synthesizing responses with ${TTS_URL}` : 'Server TTS disabled; browser TTS fallback will be used');
});
