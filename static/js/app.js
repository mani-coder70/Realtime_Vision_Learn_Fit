(function () {
  "use strict";

  const state = {
    currentItem: null,
    lastRequest: null,
    lastMetadata: null,
    geminiConfigured: false,
    transcriptVisible: true,
    activeHistoryId: null,
    userPickedMode: false,
  };

  const CATEGORY_INFO = {
    youtube_video: { label: "YouTube Video", badge: "badge-id", fallback: "VIDEO" },
    yoga_video: { label: "Yoga Video", badge: "badge-yoga", fallback: "YOGA" },
    news_article: { label: "News Article", badge: "badge-news", fallback: "NEWS" },
    social_post: { label: "Social Media Post", badge: "badge-web", fallback: "SOCIAL" },
    webpage: { label: "Web Page", badge: "badge-web", fallback: "WEB" },
  };

  const LANG_NAMES = { en: "English", hi: "Hindi", te: "Telugu", ta: "Tamil" };
  const METHOD_LABELS = {
    method_1_captions: "Method 1: Captions",
    method_2_multimodal: "Method 2: Video & Audio",
    method_2_speech_to_text: "Method 2: Audio Speech-to-Text",
    uploaded_video: "Uploaded Video",
    manual_transcript: "Pasted Transcript",
    web_extraction: "Web Article/Page",
    offline_sample: "Sample Only",
  };

  function sanitizeDisplayLabel(value) {
    if (!value) return "";
    return String(value)
      .replace(/Google\s+Gemini\s+AI/gi, "Cloud Analysis Engine")
      .replace(/Google\s+Gemini/gi, "Cloud Engine")
      .replace(/Gemini\s+AI\s+Mode/gi, "Cloud Engine Mode")
      .replace(/Gemini\s+AI/gi, "Cloud Engine")
      .replace(/GEMINI_API_KEY/g, "Cloud API key")
      .replace(/Google\s+AI\s+Studio/gi, "cloud developer console")
      .replace(/\bgemini-[a-z0-9.-]+/gi, "Cloud Engine")
      .replace(/\bGemini\b/gi, "Cloud Engine")
      .replace(/\bAI\b/g, "Smart");
  }

  const els = {
    apiStatusPill: document.getElementById("apiStatusPill"),
    apiStatusText: document.getElementById("apiStatusText"),
    geminiGuideCard: document.getElementById("geminiGuideCard"),
    geminiReasonText: document.getElementById("geminiReasonText"),
    openGeminiGuideBtn: document.getElementById("openGeminiGuideBtn"),
    testGeminiBtn: document.getElementById("testGeminiBtn"),
    refreshStatusBtn: document.getElementById("refreshStatusBtn"),
    closeGuideBtn: document.getElementById("closeGuideBtn"),
    form: document.getElementById("summarizeForm"),
    urlInput: document.getElementById("youtubeUrl"),
    clearUrlBtn: document.getElementById("clearUrlBtn"),
    submitBtn: document.getElementById("submitBtn"),
    modeBtnDemo: document.getElementById("modeBtnDemo"),
    modeBtnGemini: document.getElementById("modeBtnGemini"),
    modeCalloutBanner: document.getElementById("modeCalloutBanner"),
    demoStrip: document.getElementById("demoStrip"),
    modeSelect: document.getElementById("modeSelect"),
    styleSelect: document.getElementById("styleSelect"),
    languageSelect: document.getElementById("languageSelect"),
    quickUploadBtn: document.getElementById("quickUploadBtn"),
    quickPasteBtn: document.getElementById("quickPasteBtn"),
    loadingBanner: document.getElementById("loadingBanner"),
    loadingTitle: document.getElementById("loadingTitle"),
    errorBanner: document.getElementById("errorBanner"),
    errorMessage: document.getElementById("errorMessage"),
    errorActions: document.getElementById("errorActions"),
    recoveryCard: document.getElementById("recoveryCard"),
    recoveryTitle: document.getElementById("recoveryTitle"),
    recoveryDetail: document.getElementById("recoveryDetail"),
    recoveryMetaPreview: document.getElementById("recoveryMetaPreview"),
    recoveryThumb: document.getElementById("recoveryThumb"),
    recoveryVideoTitle: document.getElementById("recoveryVideoTitle"),
    recoveryChannel: document.getElementById("recoveryChannel"),
    recoverySpokenLang: document.getElementById("recoverySpokenLang"),
    recoveryWorkflowBox: document.getElementById("recoveryWorkflowBox"),
    recoveryWorkflowList: document.getElementById("recoveryWorkflowList"),
    recoveryMissingConfigBox: document.getElementById("recoveryMissingConfigBox"),
    recoveryOpenSetupBtn: document.getElementById("recoveryOpenSetupBtn"),
    recoveryRefreshRetryBtn: document.getElementById("recoveryRefreshRetryBtn"),
    recoverySwitchDemoBtn: document.getElementById("recoverySwitchDemoBtn"),
    optUploadBtn: document.getElementById("optUploadBtn"),
    optPasteBtn: document.getElementById("optPasteBtn"),
    optInfoBtn: document.getElementById("optInfoBtn"),
    optRetryBtn: document.getElementById("optRetryBtn"),
    uploadVideoForm: document.getElementById("uploadVideoForm"),
    uploadGeminiNote: document.getElementById("uploadGeminiNote"),
    uploadVideoTitle: document.getElementById("uploadVideoTitle"),
    uploadAudioLanguage: document.getElementById("uploadAudioLanguage"),
    uploadVideoFile: document.getElementById("uploadVideoFile"),
    uploadPermissionCheck: document.getElementById("uploadPermissionCheck"),
    uploadSubmitBtn: document.getElementById("uploadSubmitBtn"),
    pasteTranscriptForm: document.getElementById("pasteTranscriptForm"),
    pasteTitleInput: document.getElementById("pasteTitleInput"),
    pasteTranscriptArea: document.getElementById("pasteTranscriptArea"),
    pasteSubmitBtn: document.getElementById("pasteSubmitBtn"),
    videoInfoOnlyPanel: document.getElementById("videoInfoOnlyPanel"),
    infoAvailabilityNote: document.getElementById("infoAvailabilityNote"),
    infoTitle: document.getElementById("infoTitle"),
    infoChannel: document.getElementById("infoChannel"),
    infoDescription: document.getElementById("infoDescription"),
    infoWatchLink: document.getElementById("infoWatchLink"),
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
    newsMetaCard: document.getElementById("newsMetaCard"),
    newsHeadline: document.getElementById("newsHeadline"),
    newsPublisher: document.getElementById("newsPublisher"),
    newsDate: document.getElementById("newsDate"),
    newsAuthor: document.getElementById("newsAuthor"),
    yogaSection: document.getElementById("yogaSection"),
    yogaFrameStatus: document.getElementById("yogaFrameStatus"),
    yogaPosesGrid: document.getElementById("yogaPosesGrid"),
    yogaVisualList: document.getElementById("yogaVisualList"),
    yogaStepsList: document.getElementById("yogaStepsList"),
    yogaCuesList: document.getElementById("yogaCuesList"),
    executiveSummary: document.getElementById("executiveSummary"),
    summaryHeading: document.getElementById("summaryHeading"),
    simpleExplanationHeading: document.getElementById("simpleExplanationHeading"),
    simpleExplanation: document.getElementById("simpleExplanation"),
    techConceptsCard: document.getElementById("techConceptsCard"),
    techConceptsGrid: document.getElementById("techConceptsGrid"),
    multimodalObsSection: document.getElementById("multimodalObsSection"),
    visualObsList: document.getElementById("visualObsList"),
    spokenObsList: document.getElementById("spokenObsList"),
    keyTakeawaysList: document.getElementById("keyTakeawaysList"),
    mainConclusion: document.getElementById("mainConclusion"),
    topicTags: document.getElementById("topicTags"),
    highlightsHeading: document.getElementById("highlightsHeading"),
    hrLearningList: document.getElementById("hrLearningList"),
    highlightsList: document.getElementById("highlightsList"),
    actionItemsList: document.getElementById("actionItemsList"),
    translatedTranscriptCard: document.getElementById("translatedTranscriptCard"),
    translatedHeading: document.getElementById("translatedHeading"),
    translatedMetaNote: document.getElementById("translatedMetaNote"),
    translatedFilter: document.getElementById("translatedFilter"),
    translatedBody: document.getElementById("translatedBody"),
    sourceTextHeading: document.getElementById("sourceTextHeading"),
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
    if (total === 0) return "Article / Text";
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    if (h > 0) return `${h}h ${m}m`;
    if (m > 0) return `${m}m ${s}s`;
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

  function makeTimestampNode(label, seconds, isLiveYouTube, videoId) {
    if (isLiveYouTube && videoId) {
      const a = document.createElement("a");
      a.className = "ts-pill";
      a.href = `https://www.youtube.com/watch?v=${encodeURIComponent(videoId)}&t=${Math.max(0, Number(seconds) || 0)}s`;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = label || "00:00";
      return a;
    }
    const span = document.createElement("span");
    span.className = "ts-pill";
    span.textContent = label || "00:00";
    return span;
  }

  function setLoading(isLoading, message) {
    els.submitBtn.disabled = isLoading;
    els.uploadSubmitBtn.disabled = isLoading;
    els.pasteSubmitBtn.disabled = isLoading;
    document.querySelectorAll(".sample-demo-btn").forEach((b) => {
      b.disabled = isLoading;
    });
    if (isLoading) {
      els.errorBanner.classList.add("hidden");
      els.loadingTitle.textContent = message || "Extracting accessible content and generating analysis...";
      els.loadingBanner.classList.remove("hidden");
    } else {
      els.loadingBanner.classList.add("hidden");
    }
  }

  function syncModeUi(modeValue) {
    const val = (modeValue || els.modeSelect.value || "demo").toLowerCase();
    els.modeSelect.value = val;
    const isDemoActive = val === "demo" || (val === "auto" && !state.geminiConfigured);
    els.modeBtnDemo.classList.toggle("active", isDemoActive);
    els.modeBtnGemini.classList.toggle("active", !isDemoActive);

    if (isDemoActive) {
      els.modeCalloutBanner.className = "mode-callout is-demo";
      els.modeCalloutBanner.textContent =
        "MODE 1 (DEMO MODE): Works without a Cloud API key. Click any DEMO / SAMPLE preview button below, or analyze accessible links/text locally. All Demo outputs are clearly marked DEMO / SAMPLE.";
    } else if (state.geminiConfigured) {
      els.modeCalloutBanner.className = "mode-callout is-gemini";
      els.modeCalloutBanner.textContent =
        "MODE 2 (CLOUD ENGINE MODE): Live analysis active using your private .env key. Supports English, Hindi, Telugu, and Tamil output for YouTube, Yoga, News, and Web links.";
    } else {
      els.modeCalloutBanner.className = "mode-callout is-demo";
      els.modeCalloutBanner.textContent =
        "MODE 2 (CLOUD ENGINE MODE) selected, but your Cloud API key is not set in .env yet. Add your key in .env or switch to MODE 1 (DEMO MODE).";
    }
  }

  function switchToDemoMode(toastMessage) {
    state.userPickedMode = true;
    syncModeUi("demo");
    els.errorBanner.classList.add("hidden");
    els.recoveryCard.classList.add("hidden");
    if (els.demoStrip) {
      els.demoStrip.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    showToast(toastMessage || "Switched to Mode 1: Demo Mode (no API key needed). Click any DEMO / SAMPLE button below.");
  }

  function showError(message, canFallbackToDemo) {
    els.errorMessage.textContent = sanitizeDisplayLabel(message);
    els.errorActions.innerHTML = "";
    const wasGeminiAttempt =
      canFallbackToDemo ||
      (state.lastRequest && (state.lastRequest.mode === "gemini" || state.lastRequest.mode === "auto"));

    if (wasGeminiAttempt) {
      const switchBtn = document.createElement("button");
      switchBtn.type = "button";
      switchBtn.className = "btn btn-primary btn-sm";
      switchBtn.textContent = "Switch to Demo Mode";
      switchBtn.addEventListener("click", () => {
        switchToDemoMode("Switched to Demo Mode. Choose any DEMO / SAMPLE preview below.");
      });
      els.errorActions.appendChild(switchBtn);

      if (state.lastRequest && state.lastRequest.url) {
        const retryDemoBtn = document.createElement("button");
        retryDemoBtn.type = "button";
        retryDemoBtn.className = "btn btn-outline btn-sm";
        retryDemoBtn.textContent = "Retry Link in Demo Mode";
        retryDemoBtn.addEventListener("click", () => {
          state.userPickedMode = true;
          syncModeUi("demo");
          runSummarize({ ...state.lastRequest, mode: "demo" });
        });
        els.errorActions.appendChild(retryDemoBtn);
      }
    }
    els.errorBanner.classList.remove("hidden");
  }

  function selectFallbackPanel(panelName) {
    [els.optUploadBtn, els.optPasteBtn, els.optInfoBtn].forEach((b) => b.classList.remove("active"));
    [els.uploadVideoForm, els.pasteTranscriptForm, els.videoInfoOnlyPanel].forEach((p) => p.classList.add("hidden"));

    if (panelName === "upload") {
      els.optUploadBtn.classList.add("active");
      els.uploadVideoForm.classList.remove("hidden");
      els.uploadGeminiNote.textContent = state.geminiConfigured
        ? "Cloud Engine Mode is ready (frames + audio). In Demonstration Mode, free local Speech-to-Text recognizes Hindi, English, Telugu, or Tamil audio."
        : "Free Speech-to-Text is ready (no API key required): choose the spoken audio language below to recognize Hindi, English, Telugu, or Tamil audio.";
    } else if (panelName === "paste") {
      els.optPasteBtn.classList.add("active");
      els.pasteTranscriptForm.classList.remove("hidden");
      els.pasteTranscriptArea.focus();
    } else if (panelName === "info") {
      els.optInfoBtn.classList.add("active");
      els.videoInfoOnlyPanel.classList.remove("hidden");
    }
  }

  function showRecoveryScreen(data, initialPanel) {
    const meta = data.metadata || {};
    state.lastMetadata = meta;
    els.errorBanner.classList.add("hidden");
    els.welcomeCard.classList.add("hidden");
    els.resultSection.classList.add("hidden");
    els.recoveryCard.classList.remove("hidden");

    els.recoveryTitle.textContent = sanitizeDisplayLabel(data.error) || "Captions are unavailable for this video. Choose another available analysis method.";
    els.recoveryDetail.textContent = sanitizeDisplayLabel(data.detail_reason);

    if (data.is_social_fallback) {
      els.recoveryMetaPreview.classList.add("hidden");
      els.optInfoBtn.classList.add("hidden");
      els.optRetryBtn.classList.add("hidden");
      els.pasteTitleInput.value = meta.title || `${data.social_platform || "Social"} Post / News`;
      els.uploadVideoTitle.value = meta.title || `${data.social_platform || "Social"} Video`;
    } else if (meta.video_id) {
      els.optInfoBtn.classList.remove("hidden");
      els.optRetryBtn.classList.remove("hidden");
      els.recoveryMetaPreview.classList.remove("hidden");
      els.recoveryThumb.src = meta.thumbnail_url || "";
      els.recoveryVideoTitle.textContent = meta.title || `YouTube Video (${meta.video_id})`;
      els.recoveryChannel.textContent = meta.metadata_available
        ? `Channel: ${meta.author_name || "Unknown"}`
        : "Metadata unavailable (video details could not be fetched from YouTube).";
      els.recoverySpokenLang.textContent = `Detected Spoken Language: ${
        data.detected_spoken_language || meta.detected_spoken_language || "Unknown"
      }`;
      els.uploadVideoTitle.value = meta.title || "";
      els.pasteTitleInput.value = meta.title || "";

      els.infoAvailabilityNote.textContent = meta.metadata_available
        ? "Retrieved public metadata only. Because captions and audio/video stream were not analyzed, no summary was generated."
        : "Public video metadata was unavailable or restricted. No video content was analyzed.";
      els.infoTitle.textContent = meta.title || "Unavailable";
      els.infoChannel.textContent = meta.author_name || "Unavailable";
      els.infoDescription.textContent = meta.description || "No public description retrieved.";
      if (meta.video_url) {
        els.infoWatchLink.href = meta.video_url;
        els.infoWatchLink.classList.remove("hidden");
      } else {
        els.infoWatchLink.classList.add("hidden");
      }
    } else {
      els.recoveryMetaPreview.classList.add("hidden");
    }

    const wfSteps = data.workflow_steps || [];
    if (wfSteps.length > 0) {
      els.recoveryWorkflowBox.classList.remove("hidden");
      els.recoveryWorkflowList.innerHTML = "";
      wfSteps.forEach((ws) => {
        const li = document.createElement("li");
        li.className = "workflow-item";
        const badgeCls = ws.status === "done" ? "badge-gemini" : ws.status === "failed" ? "badge-news" : "badge-neutral";
        li.appendChild(makeBadge(ws.status === "done" ? "OK" : ws.status === "failed" ? "UNAVAILABLE" : "SKIPPED", badgeCls));
        const txt = document.createElement("span");
        txt.textContent = sanitizeDisplayLabel(`${ws.step}: ${ws.detail || ""}`);
        li.appendChild(txt);
        els.recoveryWorkflowList.appendChild(li);
      });
    } else {
      els.recoveryWorkflowBox.classList.add("hidden");
    }

    if (data.missing_config === "GEMINI_API_KEY") {
      els.recoveryMissingConfigBox.classList.remove("hidden");
    } else {
      els.recoveryMissingConfigBox.classList.add("hidden");
    }

    selectFallbackPanel(initialPanel || "info");
  }

  function openStandaloneFallback(panelName) {
    state.lastMetadata = null;
    els.errorBanner.classList.add("hidden");
    els.welcomeCard.classList.add("hidden");
    els.resultSection.classList.add("hidden");
    els.recoveryCard.classList.remove("hidden");
    els.recoveryMetaPreview.classList.add("hidden");
    els.recoveryTitle.textContent =
      panelName === "upload"
        ? "Upload a Permitted Video File for Analysis"
        : "Paste a Video Transcript for Analysis";
    els.recoveryDetail.textContent =
      panelName === "upload"
        ? "Upload a video file you own or have permission to analyze."
        : "Paste spoken transcript text below to summarize using Demonstration Mode or Cloud Engine Mode.";
    els.optInfoBtn.classList.add("hidden");
    els.optRetryBtn.classList.add("hidden");
    selectFallbackPanel(panelName);
  }

  async function refreshStatus(showConfirmation) {
    try {
      const res = await fetch("/api/status");
      const data = await res.json();
      state.geminiConfigured = Boolean(data.gemini_configured);
      updateStats(data.stats);
      if (data.gemini_diagnostics && data.gemini_diagnostics.status_reason) {
        els.geminiReasonText.textContent = sanitizeDisplayLabel(data.gemini_diagnostics.status_reason);
      }
      els.apiStatusPill.className = `status-pill ${state.geminiConfigured ? "status-ready" : "status-demo"}`;
      els.apiStatusText.textContent = state.geminiConfigured
        ? "Mode 2 Ready: Cloud Analysis Engine"
        : "Mode 1 Active: Demo Mode (No API Key)";
      if (!state.userPickedMode) {
        syncModeUi(state.geminiConfigured ? "gemini" : "demo");
      } else {
        syncModeUi(els.modeSelect.value);
      }
      if (showConfirmation) {
        showToast(state.geminiConfigured ? "Cloud API key detected and ready!" : "Demonstration Mode active (.env key is empty).");
      }
    } catch (_err) {
      if (showConfirmation) showToast("Could not refresh server status.");
    }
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

  function renderSegmentContainer(containerEl, segments, filterText) {
    containerEl.innerHTML = "";
    const query = (filterText || "").trim().toLowerCase();
    const filtered = (segments || []).filter((seg) =>
      !query ? true : seg.text.toLowerCase().includes(query)
    );

    if (filtered.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state-small";
      empty.textContent = query ? "No extracted lines match your filter." : "No extracted text segments available.";
      containerEl.appendChild(empty);
      return;
    }

    const isLiveYouTube =
      state.currentItem &&
      (state.currentItem.source_kind === "youtube_live" || state.currentItem.source_kind === "youtube_multimodal");
    const videoId = state.currentItem ? state.currentItem.video_id : "";

    filtered.forEach((seg) => {
      const row = document.createElement("div");
      row.className = "transcript-row";
      row.appendChild(makeTimestampNode(seg.timestamp, Math.floor(seg.start || 0), isLiveYouTube, videoId));

      const txt = document.createElement("span");
      txt.textContent = seg.text;
      row.appendChild(txt);
      containerEl.appendChild(row);
    });
  }

  function renderTranscript(segments, filterText) {
    renderSegmentContainer(els.transcriptBody, segments, filterText);
  }

  function renderYogaSection(item, summary, isLiveYouTube) {
    const yoga = summary.yoga_analysis;
    if (!yoga || item.content_category !== "yoga_video") {
      els.yogaSection.classList.add("hidden");
      return;
    }
    els.yogaSection.classList.remove("hidden");
    els.yogaFrameStatus.textContent = sanitizeDisplayLabel(yoga.frame_analysis_status);

    els.yogaPosesGrid.innerHTML = "";
    const poses = yoga.poses_identified || [];
    if (poses.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state-small";
      empty.textContent = "No named yoga poses were explicitly spoken or observed. See instructions below.";
      els.yogaPosesGrid.appendChild(empty);
    } else {
      poses.forEach((pose) => {
        const card = document.createElement("div");
        card.className = "yoga-pose-card";

        const head = document.createElement("div");
        head.className = "yoga-pose-head";
        const title = document.createElement("h4");
        title.textContent = pose.pose_name || "Yoga Pose";
        head.appendChild(title);
        head.appendChild(makeTimestampNode(pose.timestamp || "00:00", pose.seconds || 0, isLiveYouTube, item.video_id));
        card.appendChild(head);

        const how = document.createElement("p");
        how.textContent = `How to perform: ${pose.how_performed || ""}`;
        card.appendChild(how);

        if (pose.instructor_cue) {
          const cue = document.createElement("p");
          cue.textContent = `Spoken cue: "${pose.instructor_cue}"`;
          card.appendChild(cue);
        }
        els.yogaPosesGrid.appendChild(card);
      });
    }

    // Separate Visually Observed Movements from Spoken Instructions (Part 4)
    els.yogaVisualList.innerHTML = "";
    const visual = yoga.visually_observed_movements || [];
    if (visual.length === 0) {
      const li = document.createElement("li");
      li.className = "muted-small";
      li.textContent = "No video frames were analyzed (transcript-only analysis). Movements are not invented.";
      els.yogaVisualList.appendChild(li);
    } else {
      visual.forEach((v) => {
        const li = document.createElement("li");
        li.className = "highlight-item";
        li.appendChild(makeTimestampNode(v.timestamp || "00:00", v.seconds || 0, isLiveYouTube, item.video_id));
        const span = document.createElement("span");
        span.textContent = v.movement || "";
        li.appendChild(span);
        els.yogaVisualList.appendChild(li);
      });
    }

    els.yogaCuesList.innerHTML = "";
    const spoken = yoga.spoken_instructions && yoga.spoken_instructions.length
      ? yoga.spoken_instructions
      : (yoga.instructor_cues || []).map((c) => ({ timestamp: c.timestamp, seconds: c.seconds, instruction: c.cue }));
    if (spoken.length === 0) {
      const li = document.createElement("li");
      li.textContent = "No separate spoken instructions extracted.";
      els.yogaCuesList.appendChild(li);
    } else {
      spoken.forEach((s) => {
        const li = document.createElement("li");
        li.className = "highlight-item";
        li.appendChild(makeTimestampNode(s.timestamp || "00:00", s.seconds || 0, isLiveYouTube, item.video_id));
        const span = document.createElement("span");
        span.textContent = s.instruction || "";
        li.appendChild(span);
        els.yogaCuesList.appendChild(li);
      });
    }

    renderList(els.yogaStepsList, yoga.step_by_step_sequence || []);
  }

  function renderResult(item) {
    state.currentItem = item;
    state.activeHistoryId = item.id;
    els.welcomeCard.classList.add("hidden");
    els.errorBanner.classList.add("hidden");
    els.recoveryCard.classList.add("hidden");
    els.resultSection.classList.remove("hidden");

    const summary = item.summary || {};
    const category = item.content_category || summary.content_category || "youtube_video";
    const catInfo = CATEGORY_INFO[category] || CATEGORY_INFO.youtube_video;
    const outLangCode = item.output_language || summary.output_language || "en";
    const outLangName = LANG_NAMES[outLangCode] || "English";
    const methodCode = item.analysis_method || "";
    const methodLabel = METHOD_LABELS[methodCode] || "";
    const isSample = item.source_kind === "offline_sample";
    const isManual = item.source_kind === "manual_transcript";
    const isUploaded = item.source_kind === "uploaded_video";
    const isLiveYouTube = item.source_kind === "youtube_live" || item.source_kind === "youtube_multimodal";
    const isGemini = item.mode_used === "gemini";
    const isWeb = category === "news_article" || category === "webpage";

    const transNote = summary.translation_note ? ` · ${sanitizeDisplayLabel(summary.translation_note)}` : "";
    const modeDisplayLabel = sanitizeDisplayLabel(summary.mode_label || item.mode_used);
    els.provenanceBanner.className = `provenance-bar ${isSample ? "is-sample" : "is-live"}`;
    if (isSample) {
      els.provenanceBanner.textContent =
        `DEMO / SAMPLE RESULT ONLY — Offline preview (${catInfo.label}) in ${outLangName}. Sample content only, NOT live link analysis.${transNote}`;
    } else if (isManual) {
      els.provenanceBanner.textContent =
        `Manually Pasted Transcript (${catInfo.label}) — Processed with ${modeDisplayLabel} in ${outLangName}${transNote}`;
    } else if (isUploaded) {
      els.provenanceBanner.textContent =
        `User-Uploaded Video (${catInfo.label}) — Video frames & audio analyzed with ${modeDisplayLabel} in ${outLangName}.`;
    } else if (isWeb) {
      els.provenanceBanner.textContent =
        `Live Accessible ${catInfo.label} — Extracted directly from ${item.publisher || "the website"} and analyzed with ${modeDisplayLabel} in ${outLangName}${transNote}`;
    } else if (item.source_kind === "youtube_multimodal") {
      els.provenanceBanner.textContent =
        `Method 2: Live ${catInfo.label} Video & Audio Analysis — Processed directly via ${modeDisplayLabel} in ${outLangName} (captions were unavailable).`;
    } else {
      const capLabel = item.transcript_type === "auto_generated" ? "auto-generated YouTube captions" : "manual YouTube captions";
      els.provenanceBanner.textContent =
        `Method 1: Live ${catInfo.label} — Extracted ${capLabel} (${item.transcript_language}) and analyzed with ${modeDisplayLabel} in ${outLangName}${transNote}`;
    }

    if (item.thumbnail_url) {
      els.videoThumb.src = item.thumbnail_url;
      els.videoThumb.classList.remove("hidden");
      els.videoThumbFallback.classList.add("hidden");
    } else {
      els.videoThumb.classList.add("hidden");
      els.videoThumbFallback.textContent = catInfo.fallback;
      els.videoThumbFallback.classList.remove("hidden");
    }

    els.metaBadges.innerHTML = "";
    els.metaBadges.appendChild(makeBadge(catInfo.label, catInfo.badge));
    els.metaBadges.appendChild(makeBadge(`Output: ${outLangName}`, "badge-id"));
    if (methodLabel) {
      els.metaBadges.appendChild(makeBadge(methodLabel, "badge-neutral"));
    }
    els.metaBadges.appendChild(
      makeBadge(
        isGemini
          ? "CLOUD ENGINE (Live)"
          : (isSample ? "DEMO / SAMPLE (No API Key)" : "DEMO MODE (Local Preview)"),
        isGemini ? "badge-gemini" : "badge-demo"
      )
    );
    if (!isSample && !isManual && !isUploaded && !isWeb && item.source_kind !== "youtube_multimodal") {
      els.metaBadges.appendChild(
        makeBadge(item.transcript_type === "auto_generated" ? "Auto Captions" : "Manual Captions", "badge-neutral")
      );
    }

    els.videoTitle.textContent = item.title || "Untitled Source";
    els.videoAuthor.textContent = item.publisher && item.publisher !== item.author_name
      ? `${item.author_name || ""} · ${item.publisher}`
      : (item.author_name || item.publisher || "");

    els.metaMetrics.innerHTML = "";
    const cleanTranscriptLang = sanitizeDisplayLabel(item.transcript_language || "N/A");
    const metrics = [
      !isWeb && item.detected_spoken_language ? `Spoken Audio: ${item.detected_spoken_language}` : null,
      isWeb ? `Source: ${item.publisher || "Web"}` : `Available Captions: ${cleanTranscriptLang}`,
      `Words: ${item.word_count || 0}`,
      isWeb ? `Published: ${item.published_at || "Not listed"}` : `Duration: ${formatDuration(item.duration_seconds)}`,
      `Saved: ${formatDate(item.created_at)}`,
    ].filter(Boolean);
    metrics.forEach((m) => {
      const span = document.createElement("span");
      span.textContent = m;
      els.metaMetrics.appendChild(span);
    });

    if (!isSample && item.video_url && item.video_url.startsWith("http")) {
      els.watchOnYoutubeBtn.href = item.video_url;
      els.watchOnYoutubeBtn.textContent = isWeb ? "Open Original Article" : "Open on YouTube";
      els.watchOnYoutubeBtn.classList.remove("hidden");
    } else {
      els.watchOnYoutubeBtn.classList.add("hidden");
    }

    if (isWeb && summary.news_metadata) {
      els.newsMetaCard.classList.remove("hidden");
      els.newsHeadline.textContent = summary.news_metadata.headline || item.title || "";
      els.newsPublisher.textContent = summary.news_metadata.publisher || item.publisher || "Unknown";
      els.newsDate.textContent = summary.news_metadata.published_at || "Not specified on page";
      els.newsAuthor.textContent = summary.news_metadata.author || item.author_name || "Not listed";
    } else {
      els.newsMetaCard.classList.add("hidden");
    }

    renderYogaSection(item, summary, isLiveYouTube);

    els.summaryHeading.textContent = `Detailed ${outLangName} Summary`;
    els.simpleExplanationHeading.textContent = `Simple ${outLangName} Explanations`;
    els.executiveSummary.textContent = summary.executive_summary || "";
    els.simpleExplanation.textContent = summary.simple_explanation || summary.executive_summary || "";

    // Important Programming & Technical Concepts
    const techConcepts = summary.technical_concepts || [];
    if (techConcepts.length > 0) {
      els.techConceptsCard.classList.remove("hidden");
      els.techConceptsGrid.innerHTML = "";
      techConcepts.forEach((tc) => {
        const card = document.createElement("div");
        card.className = "concept-card";
        const h4 = document.createElement("h4");
        h4.textContent = tc.term || "Concept";
        const p = document.createElement("p");
        p.textContent = tc.explanation || "";
        card.appendChild(h4);
        card.appendChild(p);
        els.techConceptsGrid.appendChild(card);
      });
    } else {
      els.techConceptsCard.classList.add("hidden");
    }

    // Show separated Visual vs Spoken observations for Method 2 / Uploaded Videos (non-yoga)
    const showMm =
      category !== "yoga_video" &&
      (item.source_kind === "youtube_multimodal" ||
        item.source_kind === "uploaded_video" ||
        (summary.visual_observations && summary.visual_observations.length > 0));
    if (showMm) {
      els.multimodalObsSection.classList.remove("hidden");
      els.visualObsList.innerHTML = "";
      const vis = summary.visual_observations || [];
      if (vis.length === 0) {
        const li = document.createElement("li");
        li.className = "muted-small";
        li.textContent = "No separate visual frame observations reported.";
        els.visualObsList.appendChild(li);
      } else {
        vis.forEach((v) => {
          const li = document.createElement("li");
          li.className = "highlight-item";
          li.appendChild(makeTimestampNode(v.timestamp || "00:00", v.seconds || 0, isLiveYouTube, item.video_id));
          const span = document.createElement("span");
          span.textContent = v.observation || "";
          li.appendChild(span);
          els.visualObsList.appendChild(li);
        });
      }
      els.spokenObsList.innerHTML = "";
      const spk = summary.spoken_observations || [];
      if (spk.length === 0) {
        const li = document.createElement("li");
        li.className = "muted-small";
        li.textContent = "No spoken audio observations reported.";
        els.spokenObsList.appendChild(li);
      } else {
        spk.forEach((s) => {
          const li = document.createElement("li");
          li.className = "highlight-item";
          li.appendChild(makeTimestampNode(s.timestamp || "00:00", s.seconds || 0, isLiveYouTube, item.video_id));
          const span = document.createElement("span");
          span.textContent = s.statement || "";
          li.appendChild(span);
          els.spokenObsList.appendChild(li);
        });
      }
    } else {
      els.multimodalObsSection.classList.add("hidden");
    }
    renderList(els.keyTakeawaysList, summary.key_takeaways);
    els.mainConclusion.textContent = summary.main_conclusion || summary.executive_summary || "";

    els.topicTags.innerHTML = "";
    (summary.detected_topics || []).forEach((tag) => {
      els.topicTags.appendChild(makeBadge(tag, "badge-neutral"));
    });

    els.highlightsHeading.textContent = isWeb ? "Key Article Sections" : "Timestamped Highlights";
    els.highlightsList.innerHTML = "";
    (summary.timestamped_highlights || []).forEach((h) => {
      const li = document.createElement("li");
      li.className = "highlight-item";
      li.appendChild(makeTimestampNode(h.timestamp || "00:00", h.seconds || 0, isLiveYouTube, item.video_id));
      const txt = document.createElement("span");
      txt.textContent = h.highlight || "";
      li.appendChild(txt);
      els.highlightsList.appendChild(li);
    });

    renderList(els.hrLearningList, summary.hr_learning_fit);
    renderList(els.actionItemsList, summary.action_items);

    const srcLangLabel = item.transcript_language ? ` (${item.transcript_language})` : "";
    const spokenLang = item.detected_spoken_language || "";
    const cleanCapLang = sanitizeDisplayLabel(item.transcript_language || "").split(" (")[0].trim();
    const hasMismatch = Boolean(!isWeb && spokenLang && spokenLang !== "Unknown" && cleanCapLang && spokenLang.toLowerCase() !== cleanCapLang.toLowerCase());

    els.sourceTextHeading.textContent = isWeb
      ? "1. Extracted Original Article Text"
      : `1. Full Original Transcript — ${sanitizeDisplayLabel(item.transcript_language || "Source")}`;
    if (hasMismatch) {
      els.transcriptMetaNote.textContent = `Audio detected as ${spokenLang}, while available captions are in ${sanitizeDisplayLabel(item.transcript_language)} (kept unchanged) · ${(item.transcript_segments || []).length} segments · ${item.word_count || 0} words`;
    } else {
      els.transcriptMetaNote.textContent = `Kept unchanged in original caption language · ${(item.transcript_segments || []).length} segments · ${item.word_count || 0} words`;
    }
    els.transcriptFilter.value = "";
    renderTranscript(item.transcript_segments || [], "");

    const translatedSegs = summary.translated_segments || [];
    if (translatedSegs.length > 0) {
      els.translatedTranscriptCard.classList.remove("hidden");
      els.translatedHeading.textContent = `2. Full Translated Transcript — ${outLangName}`;
      const sameCapOut = cleanCapLang && cleanCapLang.toLowerCase() === outLangName.toLowerCase();
      els.translatedMetaNote.textContent = sameCapOut
        ? `Available captions (${sanitizeDisplayLabel(item.transcript_language)}) already match ${outLangName} · ${translatedSegs.length} segments · timestamps preserved`
        : `Translated from ${sanitizeDisplayLabel(item.transcript_language || "original")} to ${outLangName} · ${translatedSegs.length} segments · timestamps preserved`;
      els.translatedFilter.value = "";
      renderSegmentContainer(els.translatedBody, translatedSegs, "");
    } else {
      els.translatedTranscriptCard.classList.add("hidden");
    }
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
        empty.textContent = query ? "No matching history records." : "No analyses saved yet. Paste a link or try an offline sample demo.";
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
        const catInfo = CATEGORY_INFO[entry.content_category] || CATEGORY_INFO.youtube_video;
        meta.appendChild(makeBadge(catInfo.fallback, catInfo.badge));
        meta.appendChild(makeBadge((entry.output_language || "en").toUpperCase(), "badge-id"));
        meta.appendChild(
          makeBadge(
            entry.mode_used === "gemini"
              ? "CLOUD ENGINE"
              : (entry.source_kind === "offline_sample" ? "DEMO / SAMPLE" : "DEMO"),
            entry.mode_used === "gemini" ? "badge-gemini" : "badge-demo"
          )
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
        showToast(data.error || "Could not load record.");
        return;
      }
      renderResult(data.item);
      loadHistory(els.historySearch.value);
      els.historySidebar.classList.remove("open");
    } catch (_err) {
      showToast("Failed to load record from SQLite.");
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
      showToast("Record deleted.");
    } catch (_err) {
      showToast("Error deleting record.");
    }
  }

  async function runSummarize(payload) {
    state.lastRequest = payload;
    els.recoveryCard.classList.add("hidden");
    els.optInfoBtn.classList.remove("hidden");
    els.optRetryBtn.classList.remove("hidden");

    const isSample = Boolean(payload.sample_id);
    setLoading(
      true,
      isSample
        ? "Running Demonstration Mode on offline sample content..."
        : "Detecting link type, checking accessible content, and generating analysis..."
    );

    try {
      const res = await fetch("/api/summarize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        if (data.needs_fallback) {
          state.geminiConfigured = Boolean(data.gemini_configured);
          showRecoveryScreen(data, data.is_social_fallback ? "paste" : "info");
          return;
        }
        showError(data.error || "Analysis failed.", true);
        return;
      }
      renderResult(data.item);
      updateStats(data.stats);
      loadHistory(els.historySearch.value);
      if (data.auto_fallback_from_503) {
        showToast("Cloud server returned temporary 503 busy; your real link content was still analyzed smoothly.");
      } else {
        showToast("Analysis saved to SQLite history.");
      }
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
      `- **Project**: Realtime-Vision Learn Fit (CSE-2261)`,
      `- **Category**: ${item.content_category || "youtube_video"}`,
      `- **Output Language**: ${LANG_NAMES[item.output_language || "en"] || "English"}`,
      `- **Source**: ${item.video_url}`,
      `- **Author / Publisher**: ${item.publisher || item.author_name}`,
      item.published_at ? `- **Published**: ${item.published_at}` : null,
      `- **Analyzer**: ${sanitizeDisplayLabel(s.mode_label || item.mode_used)}`,
      "",
      "## Detailed Summary",
      s.executive_summary || "",
      "",
      "## Simple Explanation",
      s.simple_explanation || "",
      "",
      "## Important Points & Key Takeaways",
      ...(s.key_takeaways || []).map((x) => `- ${x}`),
      "",
      "## Main Conclusion",
      s.main_conclusion || "",
      "",
    ].filter((x) => x !== null);

    if (s.yoga_analysis) {
      lines.push("## Yoga Poses & Step-by-Step Guide");
      lines.push(`*${s.yoga_analysis.frame_analysis_status || ""}*`, "");
      (s.yoga_analysis.poses_identified || []).forEach((p) => {
        lines.push(`- **[${p.timestamp}] ${p.pose_name}**: ${p.how_performed}`);
      });
      lines.push("", "### Visually Observed Movements");
      if ((s.yoga_analysis.visually_observed_movements || []).length === 0) {
        lines.push("- None (transcript-only analysis)");
      } else {
        s.yoga_analysis.visually_observed_movements.forEach((v) => lines.push(`- **[${v.timestamp}]** ${v.movement}`));
      }
      lines.push("", "### Spoken Instructions & Cues");
      (s.yoga_analysis.spoken_instructions || []).forEach((c) => lines.push(`- **[${c.timestamp}]** ${c.instruction}`));
      lines.push("", "### Step-by-Step Sequence");
      (s.yoga_analysis.step_by_step_sequence || []).forEach((step, idx) => {
        lines.push(`${idx + 1}. ${step}`);
      });
      lines.push("");
    }

    if ((s.technical_concepts || []).length > 0) {
      lines.push("## Important Programming & Technical Concepts");
      s.technical_concepts.forEach((tc) => {
        lines.push(`- **${tc.term}**: ${tc.explanation}`);
      });
      lines.push("");
    }

    if ((item.transcript_segments || []).length > 0) {
      lines.push(`## Full Original Transcript (${item.transcript_language || "Original"})`);
      item.transcript_segments.forEach((seg) => {
        lines.push(`- **[${seg.timestamp}]** ${seg.text}`);
      });
      lines.push("");
    }

    if ((s.translated_segments || []).length > 0) {
      lines.push(`## Full Translated Transcript (${LANG_NAMES[item.output_language || "en"] || "English"})`);
      s.translated_segments.forEach((seg) => {
        lines.push(`- **[${seg.timestamp}]** ${seg.text}`);
      });
      lines.push("");
    }

    lines.push(
      "## Highlights",
      ...(s.timestamped_highlights || []).map((h) => `- **[${h.timestamp}]** ${h.highlight}`),
      "",
      "## Action Items",
      ...(s.action_items || []).map((x) => `- ${x}`),
      ""
    );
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

  if (els.modeBtnDemo) {
    els.modeBtnDemo.addEventListener("click", () => {
      state.userPickedMode = true;
      syncModeUi("demo");
    });
  }
  if (els.modeBtnGemini) {
    els.modeBtnGemini.addEventListener("click", () => {
      state.userPickedMode = true;
      syncModeUi("gemini");
    });
  }
  els.modeSelect.addEventListener("change", () => {
    state.userPickedMode = true;
    syncModeUi(els.modeSelect.value);
  });

  if (els.recoverySwitchDemoBtn) {
    els.recoverySwitchDemoBtn.addEventListener("click", () => {
      switchToDemoMode("Switched to Mode 1: Demo Mode — preview any DEMO / SAMPLE below.");
    });
  }

  // Event listeners
  els.apiStatusPill.addEventListener("click", () => {
    const isHidden = els.geminiGuideCard.classList.toggle("hidden");
    els.apiStatusPill.setAttribute("aria-expanded", String(!isHidden));
  });
  els.openGeminiGuideBtn.addEventListener("click", () => {
    els.geminiGuideCard.classList.remove("hidden");
    els.apiStatusPill.setAttribute("aria-expanded", "true");
  });
  els.closeGuideBtn.addEventListener("click", () => {
    els.geminiGuideCard.classList.add("hidden");
    els.apiStatusPill.setAttribute("aria-expanded", "false");
  });
  els.refreshStatusBtn.addEventListener("click", () => refreshStatus(true));
  els.testGeminiBtn.addEventListener("click", async () => {
    els.testGeminiBtn.disabled = true;
    try {
      const res = await fetch("/api/gemini/test", { method: "POST" });
      const data = await res.json();
      if (res.ok && data.ok) {
        els.geminiReasonText.textContent = "Cloud Engine connection verified and working cleanly.";
        showToast("Cloud Engine connection test passed!");
      } else {
        els.geminiReasonText.textContent = sanitizeDisplayLabel(data.error) || "Cloud Engine test failed.";
        showError(sanitizeDisplayLabel(data.error) || "Cloud Engine test failed.", true);
      }
      await refreshStatus(false);
    } catch (_err) {
      showToast("Network error testing Cloud Engine connection.");
    } finally {
      els.testGeminiBtn.disabled = false;
    }
  });

  els.form.addEventListener("submit", (e) => {
    e.preventDefault();
    const url = els.urlInput.value.trim();
    if (!url) {
      showError("Please paste a YouTube, Yoga, News, or Website link, or choose Upload Video / Paste Transcript below.", false);
      els.urlInput.focus();
      return;
    }
    runSummarize({
      url,
      mode: els.modeSelect.value,
      style: els.styleSelect.value,
      output_language: els.languageSelect.value,
    });
  });

  els.clearUrlBtn.addEventListener("click", () => {
    els.urlInput.value = "";
    els.urlInput.focus();
  });

  els.quickUploadBtn.addEventListener("click", () => openStandaloneFallback("upload"));
  els.quickPasteBtn.addEventListener("click", () => openStandaloneFallback("paste"));

  els.optUploadBtn.addEventListener("click", () => selectFallbackPanel("upload"));
  els.optPasteBtn.addEventListener("click", () => selectFallbackPanel("paste"));
  els.optInfoBtn.addEventListener("click", () => selectFallbackPanel("info"));
  els.optRetryBtn.addEventListener("click", () => {
    if (state.lastRequest) {
      runSummarize(state.lastRequest);
    }
  });
  els.recoveryOpenSetupBtn.addEventListener("click", () => {
    els.geminiGuideCard.classList.remove("hidden");
    els.geminiGuideCard.scrollIntoView({ behavior: "smooth" });
  });
  els.recoveryRefreshRetryBtn.addEventListener("click", async () => {
    await refreshStatus(true);
    if (state.lastRequest) {
      runSummarize(state.lastRequest);
    }
  });

  els.pasteTranscriptForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const transcriptText = els.pasteTranscriptArea.value.trim();
    if (!transcriptText) {
      showToast("Please paste the transcript text first.");
      els.pasteTranscriptArea.focus();
      return;
    }
    const meta = state.lastMetadata || {};
    setLoading(true, "Analyzing manually pasted transcript...");
    try {
      const res = await fetch("/api/analyze-transcript", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          transcript_text: transcriptText,
          title: els.pasteTitleInput.value.trim() || meta.title || "",
          author_name: meta.author_name || "",
          video_url: meta.video_url || "",
          video_id: meta.video_id || "",
          thumbnail_url: meta.thumbnail_url || "",
          mode: els.modeSelect.value,
          style: els.styleSelect.value,
          output_language: els.languageSelect.value,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        showError(data.error || "Could not analyze pasted transcript.", false);
        return;
      }
      renderResult(data.item);
      updateStats(data.stats);
      loadHistory(els.historySearch.value);
      showToast("Transcript analyzed and saved to SQLite.");
    } catch (_err) {
      showError("Network error while analyzing pasted transcript.", false);
    } finally {
      setLoading(false);
    }
  });

  els.uploadVideoForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!els.uploadPermissionCheck.checked) {
      showToast("Please confirm you own or have permission to analyze this video.");
      return;
    }
    const file = els.uploadVideoFile.files && els.uploadVideoFile.files[0];
    if (!file) {
      showToast("Please choose a video file to upload.");
      return;
    }
    const meta = state.lastMetadata || {};
    const formData = new FormData();
    formData.append("video", file);
    formData.append("permission_confirmed", "true");
    formData.append("title", els.uploadVideoTitle.value.trim() || meta.title || file.name);
    formData.append("video_url", meta.video_url || "");
    formData.append("video_id", meta.video_id || "UPLOADED_VIDEO");
    formData.append("style", els.styleSelect.value);
    formData.append("mode", els.modeSelect.value);
    formData.append("audio_language", els.uploadAudioLanguage.value);
    formData.append("output_language", els.languageSelect.value);

    setLoading(true, "Uploading and processing media file (speech recognition / video analysis)...");
    try {
      const res = await fetch("/api/analyze-upload", { method: "POST", body: formData });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        showError(data.error || "Could not analyze uploaded video.", false);
        return;
      }
      renderResult(data.item);
      updateStats(data.stats);
      loadHistory(els.historySearch.value);
      showToast("Uploaded video analyzed and saved to SQLite.");
    } catch (_err) {
      showError("Network error while uploading video.", false);
    } finally {
      setLoading(false);
    }
  });

  document.querySelectorAll(".sample-demo-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.userPickedMode = true;
      syncModeUi("demo");
      runSummarize({
        sample_id: btn.dataset.sampleId,
        mode: "demo",
        style: els.styleSelect.value,
        output_language: els.languageSelect.value,
      });
    });
  });

  els.transcriptFilter.addEventListener("input", () => {
    if (!state.currentItem) return;
    renderTranscript(state.currentItem.transcript_segments || [], els.transcriptFilter.value);
  });

  els.translatedFilter.addEventListener("input", () => {
    if (!state.currentItem || !state.currentItem.summary) return;
    renderSegmentContainer(
      els.translatedBody,
      state.currentItem.summary.translated_segments || [],
      els.translatedFilter.value
    );
  });

  els.toggleTranscriptBtn.addEventListener("click", () => {
    state.transcriptVisible = !state.transcriptVisible;
    els.transcriptBody.classList.toggle("hidden", !state.transcriptVisible);
    els.toggleTranscriptBtn.textContent = state.transcriptVisible ? "Hide Text" : "Show Text";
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
      `${state.currentItem.video_id}_analysis.md`,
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
      `${state.currentItem.video_id}_source_text.txt`,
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
    if (!window.confirm("Delete all saved analyses from local SQLite history?")) return;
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

  refreshStatus(false);
  loadHistory("");
})();
