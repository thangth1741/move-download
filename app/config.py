from __future__ import annotations

import json
import os
import shutil
import threading
import uuid
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DOWNLOADS_DIR = (BASE_DIR / "downloads").resolve()
DOWNLOADS_DIR = DEFAULT_DOWNLOADS_DIR
SETTINGS_FILE = BASE_DIR / "settings.json"
STATIC_DIR = Path(__file__).resolve().parent / "static"

DEFAULT_DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
_settings_lock = threading.Lock()

ALLOWED_YOUTUBE_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtube-nocookie.com",
        "www.youtube-nocookie.com",
        "youtu.be",
        "www.youtu.be",
    }
)


def get_ffmpeg_path() -> str | None:
    """Return path to ffmpeg executable from PATH or common Windows install dirs."""
    found = shutil.which("ffmpeg")
    if found:
        return found

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        winget_link = Path(local_app_data) / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe"
        if winget_link.is_file():
            return str(winget_link)

        packages_dir = Path(local_app_data) / "Microsoft" / "WinGet" / "Packages"
        if packages_dir.is_dir():
            for match in packages_dir.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe"):
                if match.is_file():
                    return str(match)

    common_dirs = [
        Path("C:/ffmpeg/bin/ffmpeg.exe"),
        Path("C:/Program Files/ffmpeg/bin/ffmpeg.exe"),
    ]
    for candidate in common_dirs:
        if candidate.is_file():
            return str(candidate)

    return None


def is_ffmpeg_available() -> bool:
    """Return True if ffmpeg is available on PATH or known Windows locations."""
    return get_ffmpeg_path() is not None


def _ensure_writable_dir(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    if not resolved.is_absolute():
        raise ValueError("Đường dẫn thư mục phải là đường dẫn tuyệt đối.")
    if resolved.exists() and not resolved.is_dir():
        raise ValueError("Đường dẫn đã tồn tại nhưng không phải là thư mục.")
    try:
        resolved.mkdir(parents=True, exist_ok=True)
        probe = resolved / f".yt_saver_write_test_{uuid.uuid4().hex[:8]}"
        probe.write_text("", encoding="utf-8")
        probe.unlink(missing_ok=True)
    except OSError as exc:
        raise ValueError(f"Không thể tạo hoặc ghi vào thư mục này: {exc}") from exc
    return resolved


def _read_settings() -> dict[str, str]:
    if not SETTINGS_FILE.is_file():
        return {}
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_settings(data: dict[str, str]) -> None:
    SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def get_downloads_dir() -> Path:
    """Return the active downloads directory from settings.json, falling back to default."""
    with _settings_lock:
        raw = _read_settings().get("downloads_dir")
    if raw:
        candidate = Path(raw)
        try:
            if candidate.is_absolute():
                candidate.mkdir(parents=True, exist_ok=True)
                if candidate.is_dir():
                    return candidate.resolve()
        except OSError:
            pass
    DEFAULT_DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
    return DEFAULT_DOWNLOADS_DIR


def set_downloads_dir(raw_path: str) -> Path:
    """Validate, create, test writability, and persist a new downloads directory."""
    cleaned = (raw_path or "").strip().strip('"').strip("'")
    if not cleaned:
        raise ValueError("Vui lòng nhập đường dẫn thư mục tải về.")
    candidate = Path(cleaned)
    if not candidate.expanduser().is_absolute():
        raise ValueError(
            "Vui lòng nhập đường dẫn đầy đủ (ví dụ: D:\\Videos hoặc C:\\Users\\Ten\\Downloads)."
        )
    resolved = _ensure_writable_dir(candidate)
    with _settings_lock:
        settings = _read_settings()
        settings["downloads_dir"] = str(resolved)
        _write_settings(settings)
    return resolved


def reset_downloads_dir() -> Path:
    """Reset the downloads directory back to the default project downloads/ folder."""
    DEFAULT_DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
    with _settings_lock:
        settings = _read_settings()
        settings.pop("downloads_dir", None)
        if settings:
            _write_settings(settings)
        else:
            SETTINGS_FILE.unlink(missing_ok=True)
    return DEFAULT_DOWNLOADS_DIR


def validate_youtube_url(url: str) -> str:
    """Validate and normalize a YouTube URL. Raises ValueError if invalid."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("Vui lòng nhập đường dẫn YouTube.")

    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Đường dẫn phải bắt đầu bằng http:// hoặc https://.")

    hostname = (parsed.hostname or "").lower()
    if hostname not in ALLOWED_YOUTUBE_HOSTS:
        raise ValueError(
            "Chỉ hỗ trợ đường dẫn YouTube hợp lệ (youtube.com hoặc youtu.be)."
        )

    if not parsed.path or parsed.path == "/":
        raise ValueError("Đường dẫn YouTube không hợp lệ (thiếu ID video).")

    return cleaned
