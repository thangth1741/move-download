from __future__ import annotations

import json
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from app.config import get_downloads_dir, get_ffmpeg_path, is_ffmpeg_available, validate_youtube_url

BASE_DIR = Path(__file__).resolve().parent.parent
QUEUE_FILE = BASE_DIR / "queue.json"
MAX_PERSISTED_TASKS = 200

VIDEO_EXTENSIONS = frozenset({".mp4", ".mkv", ".webm"})
AUDIO_EXTENSIONS = frozenset({".m4a", ".mp3", ".opus", ".aac"})
YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def extract_youtube_id(url: str) -> str | None:
    """Extract the 11-character YouTube video ID from common YouTube URL formats."""
    try:
        parsed = urlparse((url or "").strip())
    except Exception:
        return None

    host = (parsed.hostname or "").lower()
    if host in {"youtu.be", "www.youtu.be"}:
        candidate = parsed.path.strip("/").split("/")[0]
        return candidate if YOUTUBE_ID_RE.match(candidate) else None

    query_v = parse_qs(parsed.query).get("v")
    if query_v and YOUTUBE_ID_RE.match(query_v[0]):
        return query_v[0]

    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) >= 2 and parts[0] in {"shorts", "embed", "live", "v"}:
        if YOUTUBE_ID_RE.match(parts[1]):
            return parts[1]
    return None


def find_existing_file(
    video_id: str | None,
    quality: str = "best",
    directory: Path | None = None,
) -> Path | None:
    """Return existing completed media file path matching [video_id] in downloads dir."""
    if not video_id:
        return None
    folder = (directory or get_downloads_dir())
    if not folder.is_dir():
        return None

    is_audio_req = quality.startswith("audio_")
    allowed_exts = AUDIO_EXTENSIONS if is_audio_req else VIDEO_EXTENSIONS
    token = f"[{video_id}]"

    try:
        for entry in folder.iterdir():
            if not entry.is_file():
                continue
            if entry.suffix.lower() not in allowed_exts:
                continue
            if token in entry.name:
                try:
                    if entry.stat().st_size > 0:
                        return entry
                except OSError:
                    continue
    except OSError:
        return None
    return None

try:
    import yt_dlp
    from yt_dlp.utils import DownloadError
except ImportError:  # pragma: no cover - handled cleanly at runtime
    yt_dlp = None  # type: ignore[assignment]
    DownloadError = Exception  # type: ignore[misc,assignment]


class DownloadCancelledError(Exception):
    """Raised inside yt-dlp progress hook when a user cancels a task."""


VIDEO_HEIGHT_PRESETS: tuple[int, ...] = (2160, 1440, 1080, 720, 480, 360)


def _require_yt_dlp() -> None:
    if yt_dlp is None:
        raise RuntimeError(
            "Chưa cài đặt thư viện yt-dlp. Vui lòng chạy: pip install -r requirements.txt"
        )


def get_yt_dlp_version() -> str | None:
    if yt_dlp is None:
        return None
    return getattr(yt_dlp.version, "__version__", "unknown")


def _is_permanent_error(raw: str) -> bool:
    """Return True for errors where automatic retrying cannot succeed."""
    lower = (raw or "").lower()
    permanent_markers = (
        "drm",
        "private video",
        "members-only",
        "join this channel",
        "sign in to confirm your age",
        "age-restricted",
        "video unavailable",
        "has been removed",
        "this video is unavailable",
        "copyright",
        "ffmpeg",
        "requested format is not available",
    )
    return any(marker in lower for marker in permanent_markers)


def _human_error(raw: str) -> str:
    msg = (raw or "").strip()
    lower = msg.lower()
    if "drm" in lower:
        return (
            "Video này được bảo vệ bởi DRM (ví dụ phim mua/thuê trên YouTube Movies) "
            "và không được hỗ trợ tải xuống."
        )
    if "private video" in lower:
        return "Video này ở chế độ riêng tư (Private), không thể tải xuống."
    if "members-only" in lower or "join this channel" in lower:
        return "Video này chỉ dành cho hội viên kênh, không được hỗ trợ."
    if "sign in to confirm your age" in lower or "age-restricted" in lower:
        return "Video bị giới hạn độ tuổi và yêu cầu đăng nhập trên YouTube."
    if "video unavailable" in lower or "has been removed" in lower:
        return "Video không khả dụng hoặc đã bị xóa khỏi YouTube."
    if "403" in lower or "forbidden" in lower:
        return (
            "YouTube tạm thời từ chối luồng tải (HTTP 403: Forbidden). "
            "Ứng dụng đã tự thử lại nhưng chưa thành công — bạn hãy bấm tải lại sau ít giây."
        )
    if "ffmpeg" in lower:
        return (
            "Cần cài đặt FFmpeg để ghép video/âm thanh chất lượng cao hoặc chuyển sang MP3. "
            "Bạn có thể cài nhanh bằng lệnh: winget install Gyan.FFmpeg"
        )
    # Strip verbose yt-dlp ANSI/ERROR prefix if present
    cleaned = msg.replace("ERROR:", "").strip()
    return cleaned[:260] if cleaned else "Đã xảy ra lỗi không xác định khi xử lý video."


def _pick_thumbnail(info: dict[str, Any]) -> str | None:
    thumb = info.get("thumbnail")
    if thumb:
        return thumb
    thumbnails = info.get("thumbnails") or []
    if thumbnails:
        return thumbnails[-1].get("url")
    video_id = info.get("id")
    if video_id:
        return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    return None


def search_youtube(query: str, limit: int = 10) -> list[dict[str, Any]]:
    """Search public YouTube videos by keyword using yt-dlp's ytsearch extractor."""
    _require_yt_dlp()
    cleaned = (query or "").strip()
    if not cleaned:
        raise ValueError("Vui lòng nhập từ khóa tìm kiếm.")

    safe_limit = max(1, min(int(limit or 10), 100))
    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(f"ytsearch{safe_limit}:{cleaned}", download=False)
    except DownloadError as exc:
        raise ValueError(_human_error(str(exc))) from exc
    except Exception as exc:  # pragma: no cover
        raise ValueError(_human_error(str(exc))) from exc

    entries = (info or {}).get("entries") or []
    results: list[dict[str, Any]] = []
    for entry in entries:
        if not entry:
            continue
        vid_id = entry.get("id") or ""
        raw_url = entry.get("url") or entry.get("webpage_url") or ""
        if not raw_url and vid_id:
            raw_url = f"https://www.youtube.com/watch?v={vid_id}"
        elif raw_url and not raw_url.startswith(("http://", "https://")):
            raw_url = f"https://www.youtube.com/watch?v={vid_id or raw_url}"
        if not raw_url:
            continue
        if entry.get("live_status") == "is_live":
            continue

        existing = find_existing_file(vid_id, quality="best")
        results.append(
            {
                "id": vid_id,
                "url": raw_url,
                "title": entry.get("title") or "Video YouTube",
                "channel": entry.get("uploader") or entry.get("channel") or "Không rõ kênh",
                "duration": entry.get("duration") or 0,
                "view_count": entry.get("view_count"),
                "thumbnail": _pick_thumbnail(entry),
                "already_downloaded": existing is not None,
                "existing_filename": existing.name if existing else None,
            }
        )
        if len(results) >= safe_limit:
            break

    return results


def _build_quality_options(formats: list[dict[str, Any]], has_ffmpeg: bool) -> list[dict[str, Any]]:
    """Build clean, user-friendly quality presets from yt-dlp formats."""
    muxed_heights: set[int] = set()
    video_only_heights: set[int] = set()
    has_audio = False

    for fmt in formats:
        vcodec = fmt.get("vcodec")
        acodec = fmt.get("acodec")
        height = fmt.get("height")
        if fmt.get("has_drm"):
            continue
        if acodec and acodec != "none":
            has_audio = True
        if vcodec and vcodec != "none" and height:
            if acodec and acodec != "none":
                muxed_heights.add(int(height))
            else:
                video_only_heights.add(int(height))

    all_heights = muxed_heights | (video_only_heights if has_ffmpeg else set())
    options: list[dict[str, Any]] = [
        {
            "id": "best",
            "label": "Tốt nhất tự động (MP4)",
            "kind": "video",
            "height": None,
            "requires_ffmpeg": False,
            "available": True,
            "note": "Ưu tiên chất lượng cao nhất tương thích"
            if has_ffmpeg
            else "Tự chọn luồng có sẵn cả hình và tiếng (cài FFmpeg để tải 1080p/4K)",
        }
    ]

    for h in VIDEO_HEIGHT_PRESETS:
        if h not in all_heights and h not in video_only_heights:
            continue
        can_muxed = h in muxed_heights
        needs_ffmpeg = not can_muxed
        label = f"{h}p (4K)" if h == 2160 else (f"{h}p (2K)" if h == 1440 else f"{h}p")
        if h in {1080, 720}:
            label = f"{h}p HD" if h == 720 else f"{h}p Full HD"
        options.append(
            {
                "id": str(h),
                "label": f"{label} · MP4",
                "kind": "video",
                "height": h,
                "requires_ffmpeg": needs_ffmpeg,
                "available": can_muxed or has_ffmpeg,
                "note": "Cần cài FFmpeg để ghép hình + tiếng"
                if (needs_ffmpeg and not has_ffmpeg)
                else ("Ghép hình + tiếng chất lượng cao" if needs_ffmpeg else "Có sẵn hình + tiếng"),
            }
        )

    if has_audio:
        options.append(
            {
                "id": "audio_m4a",
                "label": "Chỉ âm thanh · M4A",
                "kind": "audio",
                "height": None,
                "requires_ffmpeg": False,
                "available": True,
                "note": "Giữ nguyên chất lượng âm thanh gốc, không cần FFmpeg",
            }
        )
        options.append(
            {
                "id": "audio_mp3",
                "label": "Chỉ âm thanh · MP3 (192kbps)",
                "kind": "audio",
                "height": None,
                "requires_ffmpeg": True,
                "available": has_ffmpeg,
                "note": "Cần cài FFmpeg để chuyển đổi sang MP3"
                if not has_ffmpeg
                else "Phù hợp cho mọi thiết bị nghe nhạc",
            }
        )

    return options


def fetch_video_info(url: str) -> dict[str, Any]:
    """Fetch public non-DRM metadata and available quality presets for a YouTube URL."""
    _require_yt_dlp()
    clean_url = validate_youtube_url(url)
    has_ffmpeg = is_ffmpeg_available()

    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "extract_flat": False,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(clean_url, download=False)
    except DownloadError as exc:
        raise ValueError(_human_error(str(exc))) from exc
    except Exception as exc:  # pragma: no cover
        raise ValueError(_human_error(str(exc))) from exc

    if not info:
        raise ValueError("Không lấy được thông tin từ đường dẫn này.")

    # If a playlist URL sneaks through, take first entry metadata only if present
    if info.get("_type") == "playlist" and info.get("entries"):
        first = next((e for e in info["entries"] if e), None)
        if not first:
            raise ValueError("Danh sách phát trống hoặc không khả dụng.")
        info = first

    formats = info.get("formats") or []
    if formats and all(f.get("has_drm") for f in formats):
        raise ValueError(
            "Video này được bảo vệ bởi DRM (ví dụ phim thuê/mua) và không được hỗ trợ."
        )

    subtitles = info.get("subtitles") or {}
    auto_captions = info.get("automatic_captions") or {}
    has_vi_sub = "vi" in subtitles or "vi" in auto_captions
    has_en_sub = "en" in subtitles or "en" in auto_captions

    video_id = info.get("id") or extract_youtube_id(clean_url) or ""
    existing_video = find_existing_file(video_id, quality="best")
    existing_audio = find_existing_file(video_id, quality="audio_m4a")

    return {
        "id": video_id,
        "url": info.get("webpage_url") or clean_url,
        "title": info.get("title") or "Video YouTube",
        "channel": info.get("uploader") or info.get("channel") or "Không rõ kênh",
        "duration": info.get("duration") or 0,
        "view_count": info.get("view_count"),
        "upload_date": info.get("upload_date"),
        "thumbnail": _pick_thumbnail(info),
        "description": (info.get("description") or "")[:320],
        "has_ffmpeg": has_ffmpeg,
        "has_vi_sub": has_vi_sub,
        "has_en_sub": has_en_sub,
        "already_downloaded": existing_video is not None,
        "existing_filename": existing_video.name if existing_video else None,
        "already_downloaded_audio": existing_audio is not None,
        "qualities": _build_quality_options(formats, has_ffmpeg),
    }


def _select_format_string(quality: str, has_ffmpeg: bool) -> tuple[str, list[dict[str, Any]], str | None]:
    """Return (yt-dlp format selector, postprocessors, merge_output_format)."""
    if quality == "audio_mp3":
        if not has_ffmpeg:
            raise ValueError(
                "Cần cài đặt FFmpeg để xuất MP3. Hãy chọn 'Chỉ âm thanh · M4A' hoặc cài FFmpeg."
            )
        return (
            "bestaudio/best",
            [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ],
            None,
        )

    if quality == "audio_m4a":
        return ("bestaudio[ext=m4a]/bestaudio/best", [], None)

    if quality == "best":
        if has_ffmpeg:
            return (
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best[ext=mp4]/best",
                [],
                "mp4",
            )
        return ("best[ext=mp4]/best", [], None)

    if quality.isdigit():
        height = int(quality)
        if has_ffmpeg:
            return (
                f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/"
                f"bestvideo[height<={height}]+bestaudio/"
                f"best[height<={height}][ext=mp4]/best[height<={height}]/best",
                [],
                "mp4",
            )
        return (
            f"best[height<={height}][ext=mp4]/best[height<={height}]/best[ext=mp4]/best",
            [],
            None,
        )

    raise ValueError(f"Tùy chọn chất lượng không hợp lệ: {quality}")


@dataclass
class DownloadTask:
    id: str
    url: str
    title: str
    thumbnail: str | None
    quality: str
    quality_label: str
    subtitle_lang: str | None
    video_id: str | None = None
    status: str = "queued"  # queued | downloading | processing | completed | skipped | cancelled | error
    percent: float = 0.0
    downloaded_bytes: int = 0
    total_bytes: int | None = None
    speed: float | None = None
    eta: int | None = None
    filename: str | None = None
    error: str | None = None
    retry_count: int = 0
    max_retries: int = 5
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class QueueStore:
    """Persist the task queue to queue.json so a refresh/restart can restore it."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def _snapshot_persistable(self, tasks: list[DownloadTask]) -> list[dict[str, Any]]:
        # Persist tasks that can be resumed after restart; drop transient progress fields.
        kept = []
        for t in tasks:
            if t.status == "skipped":
                continue
            if t.status == "completed" and find_existing_file(t.video_id, quality=t.quality) is not None:
                # File still exists -> no need to remember, downloads dir is the source of truth
                continue
            kept.append(t)
        kept.sort(key=lambda t: t.created_at, reverse=True)
        kept = kept[:MAX_PERSISTED_TASKS]
        out = []
        for t in kept:
            d = t.to_dict()
            d["status"] = "queued" if t.status in {"queued", "downloading", "processing"} else t.status
            d["percent"] = 0.0 if t.status in {"queued", "downloading", "processing"} else d["percent"]
            out.append(d)
        return out

    def save(self, tasks: list[DownloadTask]) -> None:
        payload = self._snapshot_persistable(tasks)
        with self._lock:
            try:
                self.path.write_text(
                    json.dumps({"version": 1, "saved_at": time.time(), "tasks": payload},
                               ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except OSError:
                pass  # best effort

    def load(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            tasks = data.get("tasks") if isinstance(data, dict) else None
            if not isinstance(tasks, list):
                return []
            valid = []
            for item in tasks:
                if not isinstance(item, dict):
                    continue
                url = str(item.get("url") or "")
                if not url:
                    continue
                try:
                    validate_youtube_url(url)
                except ValueError:
                    continue
                item["quality"] = str(item.get("quality") or "best")
                item["quality_label"] = str(item.get("quality_label") or "Tốt nhất tự động (MP4)")
                item["title"] = str(item.get("title") or "Video YouTube")
                item["subtitle_lang"] = item.get("subtitle_lang") if item.get("subtitle_lang") in {"vi", "en"} else None
                valid.append(item)
            return valid[:MAX_PERSISTED_TASKS]
        except Exception:
            return []

    def clear(self) -> None:
        with self._lock:
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass


class TaskManager:
    """Thread-safe manager for background yt-dlp download jobs with concurrency cap."""

    def __init__(self, max_concurrent: int = 2, auto_resume: bool = True) -> None:
        self._lock = threading.Lock()
        self._tasks: dict[str, DownloadTask] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._semaphore = threading.Semaphore(max(1, max_concurrent))
        self._store = QueueStore(QUEUE_FILE)
        self._save_lock = threading.Lock()
        if auto_resume:
            self._restore_saved_queue()

    # ----- Persistence -----------------------------------------------------

    def _persist(self) -> None:
        """Persist the queue to disk (skipping transient progress fields)."""
        with self._lock:
            items = list(self._tasks.values())
        # A tiny debounce so progress-hook spam does not hammer the disk every 750ms
        with self._save_lock:
            self._store.save(items)

    def _restore_saved_queue(self) -> None:
        """Reload the saved queue from disk after a refresh/restart of the backend.

        Tasks that were downloading or waiting are re-queued automatically (yt-dlp will
        resume partial files). Finished tasks whose file is still in the downloads dir
        were not persisted at all, so they are simply gone (the files list shows them).
        Tasks that finished with an error are shown again with a "Thử lại" button.
        """
        saved = self._store.load()
        if not saved:
            return
        for item in saved:
            task_id = str(item.get("id") or uuid.uuid4().hex[:10])[:10]
            status = str(item.get("status") or "queued")
            task = DownloadTask(
                id=task_id,
                url=str(item.get("url") or ""),
                title=str(item.get("title") or "Video YouTube"),
                thumbnail=item.get("thumbnail"),
                quality=str(item.get("quality") or "best"),
                quality_label=str(item.get("quality_label") or ""),
                subtitle_lang=item.get("subtitle_lang") if item.get("subtitle_lang") in {"vi", "en"} else None,
                video_id=item.get("video_id") or extract_youtube_id(str(item.get("url") or "")),
                status=status if status in {"completed", "error", "cancelled"} else "queued",
                error=item.get("error") if status in {"error", "cancelled"} else None,
                filename=item.get("filename") if status == "completed" else None,
                created_at=float(item.get("created_at") or time.time()),
                updated_at=time.time(),
            )
            with self._lock:
                # Re-queue any task that was queued/downloading when the app stopped
                if task.status == "queued":
                    cancel_event = threading.Event()
                    self._cancel_events[task_id] = cancel_event
                    self._tasks[task_id] = task
                    worker = threading.Thread(
                        target=self._run_task, args=(task_id, cancel_event), daemon=True
                    )
                    worker.start()
                else:
                    self._tasks[task_id] = task

    def list_tasks(self) -> list[dict[str, Any]]:
        with self._lock:
            items = sorted(
                self._tasks.values(), key=lambda t: t.created_at, reverse=True
            )
            result = [t.to_dict() for t in items]
        self._persist()
        return result

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            task = self._tasks.get(task_id)
            return task.to_dict() if task else None

    def start_download(
        self,
        url: str,
        quality: str = "best",
        quality_label: str = "Tốt nhất tự động (MP4)",
        title: str | None = None,
        thumbnail: str | None = None,
        subtitle_lang: str | None = None,
    ) -> dict[str, Any]:
        _require_yt_dlp()
        clean_url = validate_youtube_url(url)
        has_ffmpeg = is_ffmpeg_available()
        # Validate format choice upfront before queueing
        _select_format_string(quality, has_ffmpeg)

        sub_lang = subtitle_lang if subtitle_lang in {"vi", "en"} else None
        video_id = extract_youtube_id(clean_url)

        # Skip if already downloaded in the active downloads folder
        existing = find_existing_file(video_id, quality=quality)
        if existing is not None:
            task_id = uuid.uuid4().hex[:10]
            task = DownloadTask(
                id=task_id,
                url=clean_url,
                title=(title or existing.stem).strip() or "Video YouTube",
                thumbnail=thumbnail,
                quality=quality,
                quality_label=quality_label,
                subtitle_lang=sub_lang,
                video_id=video_id,
                status="skipped",
                percent=100.0,
                filename=existing.name,
                error="Đã có sẵn trong thư mục tải về — bỏ qua, không tải lại.",
            )
            with self._lock:
                self._tasks[task_id] = task
            self._persist()
            return task.to_dict()

        # Skip duplicate if the exact same video+kind is already queued or downloading
        if video_id:
            is_audio_req = quality.startswith("audio_")
            with self._lock:
                for active in self._tasks.values():
                    if (
                        active.video_id == video_id
                        and active.quality.startswith("audio_") == is_audio_req
                        and active.status in {"queued", "downloading", "processing"}
                    ):
                        return active.to_dict()

        task_id = uuid.uuid4().hex[:10]
        task = DownloadTask(
            id=task_id,
            url=clean_url,
            title=(title or "Đang chuẩn bị...").strip() or "Video YouTube",
            thumbnail=thumbnail,
            quality=quality,
            quality_label=quality_label,
            subtitle_lang=sub_lang,
            video_id=video_id,
        )
        cancel_event = threading.Event()

        with self._lock:
            self._tasks[task_id] = task
            self._cancel_events[task_id] = cancel_event
        self._persist()

        worker = threading.Thread(
            target=self._run_task,
            args=(task_id, cancel_event),
            daemon=True,
        )
        worker.start()
        return task.to_dict()

    def start_batch_download(
        self,
        items: list[dict[str, Any]],
        quality: str = "best",
        quality_label: str = "Tốt nhất tự động (MP4)",
        subtitle_lang: str | None = None,
    ) -> list[dict[str, Any]]:
        if not items:
            raise ValueError("Danh sách tải trống.")
        _require_yt_dlp()
        has_ffmpeg = is_ffmpeg_available()
        _select_format_string(quality, has_ffmpeg)

        created: list[dict[str, Any]] = []
        for item in items[:100]:
            created.append(
                self.start_download(
                    url=str(item.get("url") or ""),
                    quality=quality,
                    quality_label=quality_label,
                    title=item.get("title"),
                    thumbnail=item.get("thumbnail"),
                    subtitle_lang=subtitle_lang,
                )
            )
        return created

    def cancel_task(self, task_id: str) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            cancel_event = self._cancel_events.get(task_id)
            if not task or not cancel_event:
                return False
            if task.status in {"completed", "skipped", "error", "cancelled"}:
                return False
            cancel_event.set()
            task.status = "cancelled"
            task.updated_at = time.time()
            self._persist()
            return True

    def retry_task(self, task_id: str) -> dict[str, Any] | None:
        """Manually restart a failed or cancelled download task."""
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or task.status not in {"error", "cancelled"}:
                return None
            cancel_event = threading.Event()
            self._cancel_events[task_id] = cancel_event
            task.status = "queued"
            task.error = None
            task.speed = None
            task.eta = None
            task.retry_count = 0
            task.updated_at = time.time()
            snapshot = task.to_dict()
            self._persist()

        worker = threading.Thread(
            target=self._run_task,
            args=(task_id, cancel_event),
            daemon=True,
        )
        worker.start()
        return snapshot

    def remove_task(self, task_id: str) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return False
            if task.status in {"queued", "downloading", "processing"}:
                event = self._cancel_events.get(task_id)
                if event:
                    event.set()
            self._tasks.pop(task_id, None)
            self._cancel_events.pop(task_id, None)
        self._persist()
        return True

    def _update(self, task_id: str, **kwargs: Any) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return
            for key, value in kwargs.items():
                setattr(task, key, value)
            task.updated_at = time.time()
            should_persist = "status" in kwargs
        if should_persist:
            self._persist()

    def _run_task(self, task_id: str, cancel_event: threading.Event) -> None:
        # Wait for a download slot so batch jobs (e.g. Top 10) don't overwhelm YouTube CDN
        while not self._semaphore.acquire(timeout=0.3):
            if cancel_event.is_set():
                self._update(task_id, status="cancelled", speed=None, eta=None)
                return

        try:
            if cancel_event.is_set():
                self._update(task_id, status="cancelled", speed=None, eta=None)
                return
            self._execute_download(task_id, cancel_event)
        finally:
            self._semaphore.release()

    def _execute_download(self, task_id: str, cancel_event: threading.Event) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return
            url = task.url
            quality = task.quality
            sub_lang = task.subtitle_lang

        has_ffmpeg = is_ffmpeg_available()
        ffmpeg_path = get_ffmpeg_path()
        fmt_str, postprocessors, merge_fmt = _select_format_string(quality, has_ffmpeg)
        last_filepath: dict[str, str] = {}

        def progress_hook(data: dict[str, Any]) -> None:
            if cancel_event.is_set():
                raise DownloadCancelledError("Đã hủy bởi người dùng.")

            status = data.get("status")
            if status == "downloading":
                total = data.get("total_bytes") or data.get("total_bytes_estimate")
                downloaded = data.get("downloaded_bytes") or 0
                pct = (downloaded / total * 100.0) if total else 0.0
                self._update(
                    task_id,
                    status="downloading",
                    percent=round(min(pct, 99.9), 1),
                    downloaded_bytes=int(downloaded),
                    total_bytes=int(total) if total else None,
                    speed=data.get("speed"),
                    eta=data.get("eta"),
                )
            elif status == "finished":
                fp = data.get("filename")
                if fp:
                    last_filepath["path"] = fp
                self._update(
                    task_id,
                    status="processing",
                    percent=99.5,
                    speed=None,
                    eta=0,
                )

        def postprocessor_hook(data: dict[str, Any]) -> None:
            if cancel_event.is_set():
                raise DownloadCancelledError("Đã hủy bởi người dùng.")
            info_dict = data.get("info_dict") or {}
            fp = info_dict.get("filepath") or info_dict.get("_filename")
            if fp:
                last_filepath["path"] = fp

        target_dir = get_downloads_dir()
        existing_now = find_existing_file(
            extract_youtube_id(url), quality=quality, directory=target_dir
        )
        if existing_now is not None:
            self._update(
                task_id,
                status="skipped",
                percent=100.0,
                filename=existing_now.name,
                speed=None,
                eta=0,
                error="Đã có sẵn trong thư mục tải về — bỏ qua, không tải lại.",
            )
            return

        base_ydl_opts: dict[str, Any] = {
            "format": fmt_str,
            "outtmpl": str(target_dir / "%(title).120B [%(id)s].%(ext)s"),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "continuedl": True,
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [postprocessor_hook],
            "windowsfilenames": True,
            "retries": 10,
            "fragment_retries": 10,
            "extractor_retries": 5,
            "file_access_retries": 3,
            "socket_timeout": 30,
        }

        if merge_fmt:
            base_ydl_opts["merge_output_format"] = merge_fmt
        if postprocessors:
            base_ydl_opts["postprocessors"] = postprocessors
        if ffmpeg_path:
            base_ydl_opts["ffmpeg_location"] = ffmpeg_path
        if sub_lang:
            base_ydl_opts["writesubtitles"] = True
            base_ydl_opts["writeautomaticsub"] = True
            base_ydl_opts["subtitleslangs"] = [sub_lang]
            base_ydl_opts["subtitlesformat"] = "srt/vtt/best"

        self._update(
            task_id,
            status="downloading",
            percent=0.0,
            error=None,
            retry_count=0,
        )

        max_attempts = 5
        for attempt in range(1, max_attempts + 1):
            if cancel_event.is_set():
                self._update(task_id, status="cancelled", speed=None, eta=None)
                return

            ydl_opts = dict(base_ydl_opts)
            if attempt in {2, 3}:
                # Smaller chunk size reduces YouTube CDN 403/range rejections on resume
                ydl_opts["http_chunk_size"] = 10 * 1024 * 1024
            elif attempt >= 4:
                ydl_opts["http_chunk_size"] = 5 * 1024 * 1024

            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    info = ydl.extract_info(url, download=True)
                    if info:
                        title = info.get("title")
                        thumb = _pick_thumbnail(info)
                        final_path: str | None = last_filepath.get("path")
                        requested = info.get("requested_downloads") or []
                        if requested and requested[0].get("filepath"):
                            final_path = requested[0]["filepath"]
                        if not final_path:
                            final_path = ydl.prepare_filename(info)

                        # Handle case where postprocessor changed extension (e.g., to .mp3)
                        final_name = Path(final_path).name if final_path else None
                        if final_path and not Path(final_path).exists():
                            candidate = Path(final_path).with_suffix(
                                ".mp3" if quality == "audio_mp3" else ".mp4"
                            )
                            if candidate.exists():
                                final_name = candidate.name

                        self._update(
                            task_id,
                            title=title or task.title,
                            thumbnail=thumb or task.thumbnail,
                            status="completed",
                            percent=100.0,
                            filename=final_name,
                            speed=None,
                            eta=0,
                            error=None,
                        )
                        return
            except DownloadCancelledError:
                self._update(task_id, status="cancelled", speed=None, eta=None)
                return
            except (DownloadError, Exception) as exc:  # pragma: no cover
                if cancel_event.is_set():
                    self._update(task_id, status="cancelled", speed=None, eta=None)
                    return
                err_text = str(exc)
                if not _is_permanent_error(err_text) and attempt < max_attempts:
                    wait_seconds = min(2 * attempt, 8)
                    next_attempt = attempt + 1
                    self._update(
                        task_id,
                        status="downloading",
                        retry_count=attempt,
                        speed=None,
                        eta=None,
                        error=(
                            f"Tải bị gián đoạn — tự động tải lại lần {next_attempt}/{max_attempts} "
                            f"sau {wait_seconds} giây..."
                        ),
                    )
                    if cancel_event.wait(wait_seconds):
                        self._update(task_id, status="cancelled", speed=None, eta=None)
                        return
                    continue
                self._update(
                    task_id,
                    status="error",
                    retry_count=attempt - 1,
                    error=_human_error(err_text),
                    speed=None,
                    eta=None,
                )
                return


task_manager = TaskManager()
