from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import (
    DEFAULT_DOWNLOADS_DIR,
    STATIC_DIR,
    get_downloads_dir,
    is_ffmpeg_available,
    reset_downloads_dir,
    set_downloads_dir,
)
from app.downloader import (
    fetch_video_info,
    get_yt_dlp_version,
    search_youtube,
    task_manager,
)

app = FastAPI(
    title="YT Saver — Tải video YouTube",
    description="Ứng dụng web cục bộ hỗ trợ tải video YouTube công khai không có DRM.",
    version="1.0.0",
)

MEDIA_EXTENSIONS = frozenset(
    {".mp4", ".mkv", ".webm", ".m4a", ".mp3", ".opus", ".aac", ".srt", ".vtt"}
)


class InfoRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2000)


class DownloadRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2000)
    quality: str = Field(default="best", max_length=32)
    quality_label: str = Field(default="Tốt nhất tự động (MP4)", max_length=120)
    title: str | None = Field(default=None, max_length=300)
    thumbnail: str | None = Field(default=None, max_length=2000)
    subtitle_lang: str | None = Field(default=None, max_length=16)


class DownloadDirRequest(BaseModel):
    path: str = Field(..., min_length=1, max_length=1000)


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=200)
    limit: int = Field(default=10, ge=1, le=100)


class BatchItem(BaseModel):
    url: str = Field(..., min_length=1, max_length=2000)
    title: str | None = Field(default=None, max_length=300)
    thumbnail: str | None = Field(default=None, max_length=2000)


class BatchDownloadRequest(BaseModel):
    items: list[BatchItem] = Field(..., min_length=1, max_length=100)
    quality: str = Field(default="best", max_length=32)
    quality_label: str = Field(default="Tốt nhất tự động (MP4)", max_length=120)
    subtitle_lang: str | None = Field(default=None, max_length=16)


def _is_direct_local_request(request: Request) -> bool:
    """Allow host-only actions strictly from direct loopback clients (no proxy/tunnel headers)."""
    forwarded = request.headers.get("x-forwarded-for") or request.headers.get("cf-connecting-ip")
    if forwarded:
        return False
    client_host = request.client.host if request.client else ""
    return client_host in {"127.0.0.1", "::1"}


def _require_local(request: Request, action_desc: str) -> None:
    if not _is_direct_local_request(request):
        raise HTTPException(
            status_code=403,
            detail=f"Chỉ máy chủ cục bộ mới có thể {action_desc}.",
        )


def _resolve_safe_file(filename: str) -> Path:
    """Resolve a filename strictly inside the active downloads directory to prevent path traversal."""
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Tên tệp không hợp lệ.")
    downloads_root = get_downloads_dir().resolve()
    target = (downloads_root / filename).resolve()
    if downloads_root not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp.")
    return target


@app.get("/api/status")
def api_status(request: Request) -> dict[str, Any]:
    return {
        "yt_dlp_version": get_yt_dlp_version(),
        "ffmpeg_available": is_ffmpeg_available(),
        "downloads_dir": str(get_downloads_dir()),
        "default_downloads_dir": str(DEFAULT_DOWNLOADS_DIR),
        "is_local": _is_direct_local_request(request),
    }


@app.post("/api/settings/downloads-dir")
def api_set_downloads_dir(payload: DownloadDirRequest, request: Request) -> dict[str, Any]:
    _require_local(request, "thay đổi thư mục tải về")
    try:
        updated = set_downloads_dir(payload.path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"downloads_dir": str(updated)}


@app.post("/api/settings/downloads-dir/reset")
def api_reset_downloads_dir(request: Request) -> dict[str, Any]:
    _require_local(request, "đặt lại thư mục tải về")
    updated = reset_downloads_dir()
    return {"downloads_dir": str(updated)}


@app.post("/api/settings/pick-folder")
def api_pick_folder(request: Request) -> dict[str, Any]:
    _require_local(request, "mở hộp thoại chọn thư mục")
    initial_dir = str(get_downloads_dir())
    script = (
        "import sys, tkinter as tk; "
        "from tkinter import filedialog; "
        "root = tk.Tk(); root.withdraw(); root.attributes('-topmost', True); "
        "chosen = filedialog.askdirectory(initialdir=sys.argv[1], title='Chọn thư mục lưu video'); "
        "print(chosen or ''); root.destroy()"
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-c", script, initial_dir],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(status_code=408, detail="Hết thời gian chờ chọn thư mục.") from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Không mở được hộp thoại chọn thư mục: {exc}"
        ) from exc

    if proc.returncode != 0:
        raise HTTPException(
            status_code=500,
            detail="Không thể mở hộp thoại chọn thư mục trên máy chủ. Bạn có thể dán đường dẫn trực tiếp.",
        )

    chosen = (proc.stdout or "").strip()
    if not chosen:
        return {"path": None, "cancelled": True}

    try:
        updated = set_downloads_dir(chosen)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"path": str(updated), "downloads_dir": str(updated), "cancelled": False}


@app.post("/api/info")
def api_info(payload: InfoRequest) -> dict[str, Any]:
    try:
        return fetch_video_info(payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/search")
def api_search(payload: SearchRequest) -> dict[str, Any]:
    try:
        results = search_youtube(payload.query, limit=payload.limit)
        return {"query": payload.query.strip(), "results": results}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/download")
def api_download(payload: DownloadRequest) -> dict[str, Any]:
    try:
        return task_manager.start_download(
            url=payload.url,
            quality=payload.quality,
            quality_label=payload.quality_label,
            title=payload.title,
            thumbnail=payload.thumbnail,
            subtitle_lang=payload.subtitle_lang,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/download/batch")
def api_batch_download(payload: BatchDownloadRequest) -> dict[str, Any]:
    try:
        tasks = task_manager.start_batch_download(
            items=[item.model_dump() for item in payload.items],
            quality=payload.quality,
            quality_label=payload.quality_label,
            subtitle_lang=payload.subtitle_lang,
        )
        skipped_count = sum(1 for t in tasks if t.get("status") == "skipped")
        queued_count = len(tasks) - skipped_count
        return {"queued": queued_count, "skipped": skipped_count, "tasks": tasks}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/tasks")
def api_tasks() -> dict[str, Any]:
    return {"tasks": task_manager.list_tasks()}


@app.post("/api/tasks/{task_id}/cancel")
def api_cancel_task(task_id: str) -> dict[str, Any]:
    ok = task_manager.cancel_task(task_id)
    if not ok:
        raise HTTPException(
            status_code=404, detail="Không thể hủy tác vụ này hoặc tác vụ đã kết thúc."
        )
    return {"cancelled": True}


@app.post("/api/tasks/{task_id}/retry")
def api_retry_task(task_id: str) -> dict[str, Any]:
    task = task_manager.retry_task(task_id)
    if not task:
        raise HTTPException(
            status_code=404, detail="Không thể tải lại tác vụ này (chỉ hỗ trợ tác vụ lỗi hoặc đã hủy)."
        )
    return task


@app.delete("/api/tasks/{task_id}")
def api_delete_task(task_id: str) -> dict[str, Any]:
    ok = task_manager.remove_task(task_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Không tìm thấy tác vụ.")
    return {"deleted": True}


@app.get("/api/files")
def api_files() -> dict[str, Any]:
    downloads_dir = get_downloads_dir()
    files: list[dict[str, Any]] = []
    for entry in downloads_dir.iterdir():
        if not entry.is_file():
            continue
        if entry.name.startswith(".") or entry.suffix.lower() not in MEDIA_EXTENSIONS:
            continue
        stat = entry.stat()
        files.append(
            {
                "name": entry.name,
                "size": stat.st_size,
                "modified_at": stat.st_mtime,
                "ext": entry.suffix.lower().lstrip("."),
            }
        )
    files.sort(key=lambda item: item["modified_at"], reverse=True)
    return {"files": files, "downloads_dir": str(downloads_dir)}


@app.get("/api/files/{filename}")
def api_download_file(filename: str) -> FileResponse:
    target = _resolve_safe_file(filename)
    return FileResponse(path=target, filename=target.name, media_type="application/octet-stream")


@app.delete("/api/files/{filename}")
def api_delete_file(filename: str) -> dict[str, Any]:
    target = _resolve_safe_file(filename)
    target.unlink(missing_ok=True)
    return {"deleted": True}


@app.post("/api/open-folder")
def api_open_folder(request: Request) -> dict[str, Any]:
    _require_local(request, "mở thư mục trực tiếp. Hãy dùng nút 'Tải về máy'")
    folder = str(get_downloads_dir().resolve())
    try:
        if sys.platform.startswith("win"):
            os.startfile(folder)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Không mở được thư mục tải xuống: {exc}"
        ) from exc
    return {"opened": True, "path": folder}


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")
