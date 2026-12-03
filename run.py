"""Start the downloader on 127.0.0.1 and open it in the default browser."""

from __future__ import annotations

import socket
import threading
import webbrowser

import uvicorn

HOST = "127.0.0.1"
PREFERRED_PORTS = [8777, 8778, 8779, 8780, 8781]


def _is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, port))
            return True
        except OSError:
            return False


def pick_port() -> int:
    for port in PREFERRED_PORTS:
        if _is_free(port):
            return port
    raise SystemExit("Ports 8777-8781 are all busy. Close the other app or free a port and retry.")


def main() -> None:
    port = pick_port()
    url = f"http://{HOST}:{port}/"
    print()
    print(f"  Reel -> MP4 is running at {url}")
    print("  Press Ctrl+C to stop.")
    print()
    threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run("backend.main:app", host=HOST, port=port, log_level="warning")


if __name__ == "__main__":
    main()
