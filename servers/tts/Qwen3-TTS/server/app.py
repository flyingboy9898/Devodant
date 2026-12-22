# app.py
"""
Startup script: Check environment + Start FastAPI
"""

import sys
import os
import subprocess
import multiprocessing
import signal

def check_dependencies():
    """
    Check critical dependencies
    """
    try:
        import fastapi
        import torch
        import uvicorn
    except ImportError as e:
        print(f"❌ Missing dependency: {e}")
        print("💡 Run: pip install fastapi uvicorn torch soundfile numpy scipy")
        sys.exit(1)

def start_http_server(port: int = 8604):
    """
    Start a minimal HTTP server in a separate process, serving the directory where this script resides by default.
    
    Args:
        port: HTTP port
    """
    # ✅ Minimal implementation: directly start http.server
    # No cwd specified, serves current directory by default (i.e., directory containing app.py)
    process = multiprocessing.Process(
        target=subprocess.run,
        args=([sys.executable, "-m", "http.server", str(port)],),
        kwargs={
            'check': False,
            'stdout': subprocess.DEVNULL,
            'stderr': subprocess.DEVNULL
        },
        name="TTS_HTTP_Server",
        daemon=True
    )
    process.start()
    print(f"✅ HTTP server started on port {port} (serving current directory)")
    return process

def main():

    print("🔍 Checking dependencies...")
    check_dependencies()

    http_process = start_http_server(port=8604)

    print("🚀 Starting Qwen3-TTS service...")
    print("📍 WebSocket endpoint: ws://localhost:8602/tts/stream")
    print("📍 Reminder audio endpoint: http://localhost:8604/")
    print("🌐 Web UI: http://localhost:8602\n")

    try:
        subprocess.run([
            sys.executable, "-m", "uvicorn",
            "server_base_clone:app",
            "--host", "0.0.0.0",
            "--port", "8602",
            "--log-level", "info",
        ])
    except KeyboardInterrupt:
        print("\n🛑 Shutdown requested...")
    finally:
        if http_process.is_alive():
            print("🛑 Stopping HTTP server...")
            http_process.terminate()
            http_process.join(timeout=2)
            if http_process.is_alive():
                http_process.kill()

if __name__ == "__main__":
    main()
