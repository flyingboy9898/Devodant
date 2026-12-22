import os
import sys
import json
import time
import requests
import subprocess
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QFileDialog,
                             QLineEdit, QTextEdit, QComboBox, QSpinBox, 
                             QProgressBar, QPushButton, QFileDialog, QMessageBox,
                             QGroupBox, QScrollArea, QWidget)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QSize, QTimer
from PyQt6.QtGui import QFont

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
server_url = server_url.rstrip('/')
API_URL = 'http://' + server_url + ':8601/asr-llm-text'
DEFAULT_CLIENT_ID = config_mgr.get_client_id()
MEDIA_TYPE = "video"
GENERATE_TYPE = "ltx_video"

class VideoGeneratorWorker(QThread):
    """Background thread: handles video generation request"""
    
    finished = pyqtSignal(bool, str)

    def __init__(self, params: dict):
        super().__init__()
        self.params = params
        self.is_running = False

    def run(self):
        self.is_running = True
        try:
            payload = {
                "generate_type": GENERATE_TYPE, 
                "prompt": self.params.get("prompt", ""),
                "width": self.params.get("width", 1024),
                "height": self.params.get("height", 1024),
                "num_frames": self.params.get("num_frames", 121),
                "seed": self.params.get("seed", 42),
            }
            form_data = {
                "text": json.dumps(payload),
                "client_id": DEFAULT_CLIENT_ID,
                "media_type": "video"
            }
            # Handle image inputs (if any)
            files = []
            file_handles = []
            if self.params.get("input_image"):
                f = open(self.params['input_image'], 'rb')
                files.append(('input_image', ('input_image.jpg', f, 'image/jpeg')))
                file_handles.append(f)

            if self.params.get("start_frame"):
                f = open(self.params['start_frame'], 'rb')
                files.append(('start_frame', ('start_frame.jpg', f, 'image/jpeg')))
                file_handles.append(f)

            if self.params.get("end_frame"):
                f = open(self.params['end_frame'], 'rb')
                files.append(('end_frame', ('end_frame.jpg', f, 'image/jpeg')))
                file_handles.append(f)
            
            response = requests.post(
                API_URL, 
                data=form_data,
                files=files,
                timeout=5
            )
            
            if not self.is_running:
                self.finished.emit(False, "User terminated generation")
                return

            response.raise_for_status()
            data = response.json()
            
        except requests.exceptions.Timeout:
            self.finished.emit(False, "Request timeout")
        except Exception as e:
            self.finished.emit(False, f"Error: {str(e)}")
        finally:
            for f in file_handles:
                try:
                    f.close()
                except:
                    pass

    def stop(self):
        self.is_running = False
        self.requestInterruption()


class VideoGenDialog(QDialog):
    """Video generation sub-window"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("🎬 Video Generation Console")
        self.setFixedSize(520, 450)
        self.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Dialog)
        self.worker = None
        
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        # 1. Top: Prompt input (main input for text-to-video)
        prompt_label = QLabel("Prompt:")
        prompt_label.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        
        self.prompt_text = QTextEdit()
        self.prompt_text.setPlaceholderText("Describe video content, e.g.: An ancient-style beauty in pink Hanfu standing in a cherry-blossom-filled courtyard...")
        self.prompt_text.setMaximumHeight(80)
        self.prompt_text.setFont(QFont("Consolas", 10))

        # 2. Status label
        self.status_label = QLabel("⏳ Waiting for new task...")
        self.status_label.setStyleSheet("font-size: 10pt; color: #7a5cf5;")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        # 3. Parameter settings area (scrollable due to many items)
        scroll = QScrollArea()
        scroll.setWidgetResizable(False)
        scroll.setMaximumHeight(220)
        
        params_widget = QWidget()
        params_layout = QVBoxLayout(params_widget)
        
        # --- 3.1 General Parameters Group ---
        group_common = QGroupBox("General Parameters (LTX-2)")
        group_layout = QHBoxLayout()
        
        self.seed_spin = QSpinBox()
        self.seed_spin.setRange(0, 999999)
        self.seed_spin.setValue(42)
        self.seed_spin.setFixedWidth(80)
        
        self.width_spin = QSpinBox()
        self.width_spin.setRange(256, 1920)
        self.width_spin.setSingleStep(64)
        self.width_spin.setValue(1024)
        self.width_spin.setFixedWidth(80)

        self.height_spin = QSpinBox()
        self.height_spin.setRange(256, 1920)
        self.height_spin.setSingleStep(64)
        self.height_spin.setValue(1024)
        self.height_spin.setFixedWidth(80)

        self.duration_spin = QSpinBox()
        self.duration_spin.setRange(2, 10)
        self.duration_spin.setValue(5) # 秒
        self.duration_spin.setFixedWidth(80)
        
        group_layout.addWidget(QLabel("Seed:"))
        group_layout.addWidget(self.seed_spin)
        group_layout.addWidget(QLabel("W:"))
        group_layout.addWidget(self.width_spin)
        group_layout.addWidget(QLabel("H:"))
        group_layout.addWidget(self.height_spin)
        group_layout.addWidget(QLabel("Sec:"))
        group_layout.addWidget(self.duration_spin)
        group_common.setLayout(group_layout)

        # --- 3.2 Image Inputs Group (image-to-video / image+text-to-video) ---
        group_images = QGroupBox("Image Inputs (Optional)")
        img_layout = QVBoxLayout()
        
        self.img_path_label = QLabel("Input Image: Not selected")
        self.btn_select_img = QPushButton("Select Image")
        self.btn_select_img.setFixedHeight(24)
        self.btn_select_img.clicked.connect(lambda: self._select_file(self.input_image_path, self.img_path_label))
        
        self.start_frame_label = QLabel("Start Frame: Not selected")
        self.btn_select_start = QPushButton("Select Start Frame")
        self.btn_select_start.setFixedHeight(24)
        self.btn_select_start.clicked.connect(lambda: self._select_file(self.start_frame_path, self.start_frame_label))
        
        self.end_frame_label = QLabel("End Frame: Not selected")
        self.btn_select_end = QPushButton("Select End Frame")
        self.btn_select_end.setFixedHeight(24)
        self.btn_select_end.clicked.connect(lambda: self._select_file(self.end_frame_path, self.end_frame_label))

        img_layout.addWidget(self.btn_select_img)
        img_layout.addWidget(self.img_path_label)
        img_layout.addWidget(self.btn_select_start)
        img_layout.addWidget(self.start_frame_label)
        img_layout.addWidget(self.btn_select_end)
        img_layout.addWidget(self.end_frame_label)
        group_images.setLayout(img_layout)

        # --- 3.3 Advanced Parameters Group ---
        group_advanced = QGroupBox("Advanced Settings")
        adv_layout = QHBoxLayout()
        
        # Compute num_frames logic：
        self.num_frames_spin = QSpinBox()
        self.num_frames_spin.setRange(1, 1440)
        self.num_frames_spin.setValue(121)
        self.num_frames_spin.setFixedWidth(80)
        
        self.guidance_spin = QSpinBox()
        self.guidance_spin.setRange(1, 20)
        self.guidance_spin.setValue(7)
        self.guidance_spin.setFixedWidth(80)

        adv_layout.addWidget(QLabel("Num Frames:"))
        adv_layout.addWidget(self.num_frames_spin)
        adv_layout.addWidget(QLabel("CFG Scale:"))
        adv_layout.addWidget(self.guidance_spin)
        group_advanced.setLayout(adv_layout)

        # Add all groups to scroll area
        params_layout.addWidget(group_common)
        params_layout.addWidget(group_images)
        params_layout.addWidget(group_advanced)
        params_layout.addStretch()
        scroll.setWidget(params_widget)

        # 4. Bottom button area
        btn_layout = QHBoxLayout()
        self.btn_generate = QPushButton("🚀 Generate")
        self.btn_generate.setStyleSheet("background-color: #28a745; color: white; font-weight: bold; padding: 6px; border-radius: 4px;")
        self.btn_generate.clicked.connect(self.start_generation)
        
        self.btn_stop = QPushButton("⏹ Stop")
        self.btn_stop.setStyleSheet("background-color: #dc3545; color: white; font-weight: bold; padding: 6px; border-radius: 4px;")
        self.btn_stop.clicked.connect(self.stop_generation)

        self.btn_playback = QPushButton("🎬 Playback")
        self.btn_playback.setStyleSheet("background-color: #86d0e3; color: white; font-weight: bold; padding: 6px; border-radius: 4px;")
        self.btn_playback.clicked.connect(self.playback_loop)

        self.btn_exit = QPushButton("Exit")
        self.btn_exit.clicked.connect(self.close)

        btn_layout.addWidget(self.btn_generate)
        btn_layout.addWidget(self.btn_stop)
        btn_layout.addWidget(self.btn_playback)
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_exit)

        # Assemble main layout
        layout.addWidget(prompt_label)
        layout.addWidget(self.prompt_text)
        layout.addWidget(self.status_label)
        layout.addWidget(scroll)
        layout.addLayout(btn_layout)
        
    input_image_path = ""
    start_frame_path = ""
    end_frame_path = ""

    def _select_file(self, current_path, label_widget):
        file_path, _ = QFileDialog.getOpenFileName(self, "Select Image", "", "Images (*.png *.jpg *.jpeg *.bmp)")
        if file_path:
            filename = os.path.basename(file_path)
            if label_widget == self.img_path_label:
                self.input_image_path = file_path
                label_widget.setText(f"Selected: {filename}")
            elif label_widget == self.start_frame_label:
                self.start_frame_path = file_path
                label_widget.setText(f"Selected: {filename}")
            elif label_widget == self.end_frame_label:
                self.end_frame_path = file_path
                label_widget.setText(f"Selected: {filename}")

    def start_generation(self):
        prompt = self.prompt_text.toPlainText()
        if not prompt.strip():
            QMessageBox.warning(self, "Hint", "Please enter a prompt.")
            return

        self.btn_generate.setEnabled(False)

        params = {
            "prompt": prompt,
            "width": self.width_spin.value(),
            "height": self.height_spin.value(),
            "seed": self.seed_spin.value(),
            "num_frames": self.num_frames_spin.value(),
            "duration_sec": self.duration_spin.value(),
            "guidance_scale": self.guidance_spin.value(),
            "input_image": self.input_image_path if self.btn_select_img.isEnabled() else None, # 简单判断是否选中过
            "start_frame": self.start_frame_path if self.btn_select_start.isEnabled() else None,
            "end_frame": self.end_frame_path if self.btn_select_end.isEnabled() else None,
        }
        
        self.worker = VideoGeneratorWorker(params)
        
        self.worker.finished.connect(self.generation_finished)
        
        self.worker.start()

    def stop_generation(self):
        if self.worker and self.worker.is_running:
            self.worker.stop()
            self.btn_stop.setEnabled(False)

    def update_progress(self, text: str):
        self.status_label.setText("Generation progress："+text)

    def generation_finished(self, success, msg):
        self.btn_generate.setEnabled(True)
        self.btn_stop.setEnabled(True)
        
        if success:
            print(f"Video generated successfully!\n{msg}")
        else:
            print(f"Generation failed：\n{msg}")

        if "User terminated" in msg:
             self.btn_stop.setEnabled(True)
             
    def playback_loop(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select Video File", "", "Video Files (*.mp4);;All Files (*)"
        )
        if not file_path:
            return
        
        cmd = ['mplayer', '-noconsolecontrols', '-really-quiet', file_path]

        process = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True
        )

