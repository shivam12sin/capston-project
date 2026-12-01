"""
Single-command launcher for the ECG Capstone Project.

Starts both the FastAPI backend (port 8000) and the Vite React frontend (port 5173)
from the repository root, and shuts both down cleanly on Ctrl+C.

Usage:
    .venv\\Scripts\\python run.py
    # or if .venv is activated:
    python run.py
"""

import os
import sys
import shutil
import signal
import subprocess
import threading
import time

REPO_ROOT = os.path.dirname(os.path.abspath(__file__))


def resolve_python() -> str:
    """Prefer the project's .venv Python interpreter if available."""
    if os.name == "nt":
        venv_py = os.path.join(REPO_ROOT, ".venv", "Scripts", "python.exe")
    else:
        venv_py = os.path.join(REPO_ROOT, ".venv", "bin", "python")
    return venv_py if os.path.exists(venv_py) else sys.executable


def resolve_npm() -> str:
    """Locate the npm executable (preferring npm.cmd on Windows)."""
    npm_path = shutil.which("npm.cmd") if os.name == "nt" else shutil.which("npm")
    if not npm_path:
        npm_path = shutil.which("npm")
    if not npm_path:
        raise RuntimeError("npm was not found on PATH. Please install Node.js (v18+).")
    return npm_path


def stream_output(proc: subprocess.Popen, prefix: str) -> None:
    """Forward child stdout/stderr lines with a component prefix."""
    if proc.stdout is None:
        return
    try:
        for line in iter(proc.stdout.readline, ""):
            if not line:
                break
            print(f"[{prefix}] {line}", end="", flush=True)
    except Exception:
        pass


def terminate_process(proc: subprocess.Popen, name: str) -> None:
    """Gracefully terminate a child process (and its tree on Windows if needed)."""
    if proc.poll() is not None:
        return
    print(f"Stopping {name}...")
    try:
        proc.terminate()
        proc.wait(timeout=4)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            proc.kill()


def main() -> int:
    python_exe = resolve_python()
    npm_exe = resolve_npm()
    frontend_dir = os.path.join(REPO_ROOT, "ai-ecg-dashboard")

    if not os.path.isdir(frontend_dir):
        print(f"Error: Frontend directory not found at {frontend_dir}", file=sys.stderr)
        return 1

    print("=" * 60)
    print("  AI-ECG Capstone Project Launcher")
    print("=" * 60)
    print(f"  Python   : {python_exe}")
    print("  Backend  : http://127.0.0.1:8000 (API Docs: /docs)")
    print("  Frontend : http://localhost:5173")
    print("  Press Ctrl+C to stop both servers.")
    print("=" * 60)

    backend_proc = subprocess.Popen(
        [python_exe, "-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=REPO_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    frontend_proc = subprocess.Popen(
        [npm_exe, "run", "dev"],
        cwd=frontend_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    threading.Thread(target=stream_output, args=(backend_proc, "backend"), daemon=True).start()
    threading.Thread(target=stream_output, args=(frontend_proc, "frontend"), daemon=True).start()

    stop_requested = False

    def handle_sig(signum, frame):
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGINT, handle_sig)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, handle_sig)

    try:
        while not stop_requested:
            b_rc = backend_proc.poll()
            f_rc = frontend_proc.poll()
            if b_rc is not None:
                print(f"\nBackend exited unexpectedly with code {b_rc}. Shutting down...")
                break
            if f_rc is not None:
                print(f"\nFrontend exited unexpectedly with code {f_rc}. Shutting down...")
                break
            time.sleep(0.4)
    except KeyboardInterrupt:
        pass
    finally:
        terminate_process(frontend_proc, "frontend")
        terminate_process(backend_proc, "backend")
        print("All servers stopped.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
