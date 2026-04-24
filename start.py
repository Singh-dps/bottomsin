"""
BottomSin — One-Click Launcher
Starts the FastAPI backend + frontend dashboard and opens the browser.
"""

import subprocess
import sys
import os
import time
import webbrowser
import signal

HOST = "127.0.0.1"
PORT = 8000
URL = f"http://{HOST}:{PORT}"

# Resolve paths
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
VENV_PYTHON = os.path.join(PROJECT_DIR, ".venv", "bin", "python")

# Use venv python if it exists, otherwise fall back to current interpreter
PYTHON = VENV_PYTHON if os.path.exists(VENV_PYTHON) else sys.executable


def main():
    print(f"""
    ╔══════════════════════════════════════════════╗
    ║  🔻 BottomSin — One-Click Launcher          ║
    ║                                              ║
    ║  Backend API  →  {URL:<25s} ║
    ║  Dashboard    →  {URL:<25s} ║
    ╚══════════════════════════════════════════════╝
    """)

    # Start uvicorn via the venv python
    cmd = [
        PYTHON, "-m", "uvicorn",
        "api:app",
        "--host", HOST,
        "--port", str(PORT),
        "--reload",
    ]

    print(f"  ▶ Starting server with: {PYTHON}")
    print(f"  ▶ Press Ctrl+C to stop.\n")

    server = subprocess.Popen(
        cmd,
        cwd=PROJECT_DIR,
    )

    # Give the server a moment to boot, then open the browser
    time.sleep(3)
    print(f"  🌐 Opening browser → {URL}")
    webbrowser.open(URL)

    # Wait for the server process (blocks until Ctrl+C)
    try:
        server.wait()
    except KeyboardInterrupt:
        print("\n  🛑 Shutting down BottomSin...")
        server.send_signal(signal.SIGTERM)
        server.wait(timeout=5)
        print("  ✅ Stopped.")


if __name__ == "__main__":
    main()
