--- File: gui.py ---
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Devodant -- Multi-Agent Routing System - Client Main GUI
"""

import os
import sys
import time
import json
import asyncio
import threading
import atexit
import sqlite3

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QDialog, QComboBox, QDialogButtonBox, QGroupBox, QSizePolicy,
    QLabel, QLineEdit, QPushButton, QFrame, QMessageBox, QTextBrowser, QFileDialog, QListWidget, QListWidgetItem, QFormLayout,
    QSlider, QSpacerItem, QScrollArea
)
from PyQt6.QtCore import Qt, QTimer, pyqtSlot, QObject, QThread, pyqtSignal, QSize
from PyQt6.QtGui import QFont, QColor, QPalette, QPainter, QPen, QAction, QKeySequence, QBrush

import mplayer_player
from mplayer_player import get_player, cleanup
from asr_client import AudioRecorder, AudioSender
import tts_controller
from tts_controller import on_open_file, on_read_toggle
from config_manager import ConfigManager
from video_generator import VideoGenDialog
from img_generator import ImgGenDialog
from ocr_generator import OCRGenDialog


_config_mgr = ConfigManager()

# --- Global Config ---
SCROLL_COLOR = "#00d2ff"
ACCENT_COLOR = "#7a5cf5"
DARK_BG = "#0a0f14"
BORDER_COLOR = "#1e293b"
GRID_COLOR = "rgba(0, 210, 255, 0.05)"

# --- Base Components ---
class ScannerFrame(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._scan_offset = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._animate)
        self._timer.start(50)
        self.pusher = MessagePusher(self.add_status_message, on_system_message)
        self.pusher.start()

    def _animate(self):
        self._scan_offset = (self._scan_offset + 2) % 20
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        pen = QPen(QColor(0, 210, 255, 10), 1)
        painter.setPen(pen)
        for y in range(0, self.height(), 3):
            opacity = (y + self._scan_offset) % 20 / 20.0
            if opacity > 0.5:
                pen.setColor(QColor(0, 210, 255, int(opacity * 51)))
                painter.setPen(pen)
                painter.drawLine(0, y, self.width(), y)

class SciFiButton(QPushButton):
    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setFixedHeight(32)
        self.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {SCROLL_COLOR};
                border: 1px solid {SCROLL_COLOR};
                border-radius: 8px;
                padding: 4px 12px;
            }}
            QPushButton:hover {{
                background-color: {SCROLL_COLOR}20;
            }}
        """)

# --- Media Player Components ---
class MediaWidget(QWidget):
    stopped_signal = pyqtSignal(dict)
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(200)
        self.setStyleSheet(f"background-color: {DARK_BG}; border: 1px solid {BORDER_COLOR};")
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        self.info_label = QLabel()
        self.info_label.setFont(QFont("Segoe UI", 11))
        self.info_label.setStyleSheet(f"color: {SCROLL_COLOR}; background: transparent;")
        self.info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.info_label.setText(f"Play Type: Not Playing\nTrack: None")
        layout.addWidget(self.info_label)
        
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(12)
        btn_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self._buttons = {}
        for icon, name in [
            ("⏮", "prev"),
            ("▶", "play_pause"),
            ("⏹", "stop"),
            ("⏭", "next"),
        ]:
            btn = QPushButton(icon)
            btn.setFixedWidth(52)
            btn.setFixedHeight(44)
            btn.setFont(QFont("Segoe UI", 18))
            btn.setObjectName(f"media_{name}")
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: #111;
                    color: {SCROLL_COLOR};
                    border: 1px solid {BORDER_COLOR};
                    border-radius: 22px;
                }}
                QPushButton:hover {{
                    background-color: {SCROLL_COLOR}15;
                }}
            """)
            btn_layout.addWidget(btn)
            self._buttons[name] = btn
            
        layout.addLayout(btn_layout)
        
        progress_row_layout = QHBoxLayout()
        progress_row_layout.setSpacing(7)
        progress_row_layout.setContentsMargins(0, 0, 0, 0)
            
        self._loop_btn = QPushButton("➡️")
        self._loop_btn.setFixedWidth(48)
        self._loop_btn.setFixedHeight(22)
        self._loop_btn.setFont(QFont("Segoe UI", 18))
        self._loop_btn.setObjectName("media_loop")
        self._loop_btn.setFlat(True)
        self._loop_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: #111;
                color: {ACCENT_COLOR};
                #border: 1px solid {ACCENT_COLOR};
                border: none;
                outline: none;
                border-radius: 11px;
                padding: 0;
            }}
            QPushButton:hover {{
                border: none;
                outline: none;
                background-color: {ACCENT_COLOR}20;
            }}
        """)
        self._buttons["loop"] = self._loop_btn
        progress_row_layout.addWidget(self._loop_btn)
        
        self._progress_slider = QSlider(Qt.Orientation.Horizontal)
        self._progress_slider.setFixedWidth(256)
        self._progress_slider.setFixedHeight(10)
        self._progress_slider.setMinimum(0)
        self._progress_slider.setMaximum(1000)
        self._progress_slider.setValue(0)
        self._progress_slider.setEnabled(False)
        self._progress_slider.setStyleSheet(f"""
            QSlider::groove:horizontal {{
                border: 1px solid {BORDER_COLOR};
                background: #111;
                height: 4px;
                border-radius: 2px;
                margin: 8px 0;
            }}
            QSlider::handle:horizontal {{
                background: {ACCENT_COLOR};
                border: 1px solid {ACCENT_COLOR};
                border-radius: 4px;
                width: 10px;
                height: 10px;
                margin: -7px 0;
            }}
            QSlider::sub-page:horizontal {{
                background: {ACCENT_COLOR};
                border-radius: 2px;
            }}
        """)
        
        left_spacer = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        progress_row_layout.addItem(left_spacer)
        progress_row_layout.addWidget(self._progress_slider)

        self._time_label = QLabel("00:00 / 00:00")
        self._time_label.setFont(QFont("Consolas", 10))
        self._time_label.setStyleSheet(f"color: {SCROLL_COLOR}; background: transparent;")
        self._time_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._time_label.setFixedWidth(102)
        self._time_label.setFixedHeight(15)
        progress_row_layout.addWidget(self._time_label, alignment=Qt.AlignmentFlag.AlignRight)

        layout.addLayout(progress_row_layout)

    def get_prev_button(self):
        return self._buttons["prev"]

    def get_play_pause_button(self):
        return self._buttons["play_pause"]

    def get_next_button(self):
        return self._buttons["next"]

    def get_stop_button(self):
        return self._buttons["stop"]

    def get_loop_button(self):
        return self._loop_btn

    def update_progressbar(self, percent: float, total_sec: float):
        if percent == -1:
            self._progress_slider.setValue(0)
            self.update_time_display(0, 0)
            self._progress_slider.setEnabled(False)
            return
        
        if not self._progress_slider.isEnabled():
            self._progress_slider.setEnabled(True)
            
        if 1 >= percent >= 0:
            value = int(round(percent * 1000))
            value = max(0, min(1000, value))
            self._progress_slider.setValue(value)
            self.update_time_display(total_sec*percent, total_sec)
        else:
            value = 0
            total_sec = 0
            self.stopped_signal.emit({"type": "media_eof"})
            self._progress_slider.setValue(0)
            self.update_time_display(0, 0)
            self._progress_slider.setEnabled(False)
            
    def update_time_display(self, current_sec: float, total_sec: float):
        """Format time display: 00:00 / 00:00"""
        def fmt(t):
            m, s = divmod(int(t), 60)
            return f"{m:02d}:{s:02d}"
        
        self._time_label.setText(f"{fmt(current_sec)} / {fmt(total_sec)}")

    def update_track_info(self, media_type: str, title: str):
        """Update play info label (callable from outside)"""
        self.info_label.setText(f"Play Type: {media_type}\nTrack: {title}")


# --- Main Window ---
class ClientWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Devodant -- Multi-Agent Routing System v0.1.0")
        self.setFixedSize(500, 800)
        
        self.setStyleSheet(f"""
            QMainWindow {{
                background-color: {DARK_BG};
                background-image: 
                    linear-gradient(to right, transparent 95%, {GRID_COLOR} 95%),
                    linear-gradient(to bottom, transparent 95%, {GRID_COLOR} 95%);
                font-family: 'Segoe UI', monospace;
            }}
        """)

        central = QWidget(self)
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        title_layout = QVBoxLayout()
        title_layout.setContentsMargins(0, 10, 0, 15)
        title_label = QLabel("Devodant")
        title_label.setFont(QFont("Segoe UI", 20, QFont.Weight.Bold))
        title_label.setStyleSheet(f"color: {SCROLL_COLOR}; background: transparent;")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_layout.addWidget(title_label)

        subtitle_label = QLabel("Devodant -- Multi-Agent Routing System")
        subtitle_label.setFont(QFont("Segoe UI", 12))
        subtitle_label.setStyleSheet(f"color: {ACCENT_COLOR}; background: transparent;")
        subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_layout.addWidget(subtitle_label)
        main_layout.addLayout(title_layout)

        label_frame = QWidget()
        label_frame.setFixedHeight(300)
        label_frame.setStyleSheet(f"border: 2px solid {BORDER_COLOR}; border-radius: 12px; background: #0e141f;")
        label_layout = QVBoxLayout(label_frame)
        label_layout.setContentsMargins(16, 16, 16, 16)
        label_layout.setSpacing(8)

        self.text_browser = QTextBrowser()
        self.text_browser.setFont(QFont("Consolas", 11))
        self.text_browser.setStyleSheet(f"""
            QTextBrowser {{
                background-color: #0a0f14;
                color: #a5b4fc;
                border: 1px solid {ACCENT_COLOR}40;
                border-radius: 6px;
                padding: 8px;
            }}
            QTextBrowser:hover {{
                border-color: {SCROLL_COLOR}60;
            }}
        """)
        self.text_browser.setReadOnly(True)
        self.text_browser.setOpenExternalLinks(True)
        self.text_browser.setPlainText("")
        label_layout.addWidget(self.text_browser)
        main_layout.addWidget(label_frame)

        input_section = QWidget()
        input_section.setFixedHeight(110)
        input_section.setStyleSheet(f"border: 1px solid {BORDER_COLOR};")

        input_layout = QVBoxLayout(input_section)
        input_layout.setContentsMargins(12, 8, 12, 8)
        input_layout.setSpacing(4)

        self.input_field = QLineEdit()
        self.input_field.setFixedWidth(480)
        self.input_field.setFixedHeight(50)
        self.input_field.setFont(QFont("Segoe UI", 11))
        self.input_field.setPlaceholderText("Enter command or message...")
        self.input_field.setStyleSheet(f"""
            QLineEdit {{
                background-color: #0e141f;
                color: #e2e8f0;
                border: 2px solid {ACCENT_COLOR};
                border-radius: 8px;
                padding: 8px 12px;
            }}
            QLineEdit:focus {{
                border-color: {SCROLL_COLOR};
            }}
        """)
        input_layout.addWidget(self.input_field, alignment=Qt.AlignmentFlag.AlignHCenter)  # Center internally

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(25)
        btn_layout.setContentsMargins(0, 0, 0, 0)

        btn_layout.addStretch()

        self.send_btn = SciFiButton("Send")
        self.voice_btn = SciFiButton("Voice")
        self.open_btn = SciFiButton("Open")
        self.read_btn = SciFiButton("Read")
        self.library_btn = SciFiButton("Library")

        for btn in [self.send_btn, self.voice_btn, self.open_btn, self.read_btn, self.library_btn]:
            btn.setFixedWidth(80)
            btn.setFixedHeight(32)
            btn_layout.addWidget(btn)

        btn_layout.addStretch()

        input_layout.addLayout(btn_layout)
        main_layout.addWidget(input_section)
        self.segments = None

        self.media_list = []
        self.media_type = ""
        self._last_played_file = ""
        self.media_widget = MediaWidget()
        main_layout.addWidget(self.media_widget)
        # Loop mode state tracking (0=Sequential, 1=Single, 2=Playlist)
        self._loop_mode = 0
        self._loop_icons = ["➡️", "🔄", "🔄➡️"]
        self._loop_tooltips = ["Sequential", "Single Repeat", "Playlist Repeat"]

        self._enable_keyboard_seek = True
        
        status_section = QWidget()
        status_section.setFixedHeight(72)
        status_section.setStyleSheet(f"border: 1px solid {BORDER_COLOR};")
        status_layout = QHBoxLayout(status_section)
        status_layout.setContentsMargins(8, 4, 8, 4)
        status_layout.setSpacing(8)

        self.status_list = QListWidget()
        self.status_list.setFont(QFont("Consolas", 10))
        self.status_list.setFixedHeight(68)
        self.status_list.setFixedWidth(380)
        self.status_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.status_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)  # Don't force show scrollbar

        self.status_list.setStyleSheet(f"""
            QListWidget {{
                background-color: #0a0f14;
                color: {SCROLL_COLOR};
                border: 1px solid {ACCENT_COLOR}40;
                border-radius: 6px;
                padding: 4px 8px;
                outline: none;
            }}
            QListWidget::item {{
                padding: 2px 4px;
                min-height: 24px;  /* Control row height */
            }}
            QScrollBar:vertical {{
                border: 1px solid {BORDER_COLOR};
                background-color: #0a0f14;
                width: 10px;
                margin: 0px;
            }}
            QScrollBar::handle:vertical {{
                background-color: {SCROLL_COLOR};
                border-radius: 5px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                background: none;
            }}
        """)

        btn_layout_right = QVBoxLayout()
        btn_layout_right.setSpacing(8)
        btn_layout_right.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.settings_btn = SciFiButton("⚙ Features")
        self.close_btn = SciFiButton("× Close")
        self._closing = False
        btn_layout_right.addWidget(self.settings_btn)
        btn_layout_right.addWidget(self.close_btn)

        status_layout.addWidget(self.status_list)
        status_layout.addLayout(btn_layout_right)
        main_layout.addWidget(status_section)

        # Position must not be after this
        mplayer_player.add_status_callback(self._on_mplayer_event)
        self._player = get_player()
        self._player.load_playlist([])
        self.pgbt = None  # Init progress bar thread
        self.pgb_flag = False  # Progress bar enabled flag
        self.pgb_thread_flag = False  # Progress bar thread flag
        self.prb_is_dragging = False  # Dragging progress bar flag
        self.current_pos_percent = 0  # Real-time playback progress (percentage)
        self.seek_time = 0  # Seek time (seconds)

        self.sender = AudioSender()

        # Start TTS streaming long connection
        # After GUI init, call init_streamer and pass callback
        if not hasattr(tts_controller, '_streamer_initialized') or not tts_controller._streamer_initialized:
            tts_controller.init_streamer(status_callback=self.add_status_message)
            self.add_status_message({"type": "MESSAGE", "message": "✅ TTS Service long connection established"})
        else:
            # Already initialized: Ensure callback is updated (edge cases like duplicate window creation)
            if tts_controller.streamer._status_callback != self.add_status_message:
                tts_controller.streamer._status_callback = self.add_status_message
            self.add_status_message({"type": "MESSAGE", "message": "ℹ️ TTS Connection ready (Status sync enabled)"})
            
        # Associate player (for progress sync)
        if self._player:
            self.media_widget._player = self._player
        else:
            self.add_status_message({"type": "MESSAGE", "message": "⚠️ Player not ready, progress bar disabled"})

        # === Signal Connections ===
        self._setup_modules()
        self._setup_connections()
        self.media_widget._progress_slider.sliderMoved.connect(self._on_slider_moved)
        self.media_widget._progress_slider.sliderPressed.connect(self._on_slider_pressed)
        self.media_widget._progress_slider.sliderReleased.connect(self._on_slider_released)
        self.media_widget.stopped_signal.connect(self._on_mplayer_event)
        tts_controller.streamer.text_browser_update.connect(self.update_gui_func)

        atexit.register(cleanup)
        
        self.add_status_message({"type": "MESSAGE", "message": "System initialization complete"})

    def _setup_modules(self):
        # 1. Recorder
        self.recorder = AudioRecorder(
            rate=16000, 
            channels=1, 
            audio_sender=self.sender
        )
        
        # 2. Bind recording end signal (restore button state)
        self.recorder.recording_stopped.connect(self._on_voice_recording_stopped)
        self.recorder.error_occurred.connect(self.add_status_message)

        # 3. Init voice_btn style (store once, for restoration)
        self._original_voice_btn_style = self.voice_btn.styleSheet()

        # 4. Recording state variable
        self._is_recording = False

    def add_status_message(self, payload: dict):
 
        data: Dict[str, Any]
        
        if isinstance(payload, dict):
            data = payload
        elif isinstance(payload, str):
            if payload.strip():
                try:
                    data = json.loads(payload)
                except (json.JSONDecodeError, TypeError):
                    data = {"status": payload}
            else:
                data = {}
        else:
            data = {"status": str(payload) if payload is not None else "unknown"}
            
        player = self._player
        try:
            # tts_streamer branch
            if data.get("type") == "TTS":
                # Media search branch
                if data.get("media_list"):
                    self.media_list = data.get("media_list")
                    self.media_type = data.get('media_type')
                    message = f"[GUI] Will play {len(self.media_list)} tracks."
                    print(message)
                    # First load playlist
                    self._player.load_playlist(self.media_list)

            elif data.get("type") == "ltx_server":
                if hasattr(self, "video_win") and self.video_win is not None:
                    if data.get("text"):
                        self.video_win.update_progress(data.get("text"))
                    elif data.get("filename"):
                        self.video_win.generation_finished(success=True,msg="")
                    return

            elif data.get("type") == "zimage_server":
                if hasattr(self, "img_win") and self.img_win is not None:
                    if data.get("text"):
                        self.img_win.update_progress(data.get("text"))
                    elif data.get("filename"):
                        self.img_win.generation_finished(success=True,msg="")
                    return

            elif data.get("type") == "MESSAGE":
                message = data.get("message")
            
            if message:
                item = QListWidgetItem(f"INFO: [{message}]")
                item.setFont(QFont("Consolas", 10))
                self.status_list.addItem(item)
                self.status_list.scrollToBottom()

        except Exception as e:
            print(e)
            
    @pyqtSlot(str)
    def update_gui_func(self, data: str):
        """
        Actual UI update method, ensures running in main thread.
        """
        if data is None:
            print(f"[update_gui_func] ⚠️ Received data is None!")
            return
        
        data = json.loads(data)

        print(f"[update_gui_func] Preparing to update UI. seg_num={data.get('seg_num')}")
        if data.get("seg_num") != None:
            seg_num = data.get("seg_num")
            if seg_num > 3:
                seg_num_start = seg_num - 3
                seg_num_stop = seg_num + 2
            else:
                seg_num_start = 0
                seg_num_stop = 5
                
            show_text = "\n".join(self.segments[seg_num_start:seg_num_stop])

            self.text_browser.setPlainText(show_text)
            
            def set_scroll_to_percentage(percent: float):
                """
                Set scrollbar to specified percentage position (0% = top, 100% = bottom)
                :param percent: 0.0 ~ 100.0
                """
                scrollbar = self.text_browser.verticalScrollBar()
                # Calculate target value: percentage * (max - min) / 100 + min
                min_val = scrollbar.minimum()
                max_val = scrollbar.maximum()
                target_value = min_val + (percent / 100.0) * (max_val - min_val)
                
                # Ensure target value is within valid range
                target_value = max(min_val, min(max_val, target_value))
                scrollbar.setValue(int(target_value))
                
            if self.text_browser.toPlainText().strip():
                set_scroll_to_percentage(60.0)

    def _setup_connections(self):
        self.send_btn.clicked.connect(self.on_send_clicked)
        self.voice_btn.clicked.connect(self.on_voice_clicked)
        self.open_btn.clicked.connect(self.on_open_clicked)
        self.read_btn.clicked.connect(self.on_read_clicked)
        self.library_btn.clicked.connect(self.on_library_clicked)

        self.media_widget.get_prev_button().clicked.connect(self.on_prev_clicked)
        self.media_widget.get_play_pause_button().clicked.connect(self.on_play_pause_clicked)
        self.media_widget.get_next_button().clicked.connect(self.on_next_clicked)
        self.media_widget.get_stop_button().clicked.connect(self.on_stop_clicked)
        self.media_widget.get_loop_button().clicked.connect(self.on_loop_clicked)
        
        self.settings_btn.clicked.connect(self.on_settings_clicked)
        self.close_btn.clicked.connect(self.on_close_clicked)

        close_action = QAction("Close", self)
        close_action.setShortcut(QKeySequence("Ctrl+Q"))
        close_action.triggered.connect(self.close)
        self.addAction(close_action)

    def start_recording(self):
        self.is_recording = True
        self.record_btn.setStyleSheet(self.recording_style)
        self.record_btn.setText("Stop")
        self.result_label.setText("Recording...")
        self.recorder.start_recording()

    def stop_recording(self):
        self.is_recording = False
        self.record_btn.setStyleSheet(self.recording_style)
        self.record_btn.setText("Processing...")
        self.recorder.stop_recording()

    @pyqtSlot()
    def _on_voice_recording_stopped(self):
        self._is_recording = False
        self.voice_btn.setStyleSheet(self._original_voice_btn_style)
        self.voice_btn.setText("Voice")
        self._disable_input_buttons(False)
        
    @pyqtSlot(dict)
    def on_asr_result(self, result):
        msg = result.get('msg', 'Unknown result')
        self.add_status_message({"type": "MESSAGE", "message": f"✅ ASR Result: {msg[:30]}..."})
        
    @pyqtSlot(str)
    def on_asr_error(self, error):
        msg = error.get('msg', 'Unknown result')
        self.add_status_message({"type": "MESSAGE", "message": f"✅ ASR Error: {msg[:30]}..."})

    @pyqtSlot(str)
    def on_recording_error(self, error):
        self.result_label.setText(f"Recording Error: {error}")
        self.record_btn.setStyleSheet(self.default_style)
        self.record_btn.setText("Record")
        self.is_recording = False


    # ==================== Slots ====================
    @pyqtSlot()
    def on_send_clicked(self):
        """
        Click Send button: Send text
        """
        text = self.input_field.text().strip()
        if not text:
            self.add_status_message({"type": "MESSAGE", "message": "Tip: Input field is empty"})
            return

        self.add_status_message({"type": "MESSAGE", "message": f"Sent message: '{text}'"})
        self.input_field.clear()

        self.sender.send_text(text)
        
    @pyqtSlot()
    def on_voice_clicked(self):
        if not self._is_recording:
            self._start_voice_recording()
        else:
            self._stop_voice_recording()

    def _start_voice_recording(self):
        self._is_recording = True
        self.voice_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: #FF0000;
                color: white;
                border: 1px solid #ff0000;
                border-radius: 8px;
                padding: 4px 12px;
            }}
        """)
        self.voice_btn.setText("Stop")
        self.add_status_message({"type": "MESSAGE", "message": "🎤 Recording..."})

        self._disable_input_buttons(True)

        self.recorder.start_recording()

    def _stop_voice_recording(self):
        self.add_status_message({"type": "MESSAGE", "message": "🎤 Stop recording..."})
        self.recorder.stop_recording()
        self.sender = AudioSender()

        
    @pyqtSlot()
    def on_open_clicked(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select Text File", "", "Text Files (*.txt);;All Files (*)"
        )
        if not file_path:
            return
        
        db = False
        filename_with_ext = os.path.basename(file_path)
        name_without_ext, ext = os.path.splitext(filename_with_ext)
        if name_without_ext.isdigit() and name_without_ext:
            display_name = os.path.basename(os.path.dirname(file_path))
        else:
            display_name = name_without_ext        

        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                raw_content = f.read().strip()
        except Exception as e:
            self.add_status_message({"type": "MESSAGE", "message": f"⚠️ Load failed: {str(e)}"})
            print(f"[OPEN] Error: {e}")
            return

        msg = on_open_file([raw_content], db, md5="")

        self.text_browser.clear()
        self.text_browser.append(raw_content)

        self.add_status_message({"type": "MESSAGE", "message": f"{msg} ({len(raw_content)} chars)"})
        print(f"[OPEN] {msg}")


    @pyqtSlot()
    def on_read_clicked(self):
        input_text = self.input_field.text().strip()
        text_to_read = input_text or self.text_browser.toPlainText().strip()
        
        if not text_to_read:
            self.add_status_message({"type": "MESSAGE", "message": "❌ No text to read (Please input or open file)"})
            return
        
        msg = on_read_toggle(text=text_to_read)
        if msg == "▶ Reading..." or msg == "▶ Resume reading...":
            self.read_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: transparent;
                    color: #90EE90;
                    border: 1px solid #90EE90;
                    border-radius: 8px;
                    padding: 4px 12px;
                }}
                QPushButton:hover {{
                    background-color: #90EE9020;
                }}
            """)
        else:
            self.read_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: transparent;
                    color: #00d2ff;
                    border: 1px solid #00d2ff;
                    border-radius: 8px;
                    padding: 4px 12px;
                }}
                QPushButton:hover {{
                    background-color: #00d2ff20;
                }}
            """)
            
        self.add_status_message({"type": "MESSAGE", "message": msg})

    @pyqtSlot()
    def on_library_clicked(self):
        """Open Library Window (Popup Dialog + Clickable Book Titles)"""
        
        DB_PATH = "books.db"
        try:
            with sqlite3.connect(DB_PATH) as conn:
                cur = conn.execute("""
                    SELECT DISTINCT title, md5 
                    FROM books 
                    ORDER BY title COLLATE NOCASE
                """)
                books = cur.fetchall()
        except sqlite3.Error as e:
            self.add_status_message({"type": "MESSAGE", "message": f"⚠️ Failed to read library: {e}"})
            return
        except Exception as e:
            self.add_status_message({"type": "MESSAGE", "message": f"⚠️ Database exception: {e}"})
            return

        if not books:
            self.add_status_message({"type": "MESSAGE", "message": "📚 Library is empty, please import books first"})
            return

        from PyQt6.QtWidgets import QDialog, QListWidget, QVBoxLayout, QListWidgetItem
        from PyQt6.QtGui import QFont
        from PyQt6.QtCore import Qt

        dialog = QDialog(self)
        dialog.setWindowTitle("📚 Local Library")
        dialog.resize(500, 400)

        layout = QVBoxLayout(dialog)

        list_widget = QListWidget()
        list_widget.setFont(QFont("Consolas", 11))
        list_widget.setStyleSheet(f"""
            QListWidget {{
                background-color: #0a0f14;
                color: {SCROLL_COLOR};
                border: 1px solid {BORDER_COLOR};
                border-radius: 6px;
                padding: 8px;
            }}
            QListWidget::item {{
                padding: 8px;
                min-height: 32px;
            }}
            QListWidget::item:hover {{
                background-color: {SCROLL_COLOR}20;
                border-radius: 4px;
            }}
        """)
        
        list_widget.itemDoubleClicked.connect(dialog.accept)

        for title, md5 in books:
            item = QListWidgetItem(f"📖 {title}")
            item.setData(Qt.ItemDataRole.UserRole, md5)
            item.setFont(QFont("SimSun", 10, QFont.Weight.Bold))
            list_widget.addItem(item)

        layout.addWidget(list_widget)

        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Open | QDialogButtonBox.StandardButton.Cancel)
        btn_box.accepted.connect(dialog.accept)
        btn_box.rejected.connect(dialog.reject)
        layout.addWidget(btn_box)

        db = True
        if dialog.exec() == QDialog.DialogCode.Accepted:
            current = list_widget.currentItem()
            if current:
                md5 = current.data(Qt.ItemDataRole.UserRole)
                if not md5:
                    self.add_status_message({"type": "MESSAGE", "message": "⚠️ Read failed: Book metadata not found"})
                    return
                
                try:
                    with sqlite3.connect(DB_PATH) as conn:
                        cur = conn.execute(
                            "SELECT text,seg_index FROM books WHERE md5 = ? ORDER BY seg_index",
                            (md5,)
                        )
                        data_list = cur.fetchall()
                        self.segments = [data[0] for data in data_list]

                except sqlite3.Error as e:
                    self.add_status_message({"type": "MESSAGE", "message": f"⚠️ Failed to read paragraphs: {e}"})
                    return
                except Exception as e:
                    self.add_status_message({"type": "MESSAGE", "message": f"⚠️ Paragraph concatenation exception: {e}"})
                    return

                if not self.segments:
                    self.add_status_message({"type": "MESSAGE", "message": "⚠️ No valid paragraphs in this book"})
                    return

                msg = on_open_file(data_list, db, md5)

                self.add_status_message({"type": "MESSAGE", "message": f"{msg} (Total {len(self.segments)} paragraphs, Book: {current.text()})"})
            else:
                self.add_status_message({"type": "MESSAGE", "message": "📚 No book selected"})
        else:
            self.add_status_message({"type": "MESSAGE", "message": "📚 Library cancelled"})

    def _disable_input_buttons(self, disable: bool):
        self.input_field.setEnabled(not disable)
        self.send_btn.setEnabled(not disable)
        self.open_btn.setEnabled(not disable)
        self.read_btn.setEnabled(not disable)
        self.library_btn.setEnabled(not disable)

    def on_server_message(self, msg: str):
        self.add_status_message({"type": "MESSAGE", "message": f"💬 Server: {msg[:20]}..."})
        on_system_message(msg)

    @pyqtSlot()
    def on_prev_clicked(self):
        player = self._player
        player.prev_track()

    @pyqtSlot()
    def on_play_pause_clicked(self):
        player = self._player
        btn = self.media_widget.get_play_pause_button()

        if not player or not hasattr(player, 'process') or player.process.poll() is not None:
            self.add_status_message({"type": "MESSAGE", "message": "⚠️ Player not started, please wait for new playlist"})
            return
        
        if not self._player.playlist or self._player.current_index < 0:
            self.add_status_message({"type": "MESSAGE", "message": "⚠️ No tracks"})
            return
        
        if player.is_stopped():
            player.play()
            btn_text = "⏸"
            status = "Playing"
        else:
            if player._is_paused:
                player.play()
            else:
                player.pause()
                
            btn = self.media_widget.get_play_pause_button()
            btn_text = "▶" if btn.text() == "⏸" else "⏸"
            status = "Paused" if btn_text == "▶" else "Playing"

        btn = self.media_widget.get_play_pause_button()
        btn.setText(btn_text)
        self.add_status_message({"type": "MESSAGE", "message": f"Media {status}"})
        print(f"[MEDIA] {status}")
        
    @pyqtSlot()
    def on_next_clicked(self):
        player = self._player
        player.next_track()

    @pyqtSlot()
    def on_stop_clicked(self):
        player = self._player

        if not player or player.process.poll() is not None:
            return
        
        player.stop()

        btn = self.media_widget.get_play_pause_button()
        if btn and btn.text() != "▶":
            btn.setText("▶")
        
    @pyqtSlot()
    def on_loop_clicked(self):
        """Cycle through loop modes (Sequential -> Single -> Playlist -> Sequential)"""
        player = self._player
        if not player:
            self.add_status_message({"type": "MESSAGE", "message": "⚠️ Player not started, please wait for new playlist"})
            return

        new_mode = player.toggle_loop_mode()
        
        btn = self.media_widget.get_loop_button()
        btn.setText(self._loop_icons[new_mode])
        btn.setToolTip(self._loop_tooltips[new_mode])
        
        self._loop_mode = new_mode
        
        mode_names = ["Sequential", "Single Repeat", "Playlist Repeat"]
        self.add_status_message({"type": "MESSAGE", "message": f"🔄 Loop Mode: {mode_names[new_mode]}"})
        print(f"[GUI] Loop Mode Switched → {mode_names[new_mode]}")

    def on_settings_clicked(self):
        config_mgr = ConfigManager()
        SPEAKERS = config_mgr.get_available_speakers()
        CURRENT = config_mgr.get_default_speaker()

        dialog = QDialog(self)
        dialog.setWindowTitle("⚙️ Features")
        dialog.setFixedWidth(600)
        dialog.resize(600, 320)

        full_layout = QVBoxLayout(dialog)
        full_layout.setContentsMargins(18, 18, 18, 18)
        full_layout.setSpacing(14)

        content_layout = QHBoxLayout()
        content_layout.setSpacing(12)

        system_group = QGroupBox("System Features")
        system_group.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold)) # Slightly smaller font
        system_group.setStyleSheet(f"""
            QGroupBox {{
                border: 1px solid {BORDER_COLOR};
                border-radius: 8px;
                margin-top: 8px;
                padding-top: 8px;
                color: {SCROLL_COLOR};
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 8px;
                padding: 0 4px;
            }}
        """)
        
        sys_layout = QVBoxLayout()
        sys_layout.setContentsMargins(8, 8, 8, 8)
        sys_layout.setSpacing(6)

        btn_style = f"""
            QPushButton {{
                background-color: #1e293b;
                color: {SCROLL_COLOR};
                border: 1px solid {BORDER_COLOR};
                border-radius: 4px;
                padding: 6px 8px;
                text-align: left;
                font-size: 11px; /* Slightly smaller font */
            }}
            QPushButton:hover {{
                background-color: {ACCENT_COLOR}20;
                border-color: {ACCENT_COLOR};
            }}
            QPushButton:pressed {{
                background-color: {ACCENT_COLOR};
                color: #fff;
            }}
        """

        btn_txt_img = QPushButton("🖼️ Text/Image to Image")
        btn_txt_img.setStyleSheet(btn_style)
        btn_txt_img.clicked.connect(lambda: self._handle_feature_click("txt_img"))
        
        btn_txt_vid = QPushButton("🎬 Text/Image to Video")
        btn_txt_vid.setStyleSheet(btn_style)
        btn_txt_vid.clicked.connect(lambda: self._handle_feature_click("txt_vid"))

        btn_ocr = QPushButton("📝 PDF to TXT")
        btn_ocr.setStyleSheet(btn_style)
        btn_ocr.clicked.connect(lambda: self._handle_feature_click("pdf_txt"))

        btn_other = QPushButton("📝 Other Features")
        btn_other.setStyleSheet(btn_style + "opacity: 0.5;")
        btn_other.setEnabled(False)

        btn_other1 = QPushButton("📝 Other Features")
        btn_other1.setStyleSheet(btn_style + "opacity: 0.5;")
        btn_other1.setEnabled(False)

        btn_other2 = QPushButton("📝 Other Features")
        btn_other2.setStyleSheet(btn_style + "opacity: 0.5;")
        btn_other2.setEnabled(False)

        sys_layout.addWidget(btn_txt_img)
        sys_layout.addWidget(btn_txt_vid)
        sys_layout.addWidget(btn_ocr)
        sys_layout.addWidget(btn_other)
        sys_layout.addWidget(btn_other1)
        sys_layout.addWidget(btn_other2)
        sys_layout.addStretch()

        system_group.setLayout(sys_layout)
        content_layout.addWidget(system_group, stretch=1)

        tts_group = self._create_setting_group(
            "System Settings",
            [("TTS Speaker", SPEAKERS, CURRENT)],
            SCROLL_COLOR, ACCENT_COLOR, BORDER_COLOR, DARK_BG
        )
        content_layout.addWidget(tts_group, stretch=1)

        tools_group = QGroupBox("Common Tools")
        tools_group.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold)) # Slightly smaller font
        tools_group.setStyleSheet(f"""
            QGroupBox {{
                border: 1px solid {BORDER_COLOR};
                border-radius: 8px;
                margin-top: 8px;
                padding-top: 8px;
                color: {SCROLL_COLOR};
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 8px;
                padding: 0 4px;
            }}
        """)
        
        tools_layout = QVBoxLayout()
        tools_layout.setContentsMargins(8, 8, 8, 8)
        tools_layout.setSpacing(6)

        btn_style = f"""
            QPushButton {{
                background-color: #1e293b;
                color: {SCROLL_COLOR};
                border: 1px solid {BORDER_COLOR};
                border-radius: 4px;
                padding: 6px 8px;
                text-align: left;
                font-size: 11px; /* Slightly smaller font */
            }}
            QPushButton:hover {{
                background-color: {ACCENT_COLOR}20;
                border-color: {ACCENT_COLOR};
            }}
            QPushButton:pressed {{
                background-color: {ACCENT_COLOR};
                color: #fff;
            }}
        """
        btn_tool1 = QPushButton("📝 Tool 1")
        btn_tool1.setStyleSheet(btn_style + "opacity: 0.5;")
        btn_tool1.setEnabled(False)
        
        tools_layout.addWidget(btn_tool1)
        tools_layout.addStretch()

        tools_group.setLayout(tools_layout)
        content_layout.addWidget(tools_group, stretch=1)

        full_layout.addLayout(content_layout)

        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btn_box.accepted.connect(lambda: self._apply_global_settings(dialog))
        btn_box.rejected.connect(dialog.reject)
        for btn in btn_box.buttons():
            btn.setFixedWidth(90)
        btn_box.setStyleSheet(f"""
            QPushButton {{
                background-color: #1e293b;
                color: {SCROLL_COLOR};
                border: 1px solid {BORDER_COLOR};
                border-radius: 6px;
                padding: 6px 12px;
            }}
            QPushButton:hover {{
                background-color: {ACCENT_COLOR}20;
            }}
        """)
        full_layout.addWidget(btn_box, alignment=Qt.AlignmentFlag.AlignRight)

        dialog.exec()

    def _create_setting_group(self, title, items, scroll_color, accent_color, border_color, dark_bg):
        group = QGroupBox(title)
        group.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        group.setStyleSheet(f"""
            QGroupBox {{
                border: 1px solid {border_color};
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 10px;
                color: {scroll_color};
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 6px;
            }}
        """)
        group.setObjectName(title)
        
        group_layout = QVBoxLayout()
        group_layout.setContentsMargins(12, 12, 12, 12)
        group_layout.setSpacing(10)

        combo_style = f"""
            QComboBox {{
                background-color: #0e141f;
                color: {scroll_color};
                border: 1px solid {accent_color};
                border-radius: 6px;
                padding: 4px 8px;
                min-width: 0;     /* ← Prevent default stretching */
                min-height: 28px;
            }}
            QComboBox:hover {{
                border-color: {scroll_color};
            }}
            QComboBox::drop-down {{
                border: none;
                width: 24px;
            }}
            QComboBox::down-arrow {{
                image: none;
                border-left: 4px solid transparent;
                border-right: 4px solid transparent;
                border-top: 6px solid {scroll_color};
                width: 0;
                height: 0;
            }}
            QComboBox QAbstractItemView {{
                background-color: #0a0f14;
                color: #e2e8f0;
                selection-background-color: {scroll_color};
            }}
        """

        for label_text, options_or_default, default in items:
            row_layout = QHBoxLayout()
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(2)
            row_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

            label_widget = QLabel(f"{label_text}:")
            label_widget.setFont(QFont("Segoe UI", 10))
            label_widget.setFixedHeight(20)
            label_widget.setMinimumWidth(60)
            label_widget.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            label_widget.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

            palette = label_widget.palette()
            palette.setColor(label_widget.foregroundRole(), QColor(scroll_color))
            label_widget.setPalette(palette)
            label_widget.setAutoFillBackground(True)

            if isinstance(options_or_default, list):
                combo = QComboBox()
                combo.setProperty("setting_key", label_text)
                combo.addItems(options_or_default)
                combo.setCurrentText(str(default))
                combo.setFont(QFont("Consolas", 10))
                combo.setFixedWidth(90)
                combo.setFixedHeight(20)
                combo.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            else:
                line = QLineEdit()
                line.setText(str(options_or_default))
                line.setFont(QFont("Consolas", 10))
                line.setStyleSheet(combo_style.replace("QComboBox", "QLineEdit"))
                line.setFixedWidth(120)
                line.setFixedHeight(28)
                line.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                combo = line

            row_layout.addWidget(label_widget)
            row_layout.addWidget(combo)

            group_layout.addLayout(row_layout)

        group.setLayout(group_layout)
        return group

    def _apply_global_settings(self, dialog):
        try:
            def find_combo_by_key(group, key):
                for combo in group.findChildren(QComboBox):
                    if combo.property("setting_key") == key:
                        return combo
                return None

            tts_group = dialog.findChild(QGroupBox, "TTS Settings")
            if tts_group:
                combo = find_combo_by_key(tts_group, "Speaker")
                if combo:
                    speaker = combo.currentText()
                    try:
                        _config_mgr.set_speaker(speaker)
                        self.add_status_message({"type": "MESSAGE", "message": f"✅ TTS Speaker updated to: {speaker}"})
                    except ValueError as e:
                        self.add_status_message({"type": "MESSAGE", "message": f"❌ Update failed: {e}"})

            system_group = dialog.findChild(QGroupBox, "System Settings")
            if system_group:
                combo = find_combo_by_key(system_group, "Log Level")
                if combo:
                    log_level = combo.currentText()
                    self.add_status_message({"type": "MESSAGE", "message": f"✅ Log Level set to: {log_level}"})

            other_group = dialog.findChild(QGroupBox, "Other Settings")
            if other_group:
                for key in ["Auto Read", "Cache Duration"]:
                    combo = find_combo_by_key(other_group, key)
                    if combo:
                        self.add_status_message({"type": "MESSAGE", "message": f"✅ {key} set to: {combo.currentText()}"})

            self.add_status_message({"type": "MESSAGE", "message": "✅ All settings saved"})
            dialog.accept()
        except Exception as e:
            QMessageBox.warning(self, "Save Failed", f"Config write exception: {e}", QMessageBox.StandardButton.Ok)

    def _handle_feature_click(self, feature_id):
        """Handle left button click events"""
        if feature_id == "txt_vid":
            self.video_win = VideoGenDialog(self)
            self.video_win.exec()
        elif feature_id == "txt_img":
            self.img_win = ImgGenDialog(self)
            self.img_win.exec()
        elif feature_id == "pdf_txt":
            self.ocr_win = OCRGenDialog(self)
            self.ocr_win.exec()
            
    @pyqtSlot()
    def on_close_clicked(self):
        self._request_close()

    def _request_close(self):
        if self._closing:
            return
        reply = QMessageBox.question(
            self,
            "Confirm Close",
            "Are you sure you want to close?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._do_close()

    def _do_close(self):
        self._closing = True
        self.add_status_message({"type": "MESSAGE", "message": "System closing..."})
        QApplication.processEvents()

        if hasattr(tts_controller, 'streamer') and tts_controller.streamer:
            tts_controller.streamer.stop()

        self._cleanup_asyncio()

        self.close()

    def closeEvent(self, event):
        if self._closing:
            event.accept()
            return
        self._request_close()
        if self._closing:
            event.accept()
        else:
            event.ignore()

    def _cleanup_asyncio(self):
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            print("[GUI] ℹ️ No asyncio loop in current thread, skipping asyncio cleanup (tasks should be cleaned in other threads)")
            return
        
        tasks = [t for t in asyncio.all_tasks(loop) if not t.done()]
        
        if not tasks:
            return

        print(f"[GUI] 🧹 Found {len(tasks)} pending tasks (loop: {loop}), cancelling...")
        
        for task in tasks:
            task.cancel()
            
        try:
            loop.run_until_complete(
                asyncio.wait_for(
                    asyncio.gather(*tasks, return_exceptions=True),
                    timeout=2.0
                )
            )
        except asyncio.TimeoutError:
            print("[GUI] ⚠️ asyncio tasks cancellation timeout, forcing abandon")
            
        remaining = [t for t in asyncio.all_tasks(loop) if not t.done()]
        if remaining:
            print(f"[GUI] ⚠️ Still {len(remaining)} tasks unfinished (loop: {loop})")

    @pyqtSlot(dict)
    def _on_mplayer_event(self, event: dict):
        event_type = event.get("type")
        print(f"[GUI] 🔔 Received mplayer event: {event}")
        
        if event_type == "playback_started":
            print(f"[GUI] Updating progress bar and time display...")
            filename = event["filename"]
            
            self.current_pos_percent = 0

            self.media_widget.get_play_pause_button().setText("⏸")
            self.media_widget.update_track_info(self.media_type, filename)
            self.progressbar_thread()

        elif event_type == "media_eof":
            print(f"[GUI] Track playback ended")
            self.pgb_flag = False
            self._player.current_file_duration = 0
            self.current_pos_percent = 0
            self._handle_mplayer_eof()
            
        elif event_type == "playback_stopped":
            print(f"[GUI] Playback stopped")
            self.pgb_flag = False
            self.pgb_thread_flag = False
            self.current_pos_percent = 0

    def _handle_mplayer_eof(self):
        """Handle playback end: Auto next track (no polling, pure event trigger)"""
        player = self._player
        if not player or not self.media_list:
            return

        loop_mode = player.loop_mode
        
        if loop_mode == 1:
            print("[GUI] 🔁 Single Repeat → Replay current track")
            player.play()
            return
        
        if player.current_index >= len(player.playlist) - 1:
            if loop_mode == 2:
                player.current_index = 0
                print("[GUI] 🔄 Playlist Repeat → Back to first")
            else:
                print("[GUI] ✅ Sequential finished → Stop")
                player.stop()
                self.pgb_flag = False
                self.pgb_thread_flag = False
                self.media_widget.get_play_pause_button().setText("▶")
                self.media_widget.update_track_info(f"Playback Complete", "None")
                return
        else:
            player.current_index += 1

        player.play()

    @pyqtSlot(int)
    def _on_slider_moved(self, value: int):
        if self._player.current_file_duration <= 0:
            return
        slider_max = self.media_widget._progress_slider.maximum()
        pos_sec = value * self._player.current_file_duration / slider_max
        print(f"Current progress bar position: {pos_sec}")
        self.media_widget.update_time_display(pos_sec, self._player.current_file_duration)
                
    @pyqtSlot()
    def _on_slider_pressed(self):
        player = self._player
        if player and not player.is_stopped():
            player._send_cmd("pause")
            self.prb_is_dragging = True

    @pyqtSlot()
    def _on_slider_released(self):
        if self._player.current_file_duration <= 0:
            return
        slider_max = self.media_widget._progress_slider.maximum()
        value = self.media_widget._progress_slider.value()
        self.current_pos_percent = value / slider_max
        self.prb_is_dragging = False
        
    def progressbar_count(self, n, callback):
        print(f"[DEBUG] progressbar_count started with n={n}, _current_duration={self._player.current_file_duration}")
        t = 0
        while n == 0:
            if self.pgb_thread_flag == False:
                callback(-1, 0)
                return
                
            n = self._player.current_file_duration
            
            if n == 0:
                continue
                
            self.pgb_flag = True
            self.current_pos_percent = 0
            self._player.pause_time = 0
            total_pause_time = 0
            start_time = time.time()
            while 1:
                if self.pgb_thread_flag == False:
                    callback(-1, 0)
                    return
                if self.pgb_flag == False:
                    n = 0
                    break
                
                while self._player._is_paused == True:
                    if self.pgb_thread_flag == False:
                        callback(-1, 0)
                        return
                    time.sleep(0.01)

                time.sleep(0.2)
                check_time = time.time()
                if self._player.pause_time != 0:
                    total_pause_time += self._player.pause_time
                    self._player.pause_time = 0
                    
                while self.prb_is_dragging:
                    time.sleep(0.01)
                    
                if t == self.current_pos_percent:
                    t = (check_time - total_pause_time - start_time)/(n)
                else:
                    self.seek_time = (self.current_pos_percent - t) * n
                    print(f"State after dragging progress bar: t={t}, self.current_pos_percent={self.current_pos_percent}, self.seek_time={int(self.seek_time)}")
                    self._player.seek_any(int(self.seek_time))

                    t = self.current_pos_percent
                    start_time = time.time() - self._player.pause_time - self.current_pos_percent * n
                    total_pause_time = 0
                    self._player.pause_time = 0
                    self.seek_time = 0
                self.current_pos_percent = t
                if t > 1:
                    total_pause_time = 0
                    start_time = time.time()
                    n = 0

                callback(t, self._player.current_file_duration)

                time.sleep(0.3)

    def progressbar_thread(self):
        if self.pgbt and self.pgbt.is_alive():
            self.pgb_thread_flag = False
            time.sleep(0)
            self.pgbt.join()
            if self.pgbt.is_alive():
                print("[ERROR] Old thread cleanup failed")
                return
            
        self.pgb_thread_flag = True
        self.pgbt = threading.Thread(target=self.progressbar_count,args=(0, self.media_widget.update_progressbar))
        self.pgbt.daemon = True
        self.pgbt.start()

    def keyPressEvent(self, event):
        if not self.isActiveWindow():
            super().keyPressEvent(event)
            return
        
        if event.key() == Qt.Key.Key_Left:
            player = self._player
            if player and not player.is_stopped():
                player.seek_backward(10)
                self.add_status_message({"type": "MESSAGE", "message": "⏪ Fast Rewind 10s"})
        elif event.key() == Qt.Key.Key_Right:
            player = self._player
            if player and not player.is_stopped():
                player.seek_forward(10)
                self.add_status_message({"type": "MESSAGE", "message": "⏩ Fast Forward 10s"})
        else:
            super().keyPressEvent(event)


if __name__ == "__main__":
   
    app = QApplication(sys.argv)
    
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(DARK_BG))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#e2e8f0"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#0e141f"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#e2e8f0"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#1e293b"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#cbd5e1"))
    app.setPalette(palette)

    window = ClientWindow()
    window.show()
    print("✅ GUI Launch Complete!")
    sys.exit(app.exec())
