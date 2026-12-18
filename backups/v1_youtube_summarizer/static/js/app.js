(function () {
  "use strict";

  const state = {
    currentItem: null,
    lastRequest: null,
    transcriptVisible: true,
    activeHistoryId: null,
  };

  const els = {
    form: document.getElementById("summarizeForm"),
    urlInput: document.getElementById("youtubeUrl"),
    clearUrlBtn: document.getElementById("clearUrlBtn"),
    submitBtn: document.getElementById("submitBtn"),
    modeSelect: document.getElementById("modeSelect"),
    styleSelect: document.getElementById("styleSelect"),
    languageSelect: document.getElementById("languageSelect"),
    loadingBanner: document.getElementById("loadingBanner"),
    loadingTitle: document.getElementById("loadingTitle"),
    errorBanner: document.getElementById("errorBanner"),
    errorMessage: document.getElementById("errorMessage"),
    errorActions: document.getElementById("errorActions"),
    welcomeCard: document.getElementById("welcomeCard"),
    resultSection: document.getElementById("resultSection"),
    provenanceBanner: document.getElementById("provenanceBanner"),
    videoThumb: document.getElementById("videoThumb"),
    videoThumbFallback: document.getElementById("videoThumbFallback"),
    metaBadges: document.getElementById("metaBadges"),
    videoTitle: document.getElementById("videoTitle"),
    videoAuthor: document.getElementById("videoAuthor"),
    metaMetrics: document.getElementById("metaMetrics"),
    watchOnYoutubeBtn: document.getElementById("watchOnYoutubeBtn"),
    copySummaryBtn: document.getElementById("copySummaryBtn"),
    downloadMdBtn: document.getElementById("downloadMdBtn"),
    downloadTxtBtn: document.getElementById("downloadTxtBtn"),
    executiveSummary: document.getElementById("executiveSummary"),
    keyTakeawaysList: document.getElementById("keyTakeawaysList"),
    topicTags: document.getElementById("topicTags"),
    hrLearningList: document.getElementById("hrLearningList"),
    highlightsList: document.getElementById("highlightsList"),
    actionItemsList: document.getElementById("actionItemsList"),
    transcriptMetaNote: document.getElementById("transcriptMetaNote"),
    transcriptFilter: document.getElementById("transcriptFilter"),
    toggleTranscriptBtn: document.getElementById("toggleTranscriptBtn"),
    transcriptBody: document.getElementById("transcriptBody"),
    historySidebar: document.getElementById("historySidebar"),
    toggleHistoryBtn: document.getElementById("toggleHistoryBtn"),
    historySearch: document.getElementById("historySearch"),
    historyList: document.getElementById("historyList"),
    clearHistoryBtn: document.getElementById("clearHistoryBtn"),
    statTotal: document.getElementById("statTotal"),
    statGemini: document.getElementById("statGemini"),
    statDemo: document.getElementById("statDemo"),
    toast: document.getElementById("toast"),
  };

  function showToast(message) {
    els.toast.textContent = message;
    els.toast.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => {
      els.toast.classList.add("hidden");
    }, 2600);
  }

  function formatDuration(seconds) {
    const total = Math.max(0, Number(seconds) || 0);
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    if (h > 0) {
      return `${h}h ${m}m`;
    }
    if (m > 0) {
      return `${m}m ${s}s`;
    }
    return `${s}s`;
  }

  function formatDate(isoStr) {
    if (!isoStr) return "";
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return isoStr;
    return d.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function makeBadge(text, cls) {
    const span = document.createElement("span");
    span.className = `badge ${cls}`;
    span.textContent = text;
    return span;
  }

  function setLoading(isLoading, message) {
    els.submitBtn.disabled = isLoading;
    document.querySelectorAll(".sample-demo-btn").forEach((b) => {
      b.disabled = isLoading;
    });
    if (isLoading) {
      els.errorBanner.classList.add("hidden");
      els.loadingTitle.textContent = message || "Extracting captions and generating summary...";
      els.loadingBanner.classList.remove("hidden");
    } else {
      els.loadingBanner.classList.add("hidden");
    }
  }

  function showError(message, canFallbackToDemo) {
    els.errorMessage.textContent = message;
    els.errorActions.innerHTML = "";
    if (canFallbackToDemo && state.lastRequest && state.lastRequest.mode === "gemini") {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-outline btn-sm";
      btn.textContent = "Retry in Demonstration Mode";
      btn.addEventListener("click", () => {
        els.modeSelect.value = "demo";
        runSummarize({ ...state.lastRequest, mode: "demo" });
      });
      els.errorActions.appendChild(btn);
    }
    els.errorBanner.classList.remove("hidden");
  }

  function updateStats(stats) {
    if (!stats) return;
    els.statTotal.textContent = String(stats.total ?? 0);
    els.statGemini.textContent = String(stats.gemini_count ?? 0);
    els.statDemo.textContent = String(stats.demo_count ?? 0);
  }

  function renderList(container, items) {
    container.innerHTML = "";
    if (!items || items.length === 0) {
      const li = document.createElement("li");
      li.textContent = "No items returned.";
      container.appendChild(li);
      return;
    }
    items.forEach((text) => {
      const li = document.createElement("li");
      li.textContent = text;
      container.appendChild(li);
    });
  }

  function renderTranscript(segments, filterText) {
    els.transcriptBody.innerHTML = "";
    const query = (filterText || "").trim().toLowerCase();
    const filtered = (segments || []).filter((seg) =>
      !query ? true : seg.text.toLowerCase().includes(query)
    );

    if (filtered.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state-small";
      empty.textContent = query ? "No transcript lines match your filter." : "No transcript segments available.";
      els.transcriptBody.appendChild(empty);
      return;
    }

    const isLive = state.currentItem && state.currentItem.source_kind === "youtube_live";
    const videoId = state.currentItem ? state.currentItem.video_id : "";

    filtered.forEach((seg) => {
      const row = document.createElement("div");
      row.className = "transcript-row";

      if (isLive && videoId) {
        const link = document.createElement("a");
        link.className = "ts-pill";
        link.href = `https://www.youtube.com/watch?v=${encodeURIComponent(videoId)}&t=${Math.max(0, Math.floor(seg.start))}s`;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = seg.timestamp;
        row.appendChild(link);
      } else {
        const pill = document.createElement("span");
        pill.className = "ts-pill";
        pill.textContent = seg.timestamp;
        row.appendChild(pill);
      }

      const txt = document.createElement("span");
      txt.textContent = seg.text;
      row.appendChild(txt);
      els.transcriptBody.appendChild(row);
    });
  }

  function renderResult(item) {
    state.currentItem = item;
    state.activeHistoryId = item.id;
    els.welcomeCard.classList.add("hidden");
    els.errorBanner.classList.add("hidden");
    els.resultSection.classList.remove("hidden");

    const summary = item.summary || {};
    const isSample = item.source_kind === "offline_sample";
    const isGemini = item.mode_used === "gemini";

    els.provenanceBanner.className = `provenance-bar ${isSample ? "is-sample" : "is-live"}`;
    if (isSample) {
      els.provenanceBanner.textContent =
        `Offline Sample Demo — Summarized from a preloaded HR sample transcript using ${summary.mode_label || "Demonstration Mode"}.`;
    } else {
      const capLabel = item.transcript_type === "auto_generated" ? "auto-generated YouTube captions" : "manual YouTube captions";
      els.provenanceBanner.textContent =
        `Live YouTube Transcript — Extracted ${capLabel} (${item.transcript_language}) and summarized with ${summary.mode_label || item.mode_used}.`;
    }

    if (item.thumbnail_url) {
      els.videoThumb.src = item.thumbnail_url;
      els.videoThumb.classList.remove("hidden");
      els.videoThumbFallback.classList.add("hidden");
    } else {
      els.videoThumb.classList.add("hidden");
      els.videoThumbFallback.classList.remove("hidden");
    }

    els.metaBadges.innerHTML = "";
    els.metaBadges.appendChild(
      makeBadge(isGemini ? `Gemini AI (${item.model_name})` : "Demonstration Mode (No API Key)", isGemini ? "badge-gemini" : "badge-demo")
    );
    els.metaBadges.appendChild(
      makeBadge(
        item.transcript_type === "sample_demo"
          ? "Offline HR Sample"
          : item.transcript_type === "auto_generated"
          ? "Auto Captions"
          : "Manual Captions",
        "badge-neutral"
      )
    );
    if (summary.style_label) {
      els.metaBadges.appendChild(makeBadge(summary.style_label, "badge-id"));
    }

    els.videoTitle.textContent = item.title || "Untitled Video";
    els.videoAuthor.textContent = item.author_name || "";

    els.metaMetrics.innerHTML = "";
    const metrics = [
      `Language: ${item.transcript_language || "N/A"}`,
      `Words: ${item.word_count || 0}`,
      `Duration: ${formatDuration(item.duration_seconds)}`,
      `Saved: ${formatDate(item.created_at)}`,
    ];
    metrics.forEach((m) => {
      const span = document.createElement("span");
      span.textContent = m;
      els.metaMetrics.appendChild(span);
    });

    if (!isSample && item.video_url && item.video_url.startsWith("http")) {
      els.watchOnYoutubeBtn.href = item.video_url;
      els.watchOnYoutubeBtn.classList.remove("hidden");
    } else {
      els.watchOnYoutubeBtn.classList.add("hidden");
    }

    els.executiveSummary.textContent = summary.executive_summary || "";
    renderList(els.keyTakeawaysList, summary.key_takeaways);

    els.topicTags.innerHTML = "";
    (summary.detected_topics || []).forEach((tag) => {
      els.topicTags.appendChild(makeBadge(tag, "badge-neutral"));
    });
    renderList(els.hrLearningList, summary.hr_learning_fit);

    els.highlightsList.innerHTML = "";
    (summary.timestamped_highlights || []).forEach((h) => {
      const li = document.createElement("li");
      li.className = "highlight-item";
      if (!isSample && item.video_id) {
        const a = document.createElement("a");
        a.className = "ts-pill";
        a.href = `https://www.youtube.com/watch?v=${encodeURIComponent(item.video_id)}&t=${Math.max(0, Number(h.seconds) || 0)}s`;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = h.timestamp || "00:00";
        li.appendChild(a);
      } else {
        const span = document.createElement("span");
        span.className = "ts-pill";
        span.textContent = h.timestamp || "00:00";
        li.appendChild(span);
      }
      const txt = document.createElement("span");
      txt.textContent = h.highlight || "";
      li.appendChild(txt);
      els.highlightsList.appendChild(li);
    });

    renderList(els.actionItemsList, summary.action_items);

    els.transcriptMetaNote.textContent = `${(item.transcript_segments || []).length} caption segments · ${item.word_count || 0} words`;
    els.transcriptFilter.value = "";
    renderTranscript(item.transcript_segments || [], "");
  }

  async function loadHistory(query) {
    try {
      const q = encodeURIComponent(query || "");
      const res = await fetch(`/api/history?q=${q}`);
      const data = await res.json();
      if (!res.ok || !data.ok) return;

      updateStats(data.stats);
      els.historyList.innerHTML = "";

      if (!data.items || data.items.length === 0) {
        const empty = document.createElement("div");
        empty.className = "empty-state-small";
        empty.textContent = query ? "No matching history records." : "No summaries saved yet. Summarize a video or try an offline sample demo.";
        els.historyList.appendChild(empty);
        return;
      }

      data.items.forEach((entry) => {
        const card = document.createElement("div");
        card.className = `history-item${state.activeHistoryId === entry.id ? " active" : ""}`;
        card.tabIndex = 0;

        const top = document.createElement("div");
        top.className = "history-item-top";

        const title = document.createElement("p");
        title.className = "history-title";
        title.textContent = entry.title;
        top.appendChild(title);

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "history-delete";
        delBtn.title = "Delete from history";
        delBtn.textContent = "×";
        delBtn.addEventListener("click", async (e) => {
          e.stopPropagation();
          await deleteHistoryItem(entry.id);
        });
        top.appendChild(delBtn);

        const meta = document.createElement("div");
        meta.className = "history-meta";
        meta.appendChild(
          makeBadge(entry.mode_used === "gemini" ? "Gemini" : "Demo", entry.mode_used === "gemini" ? "badge-gemini" : "badge-demo")
        );
        const dateSpan = document.createElement("span");
        dateSpan.textContent = formatDate(entry.created_at);
        meta.appendChild(dateSpan);

        card.appendChild(top);
        card.appendChild(meta);

        card.addEventListener("click", () => openHistoryItem(entry.id));
        card.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            openHistoryItem(entry.id);
          }
        });

        els.historyList.appendChild(card);
      });
    } catch (_err) {
      els.historyList.innerHTML = '<div class="empty-state-small">Could not load history.</div>';
    }
  }

  async function openHistoryItem(id) {
    try {
      const res = await fetch(`/api/history/${id}`);
      const data = await res.json();
      if (!res.ok || !data.ok) {
        showToast(data.error || "Could not load summary.");
        return;
      }
      renderResult(data.item);
      loadHistory(els.historySearch.value);
      els.historySidebar.classList.remove("open");
    } catch (_err) {
      showToast("Failed to load summary from SQLite.");
    }
  }

  async function deleteHistoryItem(id) {
    try {
      const res = await fetch(`/api/history/${id}`, { method: "DELETE" });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        showToast(data.error || "Could not delete item.");
        return;
      }
      if (state.activeHistoryId === id) {
        state.activeHistoryId = null;
        state.currentItem = null;
        els.resultSection.classList.add("hidden");
        els.welcomeCard.classList.remove("hidden");
      }
      updateStats(data.stats);
      loadHistory(els.historySearch.value);
      showToast("Summary deleted.");
    } catch (_err) {
      showToast("Error deleting summary.");
    }
  }

  async function runSummarize(payload) {
    state.lastRequest = payload;
    const isSample = Boolean(payload.sample_id);
    setLoading(
      true,
      isSample
        ? "Running Demonstration Mode on offline HR sample transcript..."
        : "Fetching YouTube captions and generating summary..."
    );

    try {
      const res = await fetch("/api/summarize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        showError(data.error || "Summarization failed.", payload.mode === "gemini");
        return;
      }
      renderResult(data.item);
      updateStats(data.stats);
      loadHistory(els.historySearch.value);
      showToast("Summary saved to SQLite history.");
    } catch (_err) {
      showError("Network error communicating with the local Flask server.", false);
    } finally {
      setLoading(false);
    }
  }

  function buildMarkdownExport(item) {
    const s = item.summary || {};
    const lines = [
      `# ${item.title}`,
      "",
      `- **Project**: Realtime-Vision Learn Fit for Human Resources (CSE-2261)`,
      `- **Source**: ${item.video_url}`,
      `- **Channel**: ${item.author_name}`,
      `- **Transcript Type**: ${item.transcript_type} (${item.transcript_language})`,
      `- **Summarizer**: ${s.mode_label || item.mode_used}`,
      "",
      "## Executive Summary",
      s.executive_summary || "",
      "",
      "## Key Takeaways",
      ...(s.key_takeaways || []).map((x) => `- ${x}`),
      "",
      "## HR & Workplace Learning Fit",
      ...(s.hr_learning_fit || []).map((x) => `- ${x}`),
      "",
      "## Timestamped Highlights",
      ...(s.timestamped_highlights || []).map((h) => `- **[${h.timestamp}]** ${h.highlight}`),
      "",
      "## Action Items",
      ...(s.action_items || []).map((x) => `- ${x}`),
      "",
    ];
    return lines.join("\n");
  }

  function downloadFile(filename, content, mimeType) {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  // Event listeners
  els.form.addEventListener("submit", (e) => {
    e.preventDefault();
    const url = els.urlInput.value.trim();
    if (!url) {
      showError("Please paste a YouTube video URL, or click one of the Offline HR Sample Demo buttons below.", false);
      els.urlInput.focus();
      return;
    }
    runSummarize({
      url,
      mode: els.modeSelect.value,
      style: els.styleSelect.value,
      language: els.languageSelect.value,
    });
  });

  els.clearUrlBtn.addEventListener("click", () => {
    els.urlInput.value = "";
    els.urlInput.focus();
  });

  document.querySelectorAll(".sample-demo-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      runSummarize({
        sample_id: btn.dataset.sampleId,
        mode: els.modeSelect.value === "gemini" ? "gemini" : "demo",
        style: els.styleSelect.value,
        language: "en",
      });
    });
  });

  els.transcriptFilter.addEventListener("input", () => {
    if (!state.currentItem) return;
    renderTranscript(state.currentItem.transcript_segments || [], els.transcriptFilter.value);
  });

  els.toggleTranscriptBtn.addEventListener("click", () => {
    state.transcriptVisible = !state.transcriptVisible;
    els.transcriptBody.classList.toggle("hidden", !state.transcriptVisible);
    els.toggleTranscriptBtn.textContent = state.transcriptVisible ? "Hide Transcript" : "Show Transcript";
  });

  els.copySummaryBtn.addEventListener("click", async () => {
    if (!state.currentItem) return;
    try {
      await navigator.clipboard.writeText(buildMarkdownExport(state.currentItem));
      showToast("Summary copied to clipboard!");
    } catch (_err) {
      showToast("Clipboard permission unavailable; use Export .md instead.");
    }
  });

  els.downloadMdBtn.addEventListener("click", () => {
    if (!state.currentItem) return;
    downloadFile(
      `${state.currentItem.video_id}_summary.md`,
      buildMarkdownExport(state.currentItem),
      "text/markdown;charset=utf-8"
    );
  });

  els.downloadTxtBtn.addEventListener("click", () => {
    if (!state.currentItem) return;
    const lines = (state.currentItem.transcript_segments || []).map(
      (s) => `[${s.timestamp}] ${s.text}`
    );
    downloadFile(
      `${state.currentItem.video_id}_transcript.txt`,
      lines.join("\n"),
      "text/plain;charset=utf-8"
    );
  });

  let searchTimer = null;
  els.historySearch.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      loadHistory(els.historySearch.value);
    }, 200);
  });

  els.clearHistoryBtn.addEventListener("click", async () => {
    if (!window.confirm("Delete all saved summaries from local SQLite history?")) return;
    try {
      const res = await fetch("/api/history/clear", { method: "POST" });
      const data = await res.json();
      if (res.ok && data.ok) {
        state.activeHistoryId = null;
        state.currentItem = null;
        els.resultSection.classList.add("hidden");
        els.welcomeCard.classList.remove("hidden");
        updateStats(data.stats);
        loadHistory("");
        showToast("All history cleared.");
      }
    } catch (_err) {
      showToast("Could not clear history.");
    }
  });

  els.toggleHistoryBtn.addEventListener("click", () => {
    const isOpen = els.historySidebar.classList.toggle("open");
    els.toggleHistoryBtn.setAttribute("aria-expanded", String(isOpen));
  });

  // Initial load
  loadHistory("");
})();
