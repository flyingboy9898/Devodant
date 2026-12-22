# config_manager.py
import configparser
import os
import threading
from typing import List, Callable

CONFIG_FILE = "config.ini"


class ConfigValidationError(Exception):
    """Raised when required configuration keys are missing or invalid."""
    def __init__(self, message: str, details: List[str] = None):
        super().__init__(message)
        self.details = details or []

class ConfigManager:
    _instance = None
    _lock = threading.Lock()
    _config_lock = threading.RLock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._config = configparser.ConfigParser()
        self._load()
        self._initialized = True
        self._speaker_change_callbacks: List[Callable[[str], None]] = []

    def _load(self):
        """On initial load, configure the settings; if they do not exist, create default files."""
        if not os.path.exists(CONFIG_FILE):
            self._create_default_config()
        self._config.read(CONFIG_FILE, encoding='utf-8')

    def _create_default_config(self):
        """Create default configuration file (first run)"""
        self._config['general'] = {
            'server_url': '<your_server_ip>',
            'default_speaker': 'Vivian'
        }

        self._config['tts'] = {
            'tts_dir': '<your_TTS_server_dir>',
            'available_speakers': 'Vivian,Ryan'
        }
        
        self._config['client'] = {
            'client_id': '<YOUR_CLIENT_ID_HERE>'
        }
        
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            self._config.write(f)

    # ==================== Read operation ====================
    def get_default_speaker(self):
        with self._config_lock:
            try:
                return self._config.get('general', 'default_speaker')
            except (configparser.NoOptionError, configparser.NoSectionError):
                return 'Vivian'

    def get_available_speakers(self):
        with self._config_lock:
            try:
                raw = self._config.get('tts', 'available_speakers')
                return [s.strip() for s in raw.split(',') if s.strip()]
            except (configparser.NoOptionError, configparser.NoSectionError):
                return ["Vivian"]  # fallback
            
    def get_server_url(self) -> str:
        with self._config_lock:
            return self._config.get('general', 'server_url', fallback='').strip()

    def get_tts_dir(self) -> str:
        with self._config_lock:
            return self._config.get('tts', 'tts_dir', fallback='').strip()

    def get_pro_sound(self) -> str:
        with self._config_lock:
            return self._config.get('tts', 'pro_sound', fallback='').strip()
        
    # ==================== Write operation ====================
    def register_speaker_callback(self, callback):
        """Register a callback for speaker changes (e.g., to update tts_streamer)"""
        self._speaker_change_callbacks.append(callback)

    def set_speaker(self, speaker: str):
        available = self.get_available_speakers()
        if speaker not in available:
            raise ValueError(f"Invalid speaker '{speaker}'. Available list: {available}")

        with self._config_lock:
            self._config.set('general', 'default_speaker', speaker)
            self._write()

        # Trigger a change event (handled by the business module itself).
        for cb in self._speaker_change_callbacks:
            try:
                cb(speaker)
            except Exception as e:
                print(f"[WARN] Speaker callback failed: {e}")

    def _write(self):
        with self._config_lock:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                self._config.write(f)

    # ==================== Client UUID-related ====================
    def get_client_id(self) -> str:
        """Obtain the client’s unique ID (must be configured manually)"""
        with self._config_lock:
            return self._config.get("client", "client_id", fallback="").strip()

    def validate_required_keys(self) -> None:
        """
        Unified validation for critical configuration keys.
        Raises ConfigValidationError with detailed actionable messages if any key is missing/invalid.
        """
        errors = []

        # 1. Check URLs
        try:
            server_url = self._config.get('general', 'server_url')
            if not server_url or server_url.strip() == '':
                errors.append("❌ [config_manager] server_url is empty.")
                
            tts_dir = self._config.get('tts', 'tts_dir')
        except (configparser.NoSectionError, configparser.NoOptionError):
            errors.append(f"❌ [config_manager] missing something in config.ini")

        # 2. Check client_id
        try:
            client_id = self._config.get("client", "client_id", fallback="").strip()
            if not client_id or client_id == "<YOUR_CLIENT_ID_HERE>":
                raise ValueError("unconfigured")
        except (configparser.NoOptionError, configparser.NoSectionError, ValueError) as e:
            errors.append(
                "⚠️ Client ID is not configured! Please manually edit [client] in config.ini.\n"
                "Example: client_id = client-12345678-dead-beef-cafe-babef00d1234"
            )

        # 3. (Optional) Check other critical keys here, e.g.:
        # try:
        #     _ = self._config.get('tts', 'default_speaker')
        # except ...:
        #     errors.append("...")

        if errors:
            header = "🚨 Configuration validation failed! Required fixes:\n"
            full_msg = header + "\n".join(f"   • {e}" for e in errors)
            raise ConfigValidationError(full_msg, errors)

    def _create_client_section(self):
        """Creating a client segment for the first time (with placeholders)"""
        self._config["client"] = {"client_id": "<YOUR_CLIENT_ID_HERE>"}
        self._write()

    # ==================== Additional Features ====================
    def reload(self):
        """Hot Reload Configuration (Supports runtime modification of config.ini)"""
        with self._config_lock:
            self._config.clear()
            self._config.read(CONFIG_FILE, encoding='utf-8')
