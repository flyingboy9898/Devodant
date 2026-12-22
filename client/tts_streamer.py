# tts_streamer.py
import asyncio
import aiohttp
import threading
import websockets
import websockets.exceptions
import subprocess
import requests
import soundfile as sf
import io
import os
import sys
import json
import tempfile
from queue import Queue
import concurrent.futures
from websockets.exceptions import ConnectionClosed
from PyQt6.QtCore import pyqtSignal, QObject
import numpy as np

from config_manager import ConfigManager, ConfigValidationError
import cache
import audio_utils
import mplayer_player
from image_viewer import ImageViewer


config_mgr = ConfigManager()

try:
    config_mgr.validate_required_keys()
except ConfigValidationError as e:
    print("\n" + "=" * 60)
    print(e)
    print("=" * 60)
    sys.exit(1)

server_url = config_mgr.get_server_url()
TTS_DIR = config_mgr.get_tts_dir()
_CLIENT_ID = config_mgr.get_client_id()
pro_sound = config_mgr.get_pro_sound()

server_url = server_url.rstrip('/')

TTS_WS_URL = 'ws://' + server_url + ':8602/tts/stream'
TTS_TK_URL = 'http://' + server_url + ':8602/tts/media-pushed'
TTS_HTTP_URL = 'http://' + server_url + ':8604'

class TTSStreamer(QObject):
    """
    ✅ Persistent WebSocket client：
    - Never actively closes after startup (except when GUI exits)
    - Only listens to external signals
    """
    text_browser_update = pyqtSignal(str)
    
    def __init__(self, audio_queue: Queue, status_callback=None):
        super().__init__()
        self._is_start = True
        self._audio_queue = audio_queue
        self._text_cache: list = []
        self._lock = threading.Lock()
        self._running = False
        self._ws_task = None
        self._ws = None
        self._loop = None
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._reminder_type = None
        self._reminder_source = None
        self._last_reminder_text = None
        self._reminder_played = False
        self._reminders_queue = asyncio.Queue()
        self._reminders_consumer_task = None
        self._last_reminder_duration = 0.0
        self._media_consumer_task = None
        self._media_lock = asyncio.Lock()
        self._media_type = None
        self._send_paragraph = False
        self._text_seg_num = None  # Tuple sequence of original text segments and their segment numbers
        self._current_seg_num = 1
        self._current_md5 = ""
        self.send_seg_num = True  # Flag indicating whether to send segment number to GUI
        self._status_callback = status_callback  # Type：Callable[[str], None]
        
    def add_status_message(self, msg: str):
        """Thread-safe status message delivery to GUI (via callback)"""
        if self._status_callback:
            self._status_callback(msg)
        else:
            print(f"[TTSStreamer] {msg}")

    def _run_loop(self):
        try:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            self._loop.run_until_complete(self._main())
        finally:
            if self._loop and not self._loop.is_closed():
                self._loop.close()

    async def _main(self):
        while self._running:
            try:
                ws = await websockets.connect(
                    TTS_WS_URL,
                    ping_interval=20,
                    ping_timeout=10,
                    close_timeout=5,
                    max_size=2**30,
                    max_queue=128
                )
                self._ws = ws

                print("[TTSStreamer] ✅ Long-lived connection established → listening to text cache continuously")

                # === Authentication phase (critical!) ===
                if _CLIENT_ID:
                    await self._ws.send(json.dumps({
                        "type": "auth",
                        "client_id": _CLIENT_ID
                    }))
                    print(f"[TTSStreamer] ✅ Authentication message sent: client_id = {_CLIENT_ID}")
                    self.add_status_message({"type": "MESSAGE", "message": f"[TTSStreamer] ✅ Authentication message sent: client_id = {_CLIENT_ID}"})
                else:
                    print("[TTSStreamer] ⚠️ client_id not found, skipping authentication (server might reject)")
                    self.add_status_message({"type": "MESSAGE", "message": "[TTSStreamer] ⚠️ client_id not found, skipping authentication (server might reject)"})
                    
                await self._streaming_loop()
            except Exception as e:
                print(f"[TTSStreamer] ⚠️ Connection failed: {e}, reconnecting in 3s")
                self.add_status_message({"type": "MESSAGE", "message": f"[TTSStreamer] ⚠️ Connection failed: {e}, reconnecting in 3s"})
                await asyncio.sleep(3)
            finally:
                # 1️⃣ Clear references first (to prevent subsequent misuse)
                ws_to_close = self._ws
                self._ws = None

                # 2️⃣ Then close (if exists)
                if ws_to_close:
                    try:
                        if not ws_to_close.closed:
                            await ws_to_close.close()
                    except Exception:
                        pass

    async def _streaming_loop(self):
        """Continuous monitoring: text cache → send; receive → queue (with flow control)"""
        text_to_send = None
        while self._running:
            # Check whether to send new text (thread-safe)
            if self._audio_queue.qsize() < 5 and self._send_paragraph == True:
                with self._lock:
                    if self._text_cache:
                        text_to_send = self._text_cache.pop(0)
                        self._send_paragraph = False
                        print(f"[TTSStreamer] 📤 Sending new text...")

                if text_to_send:
                    try:
                        await self._ws.send(json.dumps({
                            "text": text_to_send,
                            "speaker": SPEAKER.value,
                            #"instruct": "Soft voice, steady tone"
                        }))
                        print(f"[TTSStreamer] ✅ Text segment sent")
                        if self._current_seg_num == -1:
                            pass
                        else:
                            self._current_seg_num += 1
                            cache.save_cache_pos(self._current_md5, self._current_seg_num)
                            cache.flush_cache()
                    except Exception as e:
                        print(f"[TTSStreamer] 🛑 Connection closed: {e}")
                        self.add_status_message({"type": "MESSAGE", "message": f"[TTSStreamer] 🛑 Connection closed: {e}"})
                    # Emit update signal for text browser
                    seg_num_return = None
                    if self.send_seg_num and self._current_md5:
                        for t in self._text_seg_num:
                            if t[0] == text_to_send:
                                seg_num_return = t[1]
                                print(f"[tts_streamer] Emitting text update signal. seg_num={seg_num_return}")
                                self.text_browser_update.emit(json.dumps({
                                    "type": "TTS",
                                    "seg_num": seg_num_return,
                                }))
                                break
                        if seg_num_return == None:
                            print(f"[ttss_streamer] ❌ Matching text segment not found. seg_num={seg_num_return}")
                            
                        self.send_seg_num = False
                    elif (not self.send_seg_num) and self._current_md5:
                        self.send_seg_num = True
                        
                    text_to_send = None
                    
            # Receive chunk (with timeout)
            try:
                msg = await asyncio.wait_for(self._ws.recv(), timeout=0.5)
            except (asyncio.TimeoutError, websockets.exceptions.ConnectionClosed):
                continue

            data = json.loads(msg)

            if data["type"] == "audio_chunk":
                idx = data["index"]
                sr = data["sr"]
                duration = data["duration"]

                # Decode → directly use numpy array
                audio_bytes = bytes.fromhex(data["data"])
                audio = np.frombuffer(audio_bytes, dtype=np.float32)

                print(f"[TTS] 🎵 chunk {idx} ({duration:.2f}s) → sr={sr}")

                # Queue numpy array (without wrapping as AudioSegment!)
                self._audio_queue.put(audio)
            else:
                # Required for long text!
                if data["type"] == "done":
                    self._send_paragraph = True
                    
                if data["type"] == "reminder_ready":
                    print(f"[TTSStreamer] 🔔 Reminder ready notification received: '{data['text']}'")
                    self.add_status_message({"type": "MESSAGE", "message": f"[TTSStreamer] 🔔 Reminder ready notification received: '{data['text']}'"})
                    self._reminder_type = data["type"]
                    self._reminder_source = data["source"]
                    self._pending_reminder_file = data.get("filename")
                    self._last_reminder_text = data["text"]
                    self._reminder_played = True

                    # Put filename, as consumer needs it to know which URL to download from
                    await self._reminders_queue.put(self._pending_reminder_file)
                    # Ensure consumer task is running (lazy initialization)
                    if not self._reminders_consumer_task or self._reminders_consumer_task.done():
                        self._reminders_consumer_task = asyncio.create_task(self._reminders_consumer_loop())
                    self.get_last_reminder()
                
                if data["type"] == "media_playlist_ready":
                    print(f"[TTSStreamer] 🔔 Media playlist notification received: '{data['filename']}'")
                    self.add_status_message({"type": "MESSAGE", "message": f"[TTSStreamer] 🔔 Media playlist notification received: '{data['filename']}'"})
                    self._media_type = data.get("media_type")
                    self._pending_media_file = data.get("filename")
                    self._media_consumer_task = asyncio.create_task(self._media_consumer_loop())
                    
                if data["type"] == "ltx_server" or data["type"] == "zimage_server":
                    if data.get("filename"):
                        print(f"[TTSStreamer] 🔔 Generation completion notification received: '{data['filename']}'")
                        self._pending_media_file = data.get("filename")
                        self._media_type = data.get("media_type")
                        self._media_consumer_task = asyncio.create_task(self._video_play_loop())
                        self.add_status_message({"type": data.get("type"), "filename": data.get("filename")})
                    elif data.get("text"):
                        self.add_status_message({"type": data.get("type"), "text": data.get("text")})
                if self._text_cache == [] and self._is_start == False:
                    self._audio_queue.put(None)
                    print(f"[TTS] ✅ All chunks queued successfully")

    # === Asynchronously download and play video ===
    async def _video_play_loop(self):
        async with aiohttp.ClientSession() as session:
            while True:
                try:
                    async with self._media_lock:
                        filename = self._pending_media_file
                        if not filename:
                            await asyncio.sleep(0.1)
                            continue
                        self._pending_media_file = None
                    print(f"[TTSStreamer] 🔔 准备下载媒体文件: {filename}")
                    # Following paths are system default
                    if self._media_type == "img":
                        url = f"{TTS_HTTP_URL}/tts_files/zimage_pics/{filename}"
                    elif self._media_type == "video":
                        url = f"{TTS_HTTP_URL}/tts_files/ltx_videos/{filename}"
                    tmp_path = f"/tmp/{filename}"
                    
                    try:
                        if os.path.exists(tmp_path):
                            os.remove(tmp_path)
                        # Asynchronous download
                        async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                            resp.raise_for_status()
                            with open(tmp_path,'wb') as f:
                                # Enable automatic decompression
                                async for chunk in resp.content.iter_chunked(8192):
                                    f.write(chunk)
                                print(f"Media file download completed: {tmp_path}")
                                self.add_status_message({"type": "MESSAGE", "message": f"Media file download completed: {tmp_path}"})
                                
                        # Playback (run in background)
                        if self._media_type == "img":
                            cmd = (["xdg-open", tmp_path])
                        elif self._media_type == "video":
                            cmd = (['mplayer', '-noconsolecontrols', '-really-quiet', tmp_path])

                        process = await asyncio.create_subprocess_exec(
                            *cmd,
                            stdout=asyncio.subprocess.DEVNULL,
                            stderr=asyncio.subprocess.DEVNULL
                        )
                        # Cleanup server-side file
                        if self._media_type == "img":
                            clean_url = f"{TTS_DIR}tts_files/zimage_pics/{filename}"
                        elif self._media_type == "video":
                            clean_url = f"{TTS_DIR}tts_files/ltx_videos/{filename}"
                        resp = self.send_clean_tts_file(clean_url)
                        
                    except Exception as e:
                        print(f"[TTSStreamer] ❌ Download failed: {e}")
                        self.add_status_message({"type": "MESSAGE", "message": f"❌ Download failed: {e}"})

                except asyncio.CancelledError:
                    break
                except Exception as e:
                    print(f"[TTSStreamer] Unhandled exception: {e}")
                    await asyncio.sleep(1)
    

    # === Asynchronously download and play media playlist files ===
    async def _media_consumer_loop(self):
        async with aiohttp.ClientSession() as session:
            while True:
                try:
                    async with self._media_lock:
                        filename = self._pending_media_file
                        if not filename:
                            await asyncio.sleep(0.1)
                            continue
                        self._pending_media_file = None
                    print(f"[TTSStreamer] 🔔 Preparing to download playlist: {filename}")
                    url = f"{TTS_HTTP_URL}/tts_files/{filename}"
                    tmp_path = "/tmp/playlist.txt"
                    
                    try:
                        if os.path.exists(tmp_path):
                            os.remove(tmp_path)

                        async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                            resp.raise_for_status()
                            with open(tmp_path,'wb') as f:

                                async for chunk in resp.content.iter_chunked(8192):
                                    f.write(chunk)
                                print(f"Playlist download completed: {tmp_path}")
                                self.add_status_message({"type": "MESSAGE", "message": f"Playlist download completed: {tmp_path}"})

                        try:
                            with open(tmp_path, "r", encoding="utf-8") as f:
                                media_list = [line.strip() for line in f if line.strip()]
                            if self._media_type == "music":
                                self.add_status_message({
                                    "type": "TTS",
                                    "media_type": self._media_type,
                                    "media_list": media_list
                                })
                                status = "🎵 Playback taken over by GUI control layer"
                                self.add_status_message({"type": "MESSAGE", "message": status})
                                
                            elif self._media_type in ["movie", "tvshow", "variety", "other"]:
                                cmd = ['mplayer', '-noconsolecontrols', '-really-quiet'] + media_list

                                process = await asyncio.create_subprocess_exec(
                                    cmd,
                                    stdout=asyncio.subprocess.DEVNULL,
                                    stderr=asyncio.subprocess.DEVNULL
                                )
                                
                            elif self._media_type == "book":
                                cmd = ['xdg-open'] + media_list
                                process = subprocess.run(
                                    cmd,
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL,
                                    check=True
                                )
                            
                            elif self._media_type == "photo":
                                with open(tmp_path, "r") as f:
                                    image_files = [line.strip() for line in f if line.strip()]
                                try:
                                    viewer = ImageViewer(image_files)
                                    #viewer.run()
                                except Exception as e:
                                    print(f"Initialization failed：{e}")

                            resp = self.send_clean_tts_file(f"tts_files/{filename}")
                            
                        except Exception as e:
                            self.add_status_message({"type": "MESSAGE", "message": f"❌ Playback failed: {e}"})

                    except Exception as e:
                        print(f"[TTSStreamer] ❌ Download failed: {e}")
                        self.add_status_message({"type": "MESSAGE", "message": f"❌ Download failed: {e}"})

                except asyncio.CancelledError:
                    break
                except Exception as e:
                    print(f"[TTSStreamer] Unhandled exception: {e}")
                    await asyncio.sleep(1)


    # === Asynchronously download and play reminder audio ===
    async def _reminders_consumer_loop(self):
        while True:
            try:
                filename = await self._reminders_queue.get()
                print(f"[TTSStreamer] 🔔 Processing reminder: {filename}")
                
                url = f"{TTS_HTTP_URL}/tts_files/{filename}"
                success = False
                
                for attempt in range(3):
                    try:
                        resp = requests.get(url, timeout=10)
                        resp.raise_for_status()
                        audio, sr = sf.read(io.BytesIO(resp.content), dtype='float32')
                        
                        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tmp_f:
                            tmp_path = tmp_f.name
                            sf.write(tmp_path, audio, sr)
                        
                        duration = await self._get_audio_duration(tmp_path)

                        # Save duration for external pausing use
                        self._last_reminder_duration = duration
                        
                        if self._reminder_source == "reminders":
                            cmd = (
                                ['mplayer', '-noconsolecontrols', '-really-quiet', pro_sound, tmp_path]
                            )
                        else:
                            cmd = (
                                ['mplayer', '-noconsolecontrols', '-really-quiet', tmp_path]
                            )
                        process = await asyncio.create_subprocess_exec(
                            *cmd,
                            stdout=asyncio.subprocess.DEVNULL,
                            stderr=asyncio.subprocess.DEVNULL
                        )
                        
                        # Wait for playback to finish (non-blocking)
                        # Must wait since we need to delete the file afterward
                        await process.wait()
                        self._reminder_played = False
                        
                        # Cleanup server-side file
                        resp = self.send_clean_tts_file(f"tts_files/{filename}")
                        # Cleanup local file
                        os.unlink(tmp_path)
                        self._pending_reminder_file = None
                        success = True
                        break
                    except Exception as e:
                        print(f"[TTSStreamer] ❌ Failed: {e}")
                        if 'tmp_path' in locals() and os.path.exists(tmp_path):
                            os.unlink(tmp_path)
                        if attempt < 2: await asyncio.sleep(0.5)
                
                if not success:
                    print("[TTSStreamer] 🚫 Reminder playback failed")
                    self.add_status_message({"type": "MESSAGE", "message": "[TTSStreamer] 🚫 Reminder playback failed"})

            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"[TTSStreamer] Exception: {e}")
                await asyncio.sleep(1)
                
            # Sleep only when no task (to avoid busy waiting)
            await asyncio.sleep(0.01)

    async def _get_audio_duration(self, filepath: str) -> float:
        """Get audio duration (seconds)"""
        loop = asyncio.get_running_loop()
        duration = await loop.run_in_executor(None, audio_utils._get_audio_duration, filepath)
        return duration

    def send_clean_tts_file(self, url: str) -> dict:
        """
        Cleanup media files associated with server-side TTS tasks.
        """
        payload = {
            "source": "client",
            "task_type": "clean_file",
            "file_path": url,
            "media_type": "",
            "client_id": _CLIENT_ID,
            "text": ""
        }
        
        resp = requests.post(
            TTS_TK_URL,
            json=payload,
            timeout=2
        )
        
        return resp

    async def _cancel_streaming(self):
        """Send cancel command (only if _ws exists and is not closed)"""
        if not self._ws:
            print("[TTSStreamer] ⚠️ ws is invalid, skipping cancel")
            return

        try:
            await self._ws.send(json.dumps({"type": "cancel"}))
            print("[TTSStreamer] 🛑 Cancel command sent → server will interrupt current generation")
        except ConnectionClosed:
            print("[TTSStreamer] ⚠️ ws already disconnected (cancel failed)")
            return
        except Exception as e:
            print(f"[TTSStreamer] ⚠️ Exception sending cancel: {e}")
            return

        self._send_paragraph = False


    # === Public interfaces ===
    def start(self):
        """Start the persistent connection handler"""
        if not self._running:
            self._running = True
            self._thread.start()
            print("[TTSStreamer] 🚀 Persistent connection handler started")
        else:
            print("[TTSStreamer] Already running, skipping start")

    def stop(self):
        self._running = False
        consumer_task = getattr(self, '_reminders_consumer_task', None)  # ✅ 安全获取
        if consumer_task is not None and not consumer_task.done():
            print("[TTSStreamer] 🔁 Cancelling reminder consumer task...")
            if consumer_task:
                consumer_task.cancel()
                
        self.cancel(block=True)
        
        ws_task = None
        if self._ws:
            close_task = asyncio.run_coroutine_threadsafe(self._ws.close(), self._loop)
            try:
                close_task.result(timeout=1.0)
            except (asyncio.TimeoutError, concurrent.futures.TimeoutError):
                print("[TTSStreamer] ⚠️ WebSocket close timed out, forcefully terminating thread")
            except websockets.exceptions.ConnectionClosed:
                print("[TTSStreamer] ℹ️ WebSocket already closed")
            except Exception as e:
                print(f"[TTSStreamer] ⚠️ WebSocket close failed: {e}")        
        print("[TTSStreamer] 🛑 Persistent connection handler closed")

    def reset(self):
        """Global reset: clear cache + clear audio queue + interrupt stream"""
        self.cancel(block=True)
        
        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
            except Empty:
                break

        self._last_reminder_text = None
        self._reminder_played = False
        self._last_reminder_duration = 0.0
        
        print("[TTSStreamer] 🔁 reset() completed")


    def feed_text(self, segments: list, md5: str, seg_num: int, text_seg_num: list):
        """GUI calls: add segments to be spoken (thread-safe)"""
        with self._lock:
            self._text_cache = segments
            if md5 == "":
                self._current_seg_num = -1
            else:
                self._current_md5 = md5
                self._current_seg_num = seg_num
            
            self._text_seg_num = text_seg_num
            
            self._is_start = False
            self._send_paragraph = True
            self.send_seg_num = True
            print(f"[TTSStreamer] 📥 Added {len(segments)} text segments to cache")

    def cancel(self, block: bool = True):
        """block=True → wait for server response (used when opening new file)
           block=False → non-blocking (used on exit)
        """
        if not self._loop or not self._loop.is_running():
            return

        coro = self._cancel_streaming()
        if not block:
            asyncio.run_coroutine_threadsafe(coro, self._loop)
        else:
            try:
                asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout=0.5)
            except (asyncio.TimeoutError, concurrent.futures.TimeoutError):
                print("[TTSStreamer] ⚠️ cancel wait timed out → connection likely broken")
            except Exception as e:
                print(f"[TTSStreamer] ⚠️ cancel exception: {e}")

    def get_last_reminder(self) -> str | None:
        """Query latest reminder content by GUI"""
        with self._lock:
            return self._last_reminder_text

# ==================== Dynamic Speaker Support ====================
class _SpeakerHolder:
    """Encapsulate dynamic SPEAKER reading logic (zero-intrusion backward compatibility)"""
    def __init__(self):
        self._value = config_mgr.get_default_speaker()
        self._lock = threading.Lock()
        # Register callback: automatically sync when GUI modifies speaker
        config_mgr.register_speaker_callback(self._on_speaker_changed)

    def _on_speaker_changed(self, new_speaker: str):
        with self._lock:
            self._value = new_speaker
            print(f"[TTS] Speaker updated to: {new_speaker}")

    @property
    def value(self) -> str:
        with self._lock:
            return self._value

    def __str__(self):
        with self._lock:
            return self._value

    def __repr__(self):
        return f"'{self._value}'"

    def __eq__(self, other):
        return str(self) == str(other)

SPEAKER = _SpeakerHolder()
