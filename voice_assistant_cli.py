#!/usr/bin/env python3
"""
Voice Assistant CLI - Speech-to-Speech interactive assistant
Records audio, sends to Ultravox API, and reads response aloud.
"""

import argparse
import sys
import json
import time
from pathlib import Path
import requests
import sounddevice as sd
import soundfile as sf
import numpy as np

try:
    import pyttsx3
    HAS_PYTTSX3 = True
except ImportError:
    HAS_PYTTSX3 = False
    print("Note: pyttsx3 not installed. TTS output will be skipped.", file=sys.stderr)
    print("Install with: pip install pyttsx3", file=sys.stderr)


class VoiceAssistant:
    def __init__(self, api_url, system_prompt, max_tokens=128, sample_rate=16000):
        self.api_url = api_url
        self.system_prompt = system_prompt
        self.max_tokens = max_tokens
        self.sample_rate = sample_rate
        self.s2s_endpoint = f"{api_url}/s2s"

        if HAS_PYTTSX3:
            self.tts_engine = pyttsx3.init()
            self.tts_engine.setProperty('rate', 150)
        else:
            self.tts_engine = None

    def record_audio(self, duration=5, threshold_db=-40):
        """Record audio from microphone"""
        print(f"🎙️  Recording for up to {duration} seconds (press Ctrl+C to stop)...")
        print(f"   Listening for silence to auto-stop...\n")

        try:
            audio_data = []
            silence_threshold = 10 ** (threshold_db / 20)
            silence_duration = 0
            silence_timeout = 1.5  # seconds of silence to trigger stop

            def audio_callback(indata, frames, time_info, status):
                nonlocal silence_duration
                if status:
                    print(f"⚠️  Audio status: {status}")

                audio_data.append(indata.copy())

                # Check for silence
                rms = np.sqrt(np.mean(indata ** 2))
                if rms < silence_threshold:
                    silence_duration += frames / self.sample_rate
                else:
                    silence_duration = 0

            # Stream audio
            stream_duration = int(duration * self.sample_rate / 2048) + 1
            with sd.InputStream(channels=1, samplerate=self.sample_rate,
                              blocksize=2048, callback=audio_callback):
                for i in range(stream_duration):
                    sd.sleep(100)
                    if silence_duration >= silence_timeout and audio_data:
                        print(f"   ✓ Silence detected, stopping.\n")
                        break
                    print(f"\r   Recording: {(i * 2048 / self.sample_rate):.1f}s", end='', flush=True)

            if not audio_data:
                raise RuntimeError("No audio captured")

            audio = np.vstack(audio_data).flatten()
            return audio

        except KeyboardInterrupt:
            print("\n   ✓ Recording stopped by user.\n")
            if audio_data:
                audio = np.vstack(audio_data).flatten()
                return audio
            raise

    def send_to_api(self, audio_data):
        """Send audio to S2S endpoint"""
        print("📤 Uploading audio to API...")

        # Save audio to temp file
        temp_audio = Path("/tmp/voice_assistant_temp.wav")
        sf.write(str(temp_audio), audio_data, self.sample_rate)

        try:
            with open(temp_audio, 'rb') as f:
                files = {'file': (temp_audio.name, f, 'audio/wav')}
                params = {
                    'system_prompt': self.system_prompt,
                    'max_new_tokens': self.max_tokens
                }

                resp = requests.post(self.s2s_endpoint, files=files, params=params, timeout=60)
                resp.raise_for_status()
                result = resp.json()
                return result

        finally:
            temp_audio.unlink(missing_ok=True)

    def speak_text(self, text):
        """Text-to-speech output"""
        if not self.tts_engine:
            print(f"\n🤖 Assistant: {text}\n")
            return

        print(f"\n🤖 Assistant: {text}\n")
        print("🔊 Speaking...")
        self.tts_engine.say(text)
        self.tts_engine.runAndWait()

    def run_conversation(self):
        """Run interactive voice conversation"""
        print("=" * 60)
        print("          🎤 Voice Assistant (Ultravox)")
        print("=" * 60)
        print(f"API: {self.api_url}")
        print(f"System Prompt: {self.system_prompt}")
        print(f"Max Tokens: {self.max_tokens}")
        print("-" * 60)
        print("Commands:")
        print("  - Speak naturally, then press Enter or wait for silence")
        print("  - Type 'quit' to exit")
        print("=" * 60 + "\n")

        turn_count = 0
        while True:
            turn_count += 1
            print(f"\n📍 Turn {turn_count}:")

            try:
                # Record
                audio = self.record_audio()

                # Send to API
                result = self.send_to_api(audio)

                # Display and speak response
                self.speak_text(result['text'])
                print(f"⏱️  Latency: {result['latency_seconds']:.2f}s")

            except KeyboardInterrupt:
                print("\n\n👋 Goodbye!")
                break
            except Exception as e:
                print(f"❌ Error: {e}")
                retry = input("Try again? (y/n): ").strip().lower()
                if retry != 'y':
                    break


def main():
    parser = argparse.ArgumentParser(
        description="Voice Assistant - Interactive speech-to-speech conversation"
    )
    parser.add_argument('--api-url', default='http://localhost:8000',
                       help='API base URL (default: http://localhost:8000)')
    parser.add_argument('--system-prompt',
                       default='You are a concise, helpful assistant. Answer the user\'s spoken request.',
                       help='System prompt for the assistant')
    parser.add_argument('--max-tokens', type=int, default=128,
                       help='Max tokens in response (default: 128)')
    parser.add_argument('--sample-rate', type=int, default=16000,
                       help='Audio sample rate in Hz (default: 16000)')

    args = parser.parse_args()

    try:
        assistant = VoiceAssistant(
            api_url=args.api_url,
            system_prompt=args.system_prompt,
            max_tokens=args.max_tokens,
            sample_rate=args.sample_rate
        )
        assistant.run_conversation()
    except requests.exceptions.ConnectionError:
        print(f"❌ Error: Cannot connect to API at {args.api_url}")
        print("   Make sure the FastAPI server is running.")
        sys.exit(1)
    except ImportError as e:
        print(f"❌ Missing dependency: {e}")
        print("   Install dependencies with: pip install -r requirements.txt")
        sys.exit(1)


if __name__ == '__main__':
    main()
