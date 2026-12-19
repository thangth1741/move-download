(() => {
  const AUTO_SAVE_STORAGE_KEY = "yt_saver_auto_save_v2";

  const state = {
    currentVideo: null,
    pollTimer: null,
    lastCompletedCount: 0,
    isLocal: false,
    defaultDownloadsDir: "",
    autoSaveEnabled: false,
    initializedTaskStates: false,
    seenTaskStatuses: new Map(),
    autoSavedTaskIds: new Set(),
    wasQueueActive: false,
    searchResults: [],
    ffmpegAvailable: false,
  };

  const els = {
    ytdlpPill: document.getElementById("ytdlpPill"),
    ffmpegPill: document.getElementById("ffmpegPill"),
    ffmpegBanner: document.getElementById("ffmpegBanner"),
    downloadsDirLabel: document.getElementById("downloadsDirLabel"),

    modeTabs: document.querySelectorAll(".mode-tab"),
    urlModePanel: document.getElementById("urlModePanel"),
    searchModePanel: document.getElementById("searchModePanel"),

    searchForm: document.getElementById("searchForm"),
    searchInput: document.getElementById("searchInput"),
    searchLimitSelect: document.getElementById("searchLimitSelect"),
    searchQualitySelect: document.getElementById("searchQualitySelect"),
    searchBtn: document.getElementById("searchBtn"),
    searchBtnText: document.querySelector("#searchBtn .btn-text"),
    searchSpinner: document.querySelector("#searchBtn .spinner"),
    searchAutoBtn: document.getElementById("searchAutoBtn"),
    searchAutoBtnText: document.querySelector("#searchAutoBtn .btn-text"),
    searchAutoSpinner: document.querySelector("#searchAutoBtn .spinner"),
    searchStatus: document.getElementById("searchStatus"),
    searchResultsWrap: document.getElementById("searchResultsWrap"),
    selectAllResults: document.getElementById("selectAllResults"),
    searchSummary: document.getElementById("searchSummary"),
    downloadSelectedBtn: document.getElementById("downloadSelectedBtn"),
    searchResultsList: document.getElementById("searchResultsList"),

    dirInput: document.getElementById("dirInput"),
    pickDirBtn: document.getElementById("pickDirBtn"),
    saveDirBtn: document.getElementById("saveDirBtn"),
    resetDirBtn: document.getElementById("resetDirBtn"),
    dirFeedback: document.getElementById("dirFeedback"),
    dirRemoteNote: document.getElementById("dirRemoteNote"),
    autoSaveToggle: document.getElementById("autoSaveToggle"),
    autoSaveLabel: document.getElementById("autoSaveLabel"),
    autoSaveText: document.getElementById("autoSaveText"),
    toastContainer: document.getElementById("toastContainer"),

    lookupForm: document.getElementById("lookupForm"),
    urlInput: document.getElementById("urlInput"),
    pasteBtn: document.getElementById("pasteBtn"),
    lookupBtn: document.getElementById("lookupBtn"),
    lookupBtnText: document.querySelector("#lookupBtn .btn-text"),
    lookupSpinner: document.querySelector("#lookupBtn .spinner"),
    lookupError: document.getElementById("lookupError"),

    previewCard: document.getElementById("previewCard"),
    previewExistingBadge: document.getElementById("previewExistingBadge"),
    previewThumb: document.getElementById("previewThumb"),
    previewDuration: document.getElementById("previewDuration"),
    previewTitle: document.getElementById("previewTitle"),
    previewChannel: document.getElementById("previewChannel"),
    previewViews: document.getElementById("previewViews"),
    previewDateWrap: document.getElementById("previewDateWrap"),
    previewDate: document.getElementById("previewDate"),
    qualitySelect: document.getElementById("qualitySelect"),
    qualityNote: document.getElementById("qualityNote"),
    subtitleSelect: document.getElementById("subtitleSelect"),
    downloadBtn: document.getElementById("downloadBtn"),

    taskCount: document.getElementById("taskCount"),
    taskList: document.getElementById("taskList"),

    fileList: document.getElementById("fileList"),
    refreshFilesBtn: document.getElementById("refreshFilesBtn"),
    openFolderBtn: document.getElementById("openFolderBtn"),
  };

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatDuration(seconds) {
    const s = Math.max(0, Math.floor(Number(seconds) || 0));
    const hrs = Math.floor(s / 3600);
    const mins = Math.floor((s % 3600) / 60);
    const secs = s % 60;
    const pad = (n) => String(n).padStart(2, "0");
    return hrs > 0 ? `${hrs}:${pad(mins)}:${pad(secs)}` : `${mins}:${pad(secs)}`;
  }

  function formatBytes(bytes) {
    if (!bytes || bytes <= 0) return "0 B";
    const units = ["B", "KB", "MB", "GB"];
    let idx = 0;
    let val = bytes;
    while (val >= 1024 && idx < units.length - 1) {
      val /= 1024;
      idx += 1;
    }
    return `${val.toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
  }

  function formatSpeed(bps) {
    if (!bps || bps <= 0) return "";
    return `${formatBytes(bps)}/s`;
  }

  function formatEta(seconds) {
    if (seconds == null || seconds < 0) return "";
    if (seconds === 0) return "0s";
    if (seconds < 60) return `${Math.ceil(seconds)}s`;
    return formatDuration(seconds);
  }

  function formatViews(views) {
    if (views == null) return "Không rõ lượt xem";
    return `${Number(views).toLocaleString("vi-VN")} lượt xem`;
  }

  function formatUploadDate(ymd) {
    if (!ymd || ymd.length !== 8) return "";
    return `${ymd.slice(6, 8)}/${ymd.slice(4, 6)}/${ymd.slice(0, 4)}`;
  }

  function setError(message) {
    if (!message) {
      els.lookupError.classList.add("hidden");
      els.lookupError.textContent = "";
      return;
    }
    els.lookupError.textContent = message;
    els.lookupError.classList.remove("hidden");
  }

  function setLoading(loading) {
    els.lookupBtn.disabled = loading;
    els.lookupBtnText.textContent = loading ? "Đang tải..." : "Phân tích";
    els.lookupSpinner.classList.toggle("hidden", !loading);
  }

  async function apiFetch(url, options = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `Lỗi máy chủ (${res.status})`);
    }
    return data;
  }

  function setDirFeedback(message, kind = "ok") {
    if (!message) {
      els.dirFeedback.classList.add("hidden");
      els.dirFeedback.textContent = "";
      els.dirFeedback.className = "dir-feedback hidden";
      return;
    }
    els.dirFeedback.textContent = message;
    els.dirFeedback.className = `dir-feedback ${kind}`;
  }

  function applyDownloadsDirUI(dir) {
    if (!dir) return;
    els.downloadsDirLabel.textContent = dir;
    els.dirInput.value = dir;
  }

  function triggerBrowserDownload(filename) {
    if (!filename) return;
    const link = document.createElement("a");
    link.href = `/api/files/${encodeURIComponent(filename)}`;
    link.download = filename;
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    setTimeout(() => link.remove(), 1000);
  }

  function showToast(title, body, kind = "ok") {
    if (!els.toastContainer) return;
    const toast = document.createElement("div");
    toast.className = `toast ${kind === "warn" ? "toast-warn" : ""}`;
    toast.innerHTML = `
      <div>
        <div class="toast-title">${escapeHtml(title)}</div>
        <div class="toast-body">${escapeHtml(body)}</div>
      </div>
      <button type="button" class="toast-close" aria-label="Đóng">&times;</button>`;
    const remove = () => {
      toast.style.opacity = "0";
      toast.style.transform = "translateY(-6px)";
      toast.style.transition = "opacity 0.2s ease, transform 0.2s ease";
      setTimeout(() => toast.remove(), 220);
    };
    toast.querySelector(".toast-close").addEventListener("click", remove);
    els.toastContainer.appendChild(toast);
    setTimeout(remove, 14000);
  }

  function playDoneChime() {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      const notes = [523.25, 659.25, 783.99];
      notes.forEach((freq, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.value = freq;
        const start = ctx.currentTime + idx * 0.11;
        gain.gain.setValueAtTime(0.0001, start);
        gain.gain.exponentialRampToValueAtTime(0.09, start + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.26);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(start);
        osc.stop(start + 0.28);
      });
    } catch {
      // ignore audio autoplay restrictions
    }
  }

  function requestBrowserNotifyPermission() {
    try {
      if ("Notification" in window && Notification.permission === "default") {
        Notification.requestPermission().catch(() => {});
      }
    } catch {
      // ignore unsupported browsers
    }
  }

  function notifyQueueFinished(tasks) {
    const completed = tasks.filter((t) => t.status === "completed").length;
    const skipped = tasks.filter((t) => t.status === "skipped").length;
    const failed = tasks.filter((t) => t.status === "error").length;
    const cancelled = tasks.filter((t) => t.status === "cancelled").length;

    const parts = [`Hoàn tất: ${completed}`];
    if (skipped) parts.push(`Đã có sẵn (bỏ qua): ${skipped}`);
    if (failed) parts.push(`Lỗi: ${failed}`);
    if (cancelled) parts.push(`Đã hủy: ${cancelled}`);
    const body = parts.join(" • ");
    const title = failed > 0 ? "Hàng đợi kết thúc (có lỗi)" : "Đã tải xong toàn bộ hàng đợi!";

    showToast(title, body, failed > 0 ? "warn" : "ok");
    playDoneChime();

    try {
      if ("Notification" in window && Notification.permission === "granted") {
        new Notification(`YT Saver — ${title}`, { body });
      }
    } catch {
      // ignore
    }
  }

  function applyLocalMode(isLocal) {
    state.isLocal = Boolean(isLocal);
    els.dirInput.readOnly = !state.isLocal;
    els.pickDirBtn.classList.toggle("hidden", !state.isLocal);
    els.saveDirBtn.classList.toggle("hidden", !state.isLocal);
    els.resetDirBtn.classList.toggle("hidden", !state.isLocal);
    els.openFolderBtn.classList.toggle("hidden", !state.isLocal);
    els.dirRemoteNote.classList.toggle("hidden", state.isLocal);

    // On the host PC, yt-dlp ALREADY saves directly to the chosen folder with NO browser Save As prompt!
    // Triggering a browser download too would pop up a duplicate prompt.
    const savedPref = localStorage.getItem(AUTO_SAVE_STORAGE_KEY);
    state.autoSaveEnabled = savedPref === null ? !state.isLocal : savedPref === "1";
    els.autoSaveToggle.checked = state.autoSaveEnabled;
    if (state.isLocal) {
      els.autoSaveText.textContent = "Tải thêm bản qua trình duyệt";
      els.autoSaveLabel.title =
        "File đã tự động lưu thẳng vào thư mục cấu hình trên máy này (không cần hỏi). Chỉ bật nếu bạn muốn trình duyệt tải thêm 1 bản nữa.";
    } else {
      els.autoSaveText.textContent = "Tự lưu về máy";
      els.autoSaveLabel.title =
        "Tự động tải file về thư mục Downloads của trình duyệt/thiết bị khi hoàn tất";
    }
  }

  async function loadStatus() {
    try {
      const status = await apiFetch("/api/status");
      if (status.yt_dlp_version) {
        els.ytdlpPill.textContent = `yt-dlp: ${status.yt_dlp_version}`;
        els.ytdlpPill.className = "pill pill-ok";
      } else {
        els.ytdlpPill.textContent = "yt-dlp: Chưa cài";
        els.ytdlpPill.className = "pill pill-warn";
      }

      state.ffmpegAvailable = Boolean(status.ffmpeg_available);
      if (status.ffmpeg_available) {
        els.ffmpegPill.textContent = "FFmpeg: Sẵn sàng";
        els.ffmpegPill.className = "pill pill-ok";
        els.ffmpegBanner.classList.add("hidden");
      } else {
        els.ffmpegPill.textContent = "FFmpeg: Chưa cài";
        els.ffmpegPill.className = "pill pill-warn";
        els.ffmpegBanner.classList.remove("hidden");
      }

      // Enable/disable FFmpeg-only batch presets
      Array.from(els.searchQualitySelect.options).forEach((opt) => {
        const needsFfmpeg = opt.value === "audio_mp3";
        opt.disabled = needsFfmpeg && !state.ffmpegAvailable;
      });

      state.defaultDownloadsDir = status.default_downloads_dir || "";
      applyLocalMode(status.is_local);
      applyDownloadsDirUI(status.downloads_dir);
    } catch {
      els.ytdlpPill.textContent = "Không kết nối được backend";
      els.ytdlpPill.className = "pill pill-warn";
    }
  }

  function updateQualityNote() {
    const selected = els.qualitySelect.selectedOptions[0];
    if (!selected) {
      els.qualityNote.textContent = "";
      return;
    }
    els.qualityNote.textContent = selected.dataset.note || "";
  }

  function renderPreview(video) {
    state.currentVideo = video;
    els.previewExistingBadge.classList.toggle("hidden", !video.already_downloaded);
    els.previewThumb.src = video.thumbnail || "";
    els.previewDuration.textContent = formatDuration(video.duration);
    els.previewTitle.textContent = video.title;
    els.previewChannel.textContent = video.channel;
    els.previewViews.textContent = formatViews(video.view_count);

    const formattedDate = formatUploadDate(video.upload_date);
    if (formattedDate) {
      els.previewDate.textContent = formattedDate;
      els.previewDateWrap.classList.remove("hidden");
    } else {
      els.previewDateWrap.classList.add("hidden");
    }

    els.qualitySelect.innerHTML = "";
    (video.qualities || []).forEach((q) => {
      const opt = document.createElement("option");
      opt.value = q.id;
      opt.textContent = q.available ? q.label : `${q.label} (cần FFmpeg)`;
      opt.disabled = !q.available;
      opt.dataset.note = q.note || "";
      els.qualitySelect.appendChild(opt);
    });
    updateQualityNote();

    els.subtitleSelect.innerHTML = `<option value="">Không tải phụ đề</option>`;
    if (video.has_vi_sub) {
      els.subtitleSelect.innerHTML += `<option value="vi">Tiếng Việt (vi)</option>`;
    }
    if (video.has_en_sub) {
      els.subtitleSelect.innerHTML += `<option value="en">Tiếng Anh (en)</option>`;
    }

    els.previewCard.classList.remove("hidden");
  }

  function statusMeta(status) {
    switch (status) {
      case "queued":
        return { label: "Đang chờ", cls: "badge-downloading" };
      case "downloading":
        return { label: "Đang tải", cls: "badge-downloading" };
      case "processing":
        return { label: "Đang xử lý", cls: "badge-processing" };
      case "completed":
        return { label: "Hoàn tất", cls: "badge-completed" };
      case "skipped":
        return { label: "Đã có sẵn", cls: "badge-skipped" };
      case "cancelled":
        return { label: "Đã hủy", cls: "badge-cancelled" };
      default:
        return { label: "Lỗi", cls: "badge-error" };
    }
  }

  function renderTasks(tasks) {
    els.taskCount.textContent = String(tasks.length);
    if (!tasks.length) {
      els.taskList.innerHTML = `
        <div class="empty-state">
          Chưa có tác vụ nào. Dán một liên kết YouTube ở trên để bắt đầu.
        </div>`;
      return;
    }

    const completedCount = tasks.filter(
      (t) => t.status === "completed" || t.status === "skipped"
    ).length;
    if (completedCount !== state.lastCompletedCount) {
      state.lastCompletedCount = completedCount;
      loadFiles();
    }

    const activeCount = tasks.filter(
      (t) => t.status === "queued" || t.status === "downloading" || t.status === "processing"
    ).length;

    // Trigger browser download automatically when an active task finishes
    if (!state.initializedTaskStates) {
      tasks.forEach((t) => state.seenTaskStatuses.set(t.id, t.status));
      state.initializedTaskStates = true;
      state.wasQueueActive = activeCount > 0;
    } else {
      tasks.forEach((t) => {
        const prev = state.seenTaskStatuses.get(t.id);
        state.seenTaskStatuses.set(t.id, t.status);
        const justFinished =
          t.status === "completed" &&
          t.filename &&
          prev !== "completed" &&
          !state.autoSavedTaskIds.has(t.id);
        if (justFinished && state.autoSaveEnabled) {
          state.autoSavedTaskIds.add(t.id);
          triggerBrowserDownload(t.filename);
        }
      });

      // Notify when the entire queue transitions from active -> completely finished
      if (state.wasQueueActive && activeCount === 0 && tasks.length > 0) {
        notifyQueueFinished(tasks);
      }
      state.wasQueueActive = activeCount > 0;
    }

    els.taskList.innerHTML = tasks
      .map((t) => {
        const badge = statusMeta(t.status);
        const isActive =
          t.status === "queued" || t.status === "downloading" || t.status === "processing";
        const pct = Math.max(0, Math.min(100, Number(t.percent) || 0));
        const parts = [`<span>${escapeHtml(t.quality_label)}</span>`, `<span>${pct.toFixed(1)}%</span>`];
        if (t.total_bytes) {
          parts.push(`<span>${formatBytes(t.downloaded_bytes)} / ${formatBytes(t.total_bytes)}</span>`);
        } else if (t.downloaded_bytes) {
          parts.push(`<span>${formatBytes(t.downloaded_bytes)}</span>`);
        }
        if (t.speed && isActive) {
          parts.push(`<span>${formatSpeed(t.speed)}</span>`);
        }
        if (t.eta != null && t.eta > 0 && isActive) {
          parts.push(`<span>Còn ${formatEta(t.eta)}</span>`);
        }

        const thumbHtml = t.thumbnail
          ? `<img class="task-thumb" src="${escapeHtml(t.thumbnail)}" alt="" loading="lazy" />`
          : `<div class="task-thumb"></div>`;

        const actionBtns = [];
        if (isActive) {
          actionBtns.push(
            `<button class="btn btn-danger btn-sm" data-cancel="${escapeHtml(t.id)}">Hủy</button>`
          );
        } else {
          if (
            (t.status === "completed" || t.status === "skipped") &&
            t.filename
          ) {
            actionBtns.push(
              `<a class="btn btn-secondary btn-sm" href="/api/files/${encodeURIComponent(
                t.filename
              )}">Lưu tệp</a>`
            );
          } else if (t.status === "error" || t.status === "cancelled") {
            actionBtns.push(
              `<button class="btn btn-primary btn-sm" data-retry="${escapeHtml(t.id)}">Thử lại</button>`
            );
          }
          actionBtns.push(
            `<button class="btn btn-secondary btn-sm" data-remove="${escapeHtml(t.id)}">Xóa</button>`
          );
        }

        const msgHtml = t.error
          ? `<div class="${
              t.status === "skipped"
                ? "field-note"
                : isActive
                ? "task-retry"
                : "task-error"
            }">${escapeHtml(t.error)}</div>`
          : "";

        return `
          <div class="task-item">
            ${thumbHtml}
            <div class="task-info">
              <div class="task-top">
                <div class="task-title" title="${escapeHtml(t.title)}">${escapeHtml(t.title)}</div>
                <span class="task-badge ${badge.cls}">${badge.label}</span>
              </div>
              <div class="progress-bar">
                <div class="progress-fill ${
                  t.status === "completed"
                    ? "done"
                    : t.status === "skipped"
                    ? "skipped"
                    : ""
                }" style="width: ${pct}%"></div>
              </div>
              <div class="task-meta">${parts.join("")}</div>
              ${msgHtml}
            </div>
            <div class="task-actions">${actionBtns.join("")}</div>
          </div>`;
      })
      .join("");
  }

  function renderFiles(files) {
    if (!files.length) {
      els.fileList.innerHTML = `<div class="empty-state">Chưa có tệp nào trong thư mục tải xuống.</div>`;
      return;
    }

    els.fileList.innerHTML = files
      .map((f) => {
        const dt = new Date(f.modified_at * 1000).toLocaleString("vi-VN");
        return `
          <div class="file-item">
            <div class="file-info">
              <div class="file-name" title="${escapeHtml(f.name)}">${escapeHtml(f.name)}</div>
              <div class="file-meta">
                <span class="file-ext">${escapeHtml(f.ext)}</span>
                ${formatBytes(f.size)} • ${escapeHtml(dt)}
              </div>
            </div>
            <div class="file-actions">
              <a class="btn btn-secondary btn-sm" href="/api/files/${encodeURIComponent(f.name)}">Tải về máy</a>
              <button class="btn btn-danger btn-sm" data-delete-file="${escapeHtml(f.name)}">Xóa</button>
            </div>
          </div>`;
      })
      .join("");
  }

  async function loadTasks() {
    try {
      const data = await apiFetch("/api/tasks");
      renderTasks(data.tasks || []);
    } catch {
      // ignore transient polling errors
    }
  }

  async function loadFiles() {
    try {
      const data = await apiFetch("/api/files");
      renderFiles(data.files || []);
      if (data.downloads_dir && document.activeElement !== els.dirInput) {
        applyDownloadsDirUI(data.downloads_dir);
      }
    } catch {
      // ignore transient errors
    }
  }

  els.pasteBtn.addEventListener("click", async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        els.urlInput.value = text.trim();
        els.urlInput.focus();
      }
    } catch {
      els.urlInput.focus();
    }
  });

  els.qualitySelect.addEventListener("change", updateQualityNote);

  els.lookupForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const url = els.urlInput.value.trim();
    if (!url) return;

    setError("");
    setLoading(true);
    try {
      const video = await apiFetch("/api/info", {
        method: "POST",
        body: JSON.stringify({ url }),
      });
      renderPreview(video);
    } catch (err) {
      els.previewCard.classList.add("hidden");
      state.currentVideo = null;
      setError(err.message || "Không thể phân tích đường dẫn YouTube này.");
    } finally {
      setLoading(false);
    }
  });

  els.downloadBtn.addEventListener("click", async () => {
    if (!state.currentVideo) return;
    const selectedOpt = els.qualitySelect.selectedOptions[0];
    if (!selectedOpt) return;

    setError("");
    els.downloadBtn.disabled = true;
    requestBrowserNotifyPermission();
    try {
      const task = await apiFetch("/api/download", {
        method: "POST",
        body: JSON.stringify({
          url: state.currentVideo.url,
          quality: selectedOpt.value,
          quality_label: selectedOpt.textContent,
          title: state.currentVideo.title,
          thumbnail: state.currentVideo.thumbnail,
          subtitle_lang: els.subtitleSelect.value || null,
        }),
      });
      if (task.status === "skipped") {
        showToast(
          "Video đã có sẵn",
          `"${state.currentVideo.title}" đã nằm trong thư mục tải về nên không tải lại.`,
          "ok"
        );
      }
      await loadTasks();
    } catch (err) {
      setError(err.message || "Không thể bắt đầu tải xuống.");
    } finally {
      els.downloadBtn.disabled = false;
    }
  });

  els.taskList.addEventListener("click", async (e) => {
    const cancelId = e.target.getAttribute("data-cancel");
    if (cancelId) {
      await apiFetch(`/api/tasks/${encodeURIComponent(cancelId)}/cancel`, {
        method: "POST",
      }).catch(() => {});
      await loadTasks();
      return;
    }

    const retryId = e.target.getAttribute("data-retry");
    if (retryId) {
      state.autoSavedTaskIds.delete(retryId);
      await apiFetch(`/api/tasks/${encodeURIComponent(retryId)}/retry`, {
        method: "POST",
      }).catch((err) => setError(err.message || "Không thể tải lại tác vụ."));
      await loadTasks();
      return;
    }

    const removeId = e.target.getAttribute("data-remove");
    if (removeId) {
      await apiFetch(`/api/tasks/${encodeURIComponent(removeId)}`, {
        method: "DELETE",
      }).catch(() => {});
      await loadTasks();
    }
  });

  els.fileList.addEventListener("click", async (e) => {
    const filename = e.target.getAttribute("data-delete-file");
    if (!filename) return;
    if (!window.confirm(`Xóa tệp "${filename}" khỏi thư mục tải xuống?`)) return;
    try {
      await apiFetch(`/api/files/${encodeURIComponent(filename)}`, {
        method: "DELETE",
      });
      await loadFiles();
    } catch (err) {
      setError(err.message || "Không xóa được tệp.");
    }
  });

  els.autoSaveToggle.addEventListener("change", () => {
    state.autoSaveEnabled = els.autoSaveToggle.checked;
    localStorage.setItem(AUTO_SAVE_STORAGE_KEY, state.autoSaveEnabled ? "1" : "0");
  });

  els.refreshFilesBtn.addEventListener("click", loadFiles);
  els.openFolderBtn.addEventListener("click", async () => {
    try {
      await apiFetch("/api/open-folder", { method: "POST" });
    } catch (err) {
      setError(err.message || "Không mở được thư mục tải xuống.");
    }
  });

  function setDirButtonsDisabled(disabled) {
    els.pickDirBtn.disabled = disabled;
    els.saveDirBtn.disabled = disabled;
    els.resetDirBtn.disabled = disabled;
  }

  els.saveDirBtn.addEventListener("click", async () => {
    const path = els.dirInput.value.trim();
    if (!path) {
      setDirFeedback("Vui lòng nhập đường dẫn thư mục tải về.", "err");
      return;
    }
    setDirButtonsDisabled(true);
    setDirFeedback("");
    try {
      const data = await apiFetch("/api/settings/downloads-dir", {
        method: "POST",
        body: JSON.stringify({ path }),
      });
      applyDownloadsDirUI(data.downloads_dir);
      setDirFeedback(`Đã lưu thư mục tải về: ${data.downloads_dir}`, "ok");
      await loadFiles();
    } catch (err) {
      setDirFeedback(err.message || "Không thể thay đổi thư mục tải về.", "err");
    } finally {
      setDirButtonsDisabled(false);
    }
  });

  els.dirInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && state.isLocal) {
      e.preventDefault();
      els.saveDirBtn.click();
    }
  });

  els.pickDirBtn.addEventListener("click", async () => {
    setDirButtonsDisabled(true);
    setDirFeedback("Đang mở hộp thoại chọn thư mục trên máy...", "ok");
    try {
      const data = await apiFetch("/api/settings/pick-folder", { method: "POST" });
      if (data.cancelled || !data.downloads_dir) {
        setDirFeedback("");
        return;
      }
      applyDownloadsDirUI(data.downloads_dir);
      setDirFeedback(`Đã chuyển thư mục tải về: ${data.downloads_dir}`, "ok");
      await loadFiles();
    } catch (err) {
      setDirFeedback(err.message || "Không thể mở hộp thoại chọn thư mục.", "err");
    } finally {
      setDirButtonsDisabled(false);
    }
  });

  els.resetDirBtn.addEventListener("click", async () => {
    setDirButtonsDisabled(true);
    setDirFeedback("");
    try {
      const data = await apiFetch("/api/settings/downloads-dir/reset", { method: "POST" });
      applyDownloadsDirUI(data.downloads_dir);
      setDirFeedback(`Đã đặt lại về thư mục mặc định: ${data.downloads_dir}`, "ok");
      await loadFiles();
    } catch (err) {
      setDirFeedback(err.message || "Không thể đặt lại thư mục.", "err");
    } finally {
      setDirButtonsDisabled(false);
    }
  });

  // Mode tabs switcher
  els.modeTabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const mode = tab.getAttribute("data-mode");
      els.modeTabs.forEach((t) => {
        const active = t === tab;
        t.classList.toggle("active", active);
        t.setAttribute("aria-selected", active ? "true" : "false");
      });
      els.urlModePanel.classList.toggle("hidden", mode !== "url");
      els.searchModePanel.classList.toggle("hidden", mode !== "search");
    });
  });

  function setSearchStatus(message, kind = "ok") {
    if (!message) {
      els.searchStatus.className = "alert hidden";
      els.searchStatus.textContent = "";
      return;
    }
    els.searchStatus.textContent = message;
    els.searchStatus.className = `alert ${kind === "err" ? "alert-error" : "alert-ok"}`;
  }

  function updateSearchAutoLabel() {
    const n = Number(els.searchLimitSelect.value) || 10;
    els.searchAutoBtnText.textContent = `Tìm & tự tải Top ${n}`;
  }

  function setSearchLoading(loading, autoMode = false) {
    els.searchBtn.disabled = loading;
    els.searchAutoBtn.disabled = loading;
    els.downloadSelectedBtn.disabled = loading;
    els.searchSpinner.classList.toggle("hidden", !(loading && !autoMode));
    els.searchAutoSpinner.classList.toggle("hidden", !(loading && autoMode));
    els.searchBtnText.textContent = loading && !autoMode ? "Đang tìm..." : "Tìm kiếm";
    if (loading && autoMode) {
      els.searchAutoBtnText.textContent = "Đang tìm & xếp hàng...";
    } else {
      updateSearchAutoLabel();
    }
  }

  function updateSearchSelectionSummary() {
    const checks = Array.from(els.searchResultsList.querySelectorAll(".result-check"));
    const selectedCount = checks.filter((c) => c.checked).length;
    els.searchSummary.textContent = `Đã chọn ${selectedCount}/${checks.length} kết quả`;
    els.selectAllResults.checked = checks.length > 0 && selectedCount === checks.length;
    els.downloadSelectedBtn.disabled = selectedCount === 0;
  }

  function renderSearchResults(results) {
    state.searchResults = results || [];
    if (!state.searchResults.length) {
      els.searchResultsWrap.classList.add("hidden");
      els.searchResultsList.innerHTML = "";
      return;
    }

    els.searchResultsList.innerHTML = state.searchResults
      .map((item, idx) => {
        const thumb = item.thumbnail
          ? `<img src="${escapeHtml(item.thumbnail)}" alt="" loading="lazy" />`
          : "";
        const dur = item.duration ? `<span class="duration-badge">${formatDuration(item.duration)}</span>` : "";
        const existingBadge = item.already_downloaded
          ? `<span class="result-existing-badge">✓ Đã tải</span>`
          : "";
        return `
          <div class="result-item">
            <input type="checkbox" class="result-check" data-idx="${idx}" ${
              item.already_downloaded ? "" : "checked"
            } />
            <span class="result-rank">#${idx + 1}</span>
            <div class="result-thumb-wrap">
              ${thumb}
              ${dur}
            </div>
            <div class="result-info">
              <div class="result-title" title="${escapeHtml(item.title)}">${escapeHtml(item.title)}${existingBadge}</div>
              <div class="result-meta">
                <span>${escapeHtml(item.channel)}</span>
                <span>•</span>
                <span>${formatViews(item.view_count)}</span>
              </div>
            </div>
            <button type="button" class="btn btn-secondary btn-sm" data-inspect-url="${escapeHtml(item.url)}">
              Chi tiết
            </button>
          </div>`;
      })
      .join("");

    els.searchResultsWrap.classList.remove("hidden");
    updateSearchSelectionSummary();
  }

  async function enqueueBatch(items) {
    if (!items.length) {
      setSearchStatus("Hãy chọn ít nhất 1 video để tải.", "err");
      return;
    }
    requestBrowserNotifyPermission();
    const selectedOpt = els.searchQualitySelect.selectedOptions[0];
    const quality = selectedOpt ? selectedOpt.value : "best";
    const qualityLabel = selectedOpt ? selectedOpt.textContent : "Tốt nhất tự động (MP4)";

    const data = await apiFetch("/api/download/batch", {
      method: "POST",
      body: JSON.stringify({
        items: items.map((it) => ({
          url: it.url,
          title: it.title,
          thumbnail: it.thumbnail,
        })),
        quality,
        quality_label: qualityLabel,
      }),
    });
    const skipped = Number(data.skipped) || 0;
    const queued = Number(data.queued) || 0;
    if (queued === 0 && skipped > 0) {
      const msg = `Tất cả ${skipped} video đều đã có sẵn trong thư mục tải về — không tải lại.`;
      setSearchStatus(msg, "ok");
      showToast("Không có video mới cần tải", msg, "ok");
    } else if (skipped > 0) {
      setSearchStatus(
        `Đã thêm ${queued} video mới vào hàng đợi, bỏ qua ${skipped} video đã có sẵn (tải song song tối đa 2, tự retry khi lỗi).`,
        "ok"
      );
    } else {
      setSearchStatus(
        `Đã thêm ${queued} video vào hàng đợi tải xuống (tải song song tối đa 2 video, tự thử lại khi lỗi).`,
        "ok"
      );
    }
    await loadTasks();
  }

  async function runKeywordSearch(autoDownload = false) {
    const query = els.searchInput.value.trim();
    const limit = Number(els.searchLimitSelect.value) || 10;
    if (!query) {
      setSearchStatus("Vui lòng nhập từ khóa tìm kiếm.", "err");
      els.searchInput.focus();
      return;
    }

    setSearchStatus("");
    setSearchLoading(true, autoDownload);
    try {
      const data = await apiFetch("/api/search", {
        method: "POST",
        body: JSON.stringify({ query, limit }),
      });
      const results = data.results || [];
      renderSearchResults(results);
      if (!results.length) {
        setSearchStatus(`Không tìm thấy video phù hợp với "${query}".`, "err");
        return;
      }
      if (autoDownload) {
        await enqueueBatch(results);
      } else {
        setSearchStatus(`Đã tìm thấy ${results.length} kết quả hàng đầu cho "${query}".`, "ok");
      }
    } catch (err) {
      setSearchStatus(err.message || "Không thể tìm kiếm trên YouTube.", "err");
    } finally {
      setSearchLoading(false, autoDownload);
    }
  }

  els.searchLimitSelect.addEventListener("change", updateSearchAutoLabel);
  els.searchForm.addEventListener("submit", (e) => {
    e.preventDefault();
    runKeywordSearch(false);
  });
  els.searchAutoBtn.addEventListener("click", () => runKeywordSearch(true));

  els.selectAllResults.addEventListener("change", () => {
    const checked = els.selectAllResults.checked;
    els.searchResultsList.querySelectorAll(".result-check").forEach((el) => {
      el.checked = checked;
    });
    updateSearchSelectionSummary();
  });

  els.searchResultsList.addEventListener("change", (e) => {
    if (e.target.classList.contains("result-check")) {
      updateSearchSelectionSummary();
    }
  });

  els.searchResultsList.addEventListener("click", (e) => {
    const inspectUrl = e.target.getAttribute("data-inspect-url");
    if (!inspectUrl) return;
    // Switch to single URL tab and fetch full preview
    els.modeTabs[0].click();
    els.urlInput.value = inspectUrl;
    els.lookupForm.requestSubmit();
  });

  els.downloadSelectedBtn.addEventListener("click", async () => {
    const selected = [];
    els.searchResultsList.querySelectorAll(".result-check:checked").forEach((el) => {
      const idx = Number(el.getAttribute("data-idx"));
      if (state.searchResults[idx]) {
        selected.push(state.searchResults[idx]);
      }
    });
    els.downloadSelectedBtn.disabled = true;
    try {
      await enqueueBatch(selected);
    } catch (err) {
      setSearchStatus(err.message || "Không thể xếp hàng tải xuống.", "err");
    } finally {
      updateSearchSelectionSummary();
    }
  });

  // Init
  loadStatus();
  loadTasks();
  loadFiles();
  state.pollTimer = setInterval(loadTasks, 750);
})();
