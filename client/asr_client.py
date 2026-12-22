# asr_client.py
#!/usr/bin/env python3
import sounddevice as sd
import soundfile as sf
import numpy as np
import io
import sys
import threading
import asyncio
import requests
from PyQt6.QtCore import QObject, pyqtSignal, QTimer

from config_manager import ConfigManager, ConfigValidationError

config_mgr = ConfigManager()

try:
    config_mgr.validate_required_keys()
except ConfigValidationError as e:
    print("\n" + "=" * 60)
    print(e)
    print("=" * 60)
    sys.exit(1)

server_url = config_mgr.get_server_url()
client_id = config_mgr.get_client_id()

server_url = server_url.rstrip('/')

ASR_SERVER_URL = 'http://' + server_url + ':8601'


class AudioSender(QObject):
    text_received = pyqtSignal(dict) 
    error_occurred = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        # Use the synchronous client (thread-safe with automatic connection pooling).
        self._client = requests.Session()  

    def send_audio(self, audio_wav_bytes: bytes):
        if not audio_wav_bytes:
            self.error_occurred.emit("⚠️ No audio recordings.")
            return

        def _send_task():
            try:
                files = {
                    "file": ("recording.wav", io.BytesIO(audio_wav_bytes), "audio/wav")
                }
                                
                resp = self._client.post(
                    f"{ASR_SERVER_URL}/asr-llm-text",
                    files=files,
                    data={"context": "", "client_id": client_id},
                    timeout=35.0,
                )
                resp.raise_for_status()
                
                data = resp.json()
                self.text_received.emit({
                    "status": data.get("status"),
                    "msg": data.get("msg", "处理完成"),
                    "feedback": data.get("feedback", data.get("msg"))
                })
            except requests.RequestException as e:
                self.error_occurred.emit(f"❌ Network error: {e}")
            except Exception as e:
                self.error_occurred.emit(f"❌ Send failed: {str(e)}")

        threading.Thread(target=_send_task, daemon=True).start()

    def send_text(self, text: str) -> dict:
        """Send text → Server automatically completes with LLM → TTS"""
        try:
            resp = self._client.post(f"{ASR_SERVER_URL}/asr-llm-text", data={"text": text, "client_id": client_id}, timeout=60)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            return {"status": "error", "msg": str(e)}

    def close(self):
        self._client.close()

class AudioStream(QObject):
    """Audio stream processing object for non-blocking recording"""
    audio_ready = pyqtSignal(bytes)
    error_occurred = pyqtSignal(str)

    def __init__(self, fs=16000, channels=1):
        super().__init__()
        self.fs = fs
        self.channels = channels
        self.recording = False
        self.audio_buffer = []
        self.stream = None
        self.timer = QTimer()
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.on_timeout)

    def start_recording(self):
        if self.recording:
            return
        self.recording = True
        self.audio_buffer = []
        try:
            self.stream = sd.InputStream(
                samplerate=self.fs,
                channels=self.channels,
                callback=self.callback,
                blocksize=512
            )
            self.stream.start()
            self.timer.start(10 * 1000)
            print(f"Start recording. Maximum duration: 10 seconds.")
        except Exception as e:
            self.recording = False
            self.error_occurred.emit(f"Failed to start recording: {str(e)}")

    def stop_recording(self):
        if not self.recording:
            return
        self.recording = False
        self.timer.stop()
        if self.stream:
            self.stream.stop()
            self.stream.close()
            self.stream = None
        print("Stop recording.")

    def on_timeout(self):
        if self.recording:
            print("Auto-stop recording upon reaching the maximum duration")
            self.stop_recording()
            wav_data = self.get_audio_data()
            if wav_data:
                self.audio_ready.emit(wav_data)

    def callback(self, indata, frames, time, status):
        if status:
            print(f"Recording stream status: {status}")
        if self.recording:
            self.audio_buffer.append(indata.copy())

    def get_audio_data(self):
        if not self.audio_buffer:
            return b''
        audio_data = np.concatenate(self.audio_buffer, axis=0)
        audio_int16 = np.int16(audio_data * 32767)
        wav_buffer = io.BytesIO()
        sf.write(wav_buffer, audio_int16, self.fs, format='WAV', subtype='PCM_16')
        wav_data = wav_buffer.getvalue()
        self.audio_buffer = []
        return wav_data

class AudioRecorder(QObject):
    """
    Audio Recording Module: Encapsulates AudioStream and transmits the recording logic
    """
    recording_stopped = pyqtSignal()
    error_occurred = pyqtSignal(str)

    def __init__(self, rate=16000, channels=1, audio_sender=None):
        super().__init__()
        self.rate = rate
        self.channels = channels
        self._stream = AudioStream(fs=rate, channels=channels)
        self.audio_sender = audio_sender

        self._stream.audio_ready.connect(self._on_audio_ready)
        self._stream.error_occurred.connect(self.error_occurred)

    @property
    def is_recording(self):
        return self._stream.recording

    def start_recording(self):
        self._stream.start_recording()

    def stop_recording(self):
        if not self._stream.recording:
            return

        self._stream.stop_recording()

        wav_data = self._stream.get_audio_data()
        if wav_data:
            self._stream.audio_ready.emit(wav_data)
        else:
            self.recording_stopped.emit()
        
    def _on_audio_ready(self, wav_data):
        """Recording completed callback: send message + trigger recording_stopped"""
        if wav_data:
            if self.audio_sender:
                print(f"✅ Recording data is valid ({len(wav_data)} bytes), sending......")
                self.audio_sender.send_audio(wav_data)
            else:
                print("⚠️ Recording data is valid, but sender is not configured; transmission is skipped")
        else:
            print("❌ Audio recording data is empty; skipping transmission.")

        self.recording_stopped.emit()
