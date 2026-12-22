# mplayer_player.py
"""
MPlayer wrapper module (v3.0): Singleton + playlist-driven + single-track playback
- Global singleton: created at GUI startup, cleaned at GUI shutdown
- Playlist: provided externally (e.g., TTS/ASR results), maintained as ordered queue internally
- Fault tolerance: no recovery on crash (restart GUI recommended)
"""

import os
import json
import subprocess
import time
import signal
import threading
import queue
import atexit
from pathlib import Path

from audio_utils import _get_audio_duration


FIFO_PATH = "/tmp/mplayer_fifo"
WELCOME_SOUND = "welcome_sound.wav"

# === Global singleton (maintained only in this module) ===
_player = None
_status_callback = None  # Type: Callable[[dict], None] | None

def add_status_callback(callback):
    """Register status callback with GUI (for playback/stop/error events)"""
    global _status_callback
    _status_callback = callback


class _MediaPlayer:
    """
    Private player class (singleton).
    - Maintains playback queue (ordered list).
    - Supports play/pause/stop/next/prev/seek.
    """
    def __init__(self, playlist: list = None):
        
        self.playlist = playlist or []
        self.current_index = 0
        self.current_file = None
        self.current_file_duration = 0
        self._is_stopped = True
        self._is_paused = False
        self.process = None
        self._fifo_fd = None
        self.loop_mode = 0  # 0=sequential, 1=single-loop, 2=playlist-loop
        self._stdout_thread = None
        self._last_eof_checked = False
        self.pause_time_start = 0
        self.pause_time_stop = 0
        self.pause_time = 0

        # Create FIFO (only once)
        if os.path.exists(FIFO_PATH):
            os.unlink(FIFO_PATH)
        try:
            os.mkfifo(FIFO_PATH)
            print(f"[mplayer] ✅ FIFO created successfully")
        except Exception as e:
            raise RuntimeError(f"FIFO creation failed: {e}")

        # Start mplayer
        self._start_mplayer()

        # Register cleanup
        atexit.register(self.cleanup)

        print(f"[mplayer] ✅ Singleton instance created（playlist={len(self.playlist)} tracks.）")

    def _start_mplayer(self):
        cmd = [
            'mplayer',
            '-slave',
            '-idle',
            '-quiet',
            '-nolirc',
            '-ao', 'pulse',
            '-input', f'file={FIFO_PATH}',
            '-cache', '819200'
        ]

        if not self.playlist:
            if not os.path.exists(WELCOME_SOUND):
                raise FileNotFoundError(f"Welcome sound missing: {WELCOME_SOUND}")
            cmd.append(WELCOME_SOUND)
            self.playlist = [WELCOME_SOUND]
            self.current_index = 0
        else:
            if self.current_index < 0 or self.current_index >= len(self.playlist):
                self.current_index = 0
            cmd.append(self.playlist[self.current_index])

        print(f"[mplayer] Start command: {' '.join(cmd)}")
        self.process = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding='utf-8',
            errors='ignore',
            start_new_session=True,
        )

        # Wait for startup (polling, non-blocking)
        if not self._wait_for_ready(timeout=2.0):
            raise RuntimeError("MPlayer startup timeout")

        print(f"[mplayer] ✅ Process started successfully (PID={self.process.pid})")

    def _wait_for_ready(self, timeout: float = 2.0) -> bool:
        """Non-blocking wait for MPlayer readiness (polling via poll())"""
        start = time.time()
        while time.time() - start < timeout:
            if self.process.poll() is None:
                return True
            time.sleep(0.05)
        return False

    def get_duration(self, file_path):
        duration = float(_get_audio_duration(file_path))
        
        return duration

    def toggle_loop_mode(self):
        """Switch loop mode: 0 → 1 → 2 → 0"""
        self.loop_mode = (self.loop_mode + 1) % 3
        print(f"[mplayer] 🔁 Loop mode switched to: {self.loop_mode}（0=sequential, 1=single-loop, 2=playlist-loop）")
        return self.loop_mode
    
    
    # === Public interface ===
    def load_playlist(self, playlist: list):
        """
        Dynamically load new playlist (called externally, e.g., by TTS/ASR results)
        :param playlist: New playlist (list of absolute paths)
        """
        self.current_index = 0
        self.current_file = None
        self.current_file_duration = 0

        self.playlist = list(playlist)
        if self.playlist:
            print(f"[mplayer] Playlist updated: {len(self.playlist)} 首")
            self.play()
        else:
            print("[mplayer] Playlist cleared")

    def play(self):
        """Start/resume playback (behavior depends on current state)"""
        if not self.playlist or self.current_index < 0:
            print("[mplayer] ⚠️ No track to play")
            return

        if self._is_stopped:
            print("[mplayer] 🔄 Loading current file")
            self._load_current_file()
            self._is_stopped = False
            self._is_paused = False
        elif self._is_paused:
            self._send_cmd("pause")
            self.pause_time_stop = time.time()
            self.pause_time = self.pause_time_stop - self.pause_time_start
            self.pause_time_start = 0
            self.pause_time_stop = 0
            self._is_paused = False
            if _status_callback:
                _status_callback({"type": "playback_resumed"})
        else:
            self._load_current_file()

    def pause(self):
        if not self._is_stopped and not self._is_paused:
            self._send_cmd("pause")
            self.pause_time_start = time.time()
            self._is_paused = True
            if _status_callback:
                _status_callback({"type": "playback_paused"})

    def stop(self):
        if not self._is_stopped:
            self._send_cmd("stop")
            self._is_stopped = True
            self._is_paused = False
            self.current_file_duration = 0
            if _status_callback:
                _status_callback({"type": "playback_stopped"})

    def next_track(self):
        if not self.playlist:
            return
        self.current_index = (self.current_index + 1) % len(self.playlist)
        self._load_current_file()
        if not self._is_stopped:
            self.play()

    def prev_track(self):
        if not self.playlist:
            return
        self.current_index = (self.current_index - 1) % len(self.playlist)
        self._load_current_file()
        if not self._is_stopped:
            self.play()

    def seek_forward(self, sec: int = 10):
        self._send_cmd(f"seek {sec}")

    def seek_backward(self, sec: int = 10):
        self._send_cmd(f"seek -{sec}")

    def seek_any(self, sec: int = 10):
        print(f"[mplayer] Preparing to jump {sec} seconds")
        self._send_cmd(f"seek {sec}")

    def is_stopped(self) -> bool:
        return self._is_stopped

    # === Internal implementation ===
    def _load_current_file(self):
        """Load current track via 'loadfile' command"""
        if not self.playlist or self.current_index < 0:
            return
        
        self.current_file = self.playlist[self.current_index]
        filename = Path(self.current_file).stem
        self.current_file_duration = self.get_duration(self.current_file)
        # Notify GUI immediately after retrieving playback info
        _status_callback({
            "type": "playback_started",
            "filename": filename,
            })

        # Start playback
        self._send_cmd(f'loadfile "{self.current_file}"')
        
        self._is_stopped = False
        self._is_paused = False

    def _send_cmd(self, cmd: str):
        """Send command to FIFO"""
        if self.process is None or self.process.poll() is not None:
            print(f"[mplayer] ❌ Command send failed (process exited): {cmd}")
            return
        try:
            if self._fifo_fd is None:
                self._open_fifo()
            os.write(self._fifo_fd, (cmd + "\n").encode())
        except Exception as e:
            print(f"[mplayer] ❌ Failed to write command: {e}")

    def _open_fifo(self):
        """Open FIFO (only on first use or after disconnection)"""
        if self._fifo_fd is None:
            try:
                self._fifo_fd = os.open(FIFO_PATH, os.O_WRONLY | os.O_NONBLOCK)
            except Exception as e:
                raise RuntimeError(f"FIFO open failed: {e}")

    def cleanup(self):
        if self.process is None:
            return

        try:
            self._send_cmd("quit")
        except:
            pass

        try:
            self.process.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            try:
                pgid = os.getpgid(self.process.pid)
                os.killpg(pgid, signal.SIGKILL)
            except:
                pass

        try:
            if self._fifo_fd is not None:
                os.close(self._fifo_fd)
                self._fifo_fd = None
        except:
            pass

        try:
            if os.path.exists(FIFO_PATH):
                os.unlink(FIFO_PATH)
        except:
            pass

        self.process = None
        print("[mplayer] ✅ Cleaned up")


# === Global interface ===
def get_player(playlist: list = None):
    """
    Get global singleton instance (called by GUI)
    :param playlist: Initial playlist (only effective on first call)
    """
    global _player
    if _player is None:
        _player = _MediaPlayer(playlist)
    return _player

def cleanup():
    """Clean up global instance (called when GUI closes)"""
    global _player
    if _player:
        _player.cleanup()
        _player = None

# Ensure cleanup on exit
atexit.register(cleanup)
