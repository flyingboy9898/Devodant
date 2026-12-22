import os
import json
import time
import subprocess
from pathlib import Path
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                             QLineEdit, QTextEdit, QComboBox, QCheckBox,
                             QPushButton, QFileDialog, QMessageBox,
                             QGroupBox, QWidget)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QSize

import ocr_llama
from ocr_pdf2img import pyMuPDF_fitz as P2I


class OCRGeneratorWorker(QThread):
    """Background thread: TXT generation request"""
    
    finished = pyqtSignal(bool, str)

    def __init__(self, params: dict, dialog: "OCRGenDialog"):
        super().__init__()
        self.params = params
        self.dialog = dialog
        self.is_running = False
        
    def run(self):
        self.is_running = True
        try:
            if self.isInterruptionRequested():
                raise RuntimeError("User cancelled")
            
            # step1 convert pdf to images, returns time cost in seconds
            self.dialog.status_label.setText(f"Task Status: Converting PDF to images...")
            img_dir = Path(self.params["img_path"])
            img_files = list(img_dir.glob("*.[pj][pn][gg]"))
            if not img_files:
                step1 = P2I(self.params.get("pdf_path"), self.params.get("img_path"))
                if not step1 or step1 < 2:
                    raise RuntimeError(f"PDF to image conversion failed: No images generated (PDF may be invalid or path incorrect)")
            if self.isInterruptionRequested():
                raise RuntimeError("User cancelled")
            # step2 pass images to LLM for OCR
            self.dialog.status_label.setText(f"Task Status: Executing OCR...")
            step2 = ocr_llama.main(self.params.get("img_path"), self.params.get("output_path"))
            if not step2:
                raise RuntimeError("OCR processing failed: No text recognized.")
            # step3 add to database
            if self.dialog.is_add_database:
                self.dialog.status_label.setText(f"ask Status: Adding to database...")
                try:
                    cmd = ["python3", "book_db.py", "--file", str(self.params["output_path"])]
                    subprocess.run(cmd, check=True, capture_output=True, text=True)
                except subprocess.CalledProcessError as e:
                    raise RuntimeError(f"Database insertion failed: {e.stderr.strip()}")
            self.dialog.status_label.setText(f"Task Status: PDF successfully converted to TXT file.")
        except RuntimeError as e:
            self.finished.emit(False, str(e))
            return
        except Exception as e:
            self.finished.emit(False, f"Error: {str(e)}")
            
    def stop(self):
        self.is_running = False
        self.requestInterruption()

class OCRGenDialog(QDialog):
    """TXT generation sub-window"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("📝 eBook Generation Console")
        self.setFixedSize(520, 450)
        self.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Dialog)
        self.worker = None
        self.input_pdf_path = ""
        self.output_txt_path = ""
        self.is_add_database = True
        
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        # 1. Top: path inputs
        group_paths = QGroupBox("Path Selection")
        paths_layout = QVBoxLayout()
        
        self.pdf_path_label = QLabel("PDF Path: Not selected")
        self.btn_select_pdf = QPushButton("Select PDF File")
        self.btn_select_pdf.setFixedHeight(24)
        self.btn_select_pdf.clicked.connect(lambda: self._select_file(self.input_pdf_path, self.pdf_path_label))
        
        self.txt_path_label = QLabel("TXT Path: Not selected")
        self.btn_select_txt = QPushButton("Select TXT Path")
        self.btn_select_txt.setFixedHeight(24)
        self.btn_select_txt.clicked.connect(lambda: self._select_file(self.output_txt_path, self.txt_path_label))

        # 2. Database option
        self.check_box_database = QCheckBox("Add to Bookshelf", checked=True)
        self.check_box_database.setMinimumWidth(150)
        self.check_box_database.setStyleSheet("""
            QCheckBox {
                background-color: black;
                color: white;
                border: 2px solid #1e293b;
                font-weight: bold;
                font-size: 14px;
            }
            QCheckBox:pressed {
                background-color: lightgray;
            }
        """)
        self.check_box_database.toggled.connect(self.on_check_changed)

        # 3. Status label
        self.status_label = QLabel("⏳ Awaiting new task...")
        self.status_label.setStyleSheet("font-size: 10pt; color: #7a5cf5;")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        paths_layout.addWidget(self.btn_select_pdf)
        paths_layout.addWidget(self.pdf_path_label)
        paths_layout.addWidget(self.btn_select_txt)
        paths_layout.addWidget(self.txt_path_label)

        group_paths.setLayout(paths_layout)

        # 4. Bottom button area
        btn_layout = QHBoxLayout()
        self.btn_generate = QPushButton("🚀 Generate")
        self.btn_generate.setStyleSheet("background-color: #28a745; color: white; font-weight: bold; padding: 6px; border-radius: 4px;")
        self.btn_generate.clicked.connect(self.start_generation)
        
        self.btn_stop = QPushButton("⏹ Stop")
        self.btn_stop.setStyleSheet("background-color: #dc3545; color: white; font-weight: bold; padding: 6px; border-radius: 4px;")
        self.btn_stop.clicked.connect(self.stop_generation)

        self.btn_playback = QPushButton("📝 Open")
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
        layout.addWidget(group_paths)
        layout.addWidget(self.check_box_database)
        layout.addWidget(self.status_label)
        layout.addLayout(btn_layout)
        
    def on_check_changed(self, state: Qt.CheckState):
        """
        state: True means checked, False means unchecked
        """
        self.is_add_database = (state == Qt.CheckState.Checked)

    def _select_file(self, current_path, label_widget):
        # Determine if selecting file or folder based on label_widget
        if label_widget == self.txt_path_label:
            # 1. Select directory: returns single value (path)
            file_path = QFileDialog.getExistingDirectory(
                self, 
                "Select Output Folder", 
                current_path
            )
            
            if file_path:
                self.output_txt_path = file_path
                folder_name = os.path.basename(file_path)
                label_widget.setText(f"Output Folder Selected：{folder_name}")
                
        elif label_widget == self.pdf_path_label:
            # 2. Select file: returns two values (path, filter)
            file_path, _ = QFileDialog.getOpenFileName(self, "Select PDF File", current_path, "PDF (*.pdf *.PDF)")
            if file_path:
                self.input_pdf_path = file_path
                label_widget.setText(f"PDF File Selected：{file_path.split('/')[-1]}")
            
    def start_generation(self):
        if not self.input_pdf_path:
            QMessageBox.warning(self, "Prompt", "Please enter a PDF file path")
            return

        self.btn_generate.setEnabled(False)

        if self.output_txt_path:
            out_dir = Path(self.output_txt_path)
            full_path = out_dir / Path(self.input_pdf_path).name
            output_path = full_path.with_suffix(".txt")
        else:
            output_path = Path(self.input_pdf_path).with_suffix(".txt")
            
        img_path = Path(self.input_pdf_path).parent / "temp_imgs"
        if not img_path.exists():
            img_path.mkdir(parents=True, exist_ok=True)
            
        params = {
            "pdf_path": self.input_pdf_path,
            "output_path": str(output_path),
            "img_path": str(img_path),
        }
        
        self.worker = OCRGeneratorWorker(params, self)
        
        self.worker.finished.connect(self.generation_finished)
        
        self.worker.start()

    def stop_generation(self):
        if self.worker and self.worker.is_running:
            self.worker.stop()
            self.status_label.setText("⏳ Cancelling task, please wait...")

    def update_progress(self, text: str):
        self.status_label.setText("Generation Progress："+text)

    def generation_finished(self, success, msg):
        self.btn_generate.setEnabled(True)
        self.btn_stop.setEnabled(True)
        self.status_label.setText("Awaiting new task...")
        
        if success:
            QMessageBox.information(self, "Success", f"TXT generated：\n{msg}")
        elif "User cancelled" in msg:
            QMessageBox.information(self, "Cancelled", "Task was cancelled by user.")
        else:
            QMessageBox.critical(self, "Failed", f"Generation failed：\n{msg}")
             
    def playback_loop(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select TXT File", "", "TXT Files (*.txt *.TXT);;All Files (*)"
        )
        if not file_path:
            return
        
        cmd = ['mousepad', file_path]

        process = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True
        )

