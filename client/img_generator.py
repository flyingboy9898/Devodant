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
API_URL = 'http://' + server_url + ':8606/img_generate'
DEFAULT_CLIENT_ID = config_mgr.get_client_id()
MEDIA_TYPE = "img"
GENERATE_TYPE = "zimage_img"


class ImgGeneratorWorker(QThread):
    finished = pyqtSignal(bool, str)

    def __init__(self, params: dict):
        super().__init__()
        self.params = params
        self.is_running = False

    def run(self):
        self.is_running = True
        try:
            payload = {
                "prompt": self.params.get("prompt", "").strip(),
                "client_id": self.params.get("client_id", DEFAULT_CLIENT_ID),
                "width": int(self.params.get("width", 1024)),
                "height": int(self.params.get("height", 1024)),
                "seed": int(self.params.get("seed", 42)),
            }

            response = requests.post(
                API_URL, 
                json=payload,
                timeout=5
            )
            
            if not self.is_running:
                self.finished.emit(False, "User terminated generation")
                return

            response.raise_for_status()
            data = response.json()
            
        except requests.exceptions.Timeout:
            self.finished.emit(False, "Request timed out")
        except Exception as e:
            self.finished.emit(False, f"Error: {str(e)}")

    def stop(self):
        self.is_running = False
        self.requestInterruption()


class ImgGenDialog(QDialog):
    """Image Generation Sub-window"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("🎬 Image Generation Console")
        self.setFixedSize(520, 450)
        self.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Dialog)
        self.worker = None
        
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        # 1. Top: Prompt Input
        prompt_label = QLabel("Prompt:")
        prompt_label.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        
        self.prompt_text = QTextEdit()
        self.prompt_text.setPlaceholderText("Describe image content, e.g., An ancient-style beauty in a pink Hanfu dress, standing in a courtyard full of blooming cherry blossoms...")
        self.prompt_text.setMaximumHeight(80)
        self.prompt_text.setFont(QFont("Consolas", 10))

        # 2. Status Label
        self.status_label = QLabel("⏳ Waiting for new task...")
        self.status_label.setStyleSheet("font-size: 10pt; color: #7a5cf5;")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        # 3. Parameter Settings Area (Scrollable as content is large)
        scroll = QScrollArea()
        scroll.setWidgetResizable(False)
        scroll.setMaximumHeight(220)
        
        params_widget = QWidget()
        params_layout = QVBoxLayout(params_widget)
        
        group_common = QGroupBox("Common Parameters (Z-Image-Turbo)")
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
        
        group_layout.addWidget(QLabel("Seed:"))
        group_layout.addWidget(self.seed_spin)
        group_layout.addWidget(QLabel("W:"))
        group_layout.addWidget(self.width_spin)
        group_layout.addWidget(QLabel("H:"))
        group_layout.addWidget(self.height_spin)
        group_common.setLayout(group_layout)

        # Add all groups to the scroll area
        params_layout.addWidget(group_common)
        params_layout.addStretch()
        scroll.setWidget(params_widget)

        # 4. Bottom Button Area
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
        
    def start_generation(self):
        prompt = self.prompt_text.toPlainText()
        if not prompt.strip():
            QMessageBox.warning(self, "Prompt", "Please enter a prompt (Prompt)")
            return

        # Disable generate button
        self.btn_generate.setEnabled(False)

        # Collect parameters
        params = {
            "prompt": prompt,
            "width": self.width_spin.value(),
            "height": self.height_spin.value(),
            "seed": self.seed_spin.value(),
        }
        
        self.worker = ImgGeneratorWorker(params)
        
        # Connect signals
        self.worker.finished.connect(self.generation_finished)
        
        self.worker.start()

    def stop_generation(self):
        if self.worker and self.worker.is_running:
            self.worker.stop()
            self.btn_stop.setEnabled(False)

    def update_progress(self, text: str):
        self.status_label.setText("Generation progress hint: " + text)

    def generation_finished(self, success, msg):
        self.btn_generate.setEnabled(True)
        self.btn_stop.setEnabled(True)
        self.status_label.setText("⏳ Waiting for new task...")
        
        if success:
            print(f"Video image successful!\n{msg}")
        else:
            print(f"Generation failed:\n{msg}")

        # Reset button text state (if stop was called)
        if "User terminated" in msg:
             self.btn_stop.setEnabled(True)

    def closeEvent(self, event):
        """
        Triggered when the user clicks the close button, presses Alt+F4, or calls close().
        """
        payload = {
                "prompt": "quit",
                "client_id": DEFAULT_CLIENT_ID,
                "width": 0,
                "height": 0,
                "seed": 0,
            }

        response = requests.post(
            API_URL, 
            json=payload,
            timeout=5
        )
        
        event.accept()

    def close(self):
        super().close()

    def playback_loop(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select Image File", "", "Image Files (*.png *.jpg *.jpeg);;All Files (*)"
        )
        if not file_path:
            return
        
        cmd = ["xdg-open", file_path]

        process = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True
        )
