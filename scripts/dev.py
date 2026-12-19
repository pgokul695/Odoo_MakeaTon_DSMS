"""Run all three development servers until one exits or Ctrl+C."""

import os, signal, subprocess, threading, time
from pathlib import Path

root = Path(__file__).resolve().parents[1]
children = []


def output(name, process):
    for line in process.stdout:
        print(f"[{name}] {line}", end="", flush=True)


def stop(*args):
    raise KeyboardInterrupt


signal.signal(signal.SIGTERM, stop)
try:
    for folder, port in [
        ("backend", 8000),
        ("services/mock-morth", 8001),
        ("frontend", 3000),
    ]:
        command = (
            ["npm", "run", "dev"]
            if port == 3000
            else [
                "uv",
                "run",
                "uvicorn",
                "app.main:app",
                "--reload",
                "--port",
                str(port),
            ]
        )
        proc = subprocess.Popen(
            command,
            cwd=root / folder,
            start_new_session=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        children.append(proc)
        threading.Thread(target=output, args=(folder, proc), daemon=True).start()
    while all(p.poll() is None for p in children):
        time.sleep(0.5)
except KeyboardInterrupt:
    pass
finally:
    for p in children:
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    for p in children:
        try:
            p.wait(timeout=6)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
