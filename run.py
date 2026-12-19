from __future__ import annotations

import os
import socket
import threading
import time
import webbrowser

import uvicorn

HOST = os.environ.get("YT_SAVER_HOST", "0.0.0.0")
PORT = int(os.environ.get("YT_SAVER_PORT", "8000"))
LOCAL_URL = f"http://127.0.0.1:{PORT}"


def _get_lan_ip() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return None


def _open_browser_soon() -> None:
    time.sleep(1.0)
    try:
        webbrowser.open(LOCAL_URL)
    except Exception:
        pass


if __name__ == "__main__":
    lan_ip = _get_lan_ip()
    print(f"Đang khởi động YT Saver:")
    print(f"  - Trên máy này:      {LOCAL_URL}")
    if lan_ip:
        print(f"  - Trong mạng LAN:    http://{lan_ip}:{PORT}")
    threading.Thread(target=_open_browser_soon, daemon=True).start()
    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=False)
