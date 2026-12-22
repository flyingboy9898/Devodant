# tts_controller.py —— TTS control + message interruption + lossless pause/resume (numpy + sounddevice)

import asyncio
import threading
import json
import time
import numpy as np
from typing import Optional
from queue import Queue, Empty
import sounddevice as sd

from book_split import _split_into_paragraphs_by_length
from tts_streamer import TTSStreamer
from cache import load_cache_pos


SAMPLE_RATE = 24000
BLOCKSIZE = 1024

_reader_event = threading.Event()   # Controls playback: set=play, clear=pause
_audio_queue = Queue()              # Queue for numpy.float32 arrays to be played back
_playback_complete_event = threading.Event()  # Marks whether playback has completed
_sd_stream = None                   # sounddevice.OutputStream instance (None or open)
_segments = []                      # List of segmented text after opening a file
_arr_backup = None                  # Backup chunk for resuming from pause
_current_book_md5 = ""
_current_seg_index = 0  # Index of the current paragraph being pushed/plays
_current_segments = []  # Current paragraph contents (not the full segment list)
_should_resume_after_sys = False  # Flag to resume playback after system message
_status_callback = None  # GUI dynamically injected callback
_streamer_initialized = False

streamer = TTSStreamer(audio_queue=_audio_queue)


def on_open_file(text: list[str], db: bool, md5: str):
    """Called by GUI: Write to DB and initialize cache after opening file"""
    global _arr_backup, _reader_event, _segments, streamer, _current_book_md5, _current_seg_index, _current_segments

    if not text:
        return "❌ Empty text, cannot process"

    if _segments:
        _stop_sd_stream()
        # Force clear any leftover partial chunk (played with priority in sounddevice callback)
        if hasattr(_sd_callback, '_remaining'):
            _sd_callback._remaining = None
        # Clear backup storage
        _arr_backup = None
        # If TTS generation is currently running, interrupt it!
        if streamer:
            streamer.reset()

    # Decide whether to enable cache: only when db=True and md5 is valid
    use_cache = db and md5

    # If cache is enabled: load progress
    start_seg = 0
    if use_cache:
        start_seg = load_cache_pos(md5)
        if not isinstance(start_seg, int) or start_seg < 0:
            start_seg = 0

    if db == False:
        # Text from the "Open" button is unsegmented and requires splitting
        _segments = _split_into_paragraphs_by_length(text[0])
    else:
        # Extract paragraphs from tuple list
        _segments = [t[0] for t in text]
    _current_segments = _segments
    
    # Skip already-read segments
    if use_cache and start_seg > 0:
        if start_seg >= len(_current_segments):
            print(f"[OPEN] 📚 Entire book has been read → Restart from beginning")
            start_seg = 0
        else:
            _current_segments = _current_segments[start_seg:]
            print(f"[OPEN] 🔁 Resume from paragraph {start_seg} ({len(_current_segments)} segments remaining)")

    # Update global state (critical step!)
    _current_book_md5 = md5 if use_cache else ""
    _current_seg_index = start_seg

    # Offset back by 2 segments to align with TTS speed (adjustable).
    if start_seg > 2:
        start_seg -= 2
        
    # Update text cache → notify WebSocket
    streamer.feed_text(_current_segments, _current_book_md5, start_seg, text)

    print(f"[OPEN] 📚 Text ready: {len(_segments)} segments.")
    return f"✅ 📚 Text ready: {len(_segments)} segments."

def on_read_toggle(text: str = ""):
    """Called by GUI: Read button click (supports resuming from cache)"""
    global _should_resume_after_sys, _segments, _arr_backup

    if not _segments:
        return "❌ No text to read (please open a file first)"

    # Normal playback mode
    if _reader_event.is_set():
        _pause()
        print("[READ] ⏸️ Paused playback")
        return "⏸ Paused..."
    # Stop/pause state
    else:
        # Resume from paused state
        if _arr_backup is not None:
            _resume()
            print("[READ] ▶️ Resumed playback")
            return "▶ Resumed..."
            
        should_resume_after_sys = False
        threading.Thread(
            target=_play_chunks,
            daemon=True
        ).start()
        return "▶ Playing..."

# === Core audio callback ===
def _sd_callback(outdata, frames, time_info, status):
    """sounddevice output callback: plays numpy arrays (float32) on demand, supports partial chunks"""
    global _arr_backup
    if status:
        print(f"[SD] ⚠️ {status}")

    try:
        # If there's still buffered data (e.g., leftover partial from last chunk)
        if hasattr(_sd_callback, '_remaining') and _sd_callback._remaining is not None:
            remaining = _sd_callback._remaining
            total_samples = len(remaining)
            if frames >= total_samples:
                # Play all remaining samples
                outdata[:total_samples] = remaining.reshape(-1, 1) if remaining.ndim == 1 else remaining
                outdata[total_samples:] = 0
                _sd_callback._remaining = None  # Clear buffer
            else:
                # Partial playback: preserve remainder
                outdata[:] = remaining[:frames].reshape(-1, 1) if remaining.ndim == 1 else remaining[:frames]
                _sd_callback._remaining = remaining[frames:]
            return

        # Normal flow: fetch one full chunk from queue
        arr = streamer._audio_queue.get_nowait()

        if arr is None:
            if hasattr(_sd_callback, '_remaining') and _sd_callback._remaining is not None:
                remaining = _sd_callback._remaining
                total_samples = len(remaining)
                if frames >= total_samples:
                    # Play all remaining samples
                    outdata[:total_samples] = remaining.reshape(-1, 1) if remaining.ndim == 1 else remaining
                    outdata[total_samples:] = 0
                    _sd_callback._remaining = None  # Clear buffer
                    outdata.fill(0)
                    _playback_complete_event.set()
                    return
                else:
                    # Partial playback of leftover → preserve remainder, do NOT signal completion
                    outdata[:frames, :] = remaining[:frames, :]
                    _sd_callback._remaining = remaining[frames:]
                    
            elif _arr_backup != None:
                outdata.fill(0)
                _playback_complete_event.set()
                return
        else:
            try:
                _arr_backup = arr.copy()
            except Empty:
                _arr_backup = None
            
        total_samples = len(arr)
        if frames >= total_samples:
            # Play entire chunk
            outdata[:total_samples] = arr.reshape(-1, 1) if arr.ndim == 1 else arr
            outdata[total_samples:] = 0
        else:
            # Partial playback: preserve remainder
            _sd_callback._remaining = arr[frames:]
            outdata[:] = arr[:frames].reshape(-1, 1) if arr.ndim == 1 else arr[:frames]

    except Empty:
        outdata.fill(0)

def _start_sd_stream():
    """Start the sounddevice stream"""
    global _sd_stream
    
    # If stream exists, close old one first
    if _sd_stream:
        try:
            if _sd_stream.active:
                _sd_stream.stop()
            _sd_stream.close()
            print("[SD] 🔧 Cleaned up residual stream")
        except Exception as e:
            print(f"[SD] 🛑 Cleanup failed: {e}")
        finally:
            _sd_stream = None
    
    try:
        _sd_stream = sd.OutputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype='float32',
            callback=_sd_callback,
            blocksize=BLOCKSIZE
        )
        _sd_stream.start()
        print("[SD] ✅ sounddevice stream started")
        
        _reader_event.set()
        
    except Exception as e:
        print(f"[SD] 🛑 Failed to start: {e}")
        import traceback
        traceback.print_exc()

def _stop_sd_stream():
    """Pause/end: safely stop and close stream (without waiting for playback completion)"""
    global _sd_stream

    if _sd_stream:
        try:
            if _sd_stream.active:
                _sd_stream.stop()
            # Must close()! Otherwise port handle leaks
            _sd_stream.close()
            _reader_event.clear()
            print("[SD] 🛑 sounddevice stream closed (resources released)")
        except Exception as e:
            print(f"[SD] 🛑 Failed to stop/close: {e}")
        finally:
            _sd_stream = None

def _pause():
    """Clear playback queue, preserve backup queue for resume"""
    _stop_sd_stream()

def _resume():
    """Safely restore backup queue to main queue"""
    _start_sd_stream()

def _play_chunks():
    """Playback loop: starts sd stream"""
    global _sd_stream, _arr_backup, _current_book_md5

    try:
        # Reset state
        _stop_sd_stream()
        _playback_complete_event.clear()

        # Start audio output stream
        _start_sd_stream()
        print("[PLAY] ▶️ Playback stream started")

        # Main loop: wait until playback completes
        while not _playback_complete_event.is_set():
            if streamer._reminder_played:
                if _reader_event.is_set():
                    _pause()
                    while streamer._reminder_played:
                        time.sleep(0.5)
                    _resume()
            time.sleep(0.02)

    except Exception as e:
        print(f"[PLAY] 🛑 Playback error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        _stop_sd_stream()
        # If playback ended naturally → clean up global state (for next playback)
        if _playback_complete_event.is_set():
            print("[PLAY] 🚩 Playback completed ✅")
            _playback_complete_event.clear()
            _reader_event.clear()
            _arr_backup = None
            # Prepare for next round
            streamer.feed_text(_segments, _current_book_md5, 0)

def init_streamer(status_callback=None):
    """
    Called by GUI: Initialize streamer and inject status callback
    - Only called once (idempotent)
    - GUI can call at any time (e.g., after window creation)
    """
    global streamer, _status_callback, _streamer_initialized
    
    # Already initialized: only update callback (no need to recreate stream)
    if _streamer_initialized:
        if status_callback and streamer._status_callback != status_callback:
            streamer._status_callback = status_callback
            print("[tts_controller] ✅ Updated status_callback (GUI reconnected after restart)")
        return
    
    # First initialization: if GUI provides callback, inject immediately; else store it for later use by _play_chunks
    _status_callback = status_callback
    streamer = TTSStreamer(audio_queue=_audio_queue, status_callback=status_callback)
    streamer.start()
    _streamer_initialized = True
    print("[tts_controller] ✅ TTS streaming service initialized (GUI callback bound)")

    return streamer
