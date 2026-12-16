(() => {
  "use strict";

  const state = {
    schema: null,
    config: null,
    engine: null,
    hardware: null,
    models: null,
    promptTemplates: [],
    characters: [],
    cacheStats: { file_count: 0, total_mb: 0 },
    downloads: { catalog: [], tasks: [], recommended_cuda: "cu134", bundle_preview: null },
    outputs: [],
    backups: [],
    sponsorAssets: { wechat: "", alipay: "" },
    jobs: { active: null, queue: [], history: [] },
    daemon: { enabled: false, running: false, ready: false, loading: false, checkpoint: "", port: 0, ready_s: 0, error: "" },

    mode: "ref2va",
    uiMode: "simple",
    showOptionalRefs: false,
    qualityTier: "balanced",
    customSteps: 28,
    aspectRatio: "16:9",
    resolution: "720p",
    customWidth: 1280,
    customHeight: 704,
    durationSeconds: 5,
    audioMode: "generate",
    audioFile: null,
    styleLora: "",
    styleLoraStrength: "0.75",
    styleLoraMode: "branch",
    batchCount: 1,
    lastSeed: null,
    reuseLastSeed: false,
    historyFilter: "all",
    historySearch: "",
    language: "zh",
    soundOnComplete: true,
    batchSelectMode: false,
    selectedOutputs: new Set(),
    hadDraft: false,
    modeDrafts: {},
    refsByMode: { ref2va: [], t2va: [], fl2va: [], extend: [], dub: [], image: [], edit: [] },

    refs: [], // { path, url, filename, kind, mode }
    firstFrame: null, // { path, url, filename }
    lastFrame: null,
    extendVideo: null,
    dubVideo: null,
    canvas: null,
    mask: null,
    controlMedia: null,

    activeOutput: null, // { name, url, type, meta }
    pollTimer: null,
    gpuTimer: null,
  };

  const $ = (id) => document.getElementById(id);

  function escHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function toast(msg, kind = "info") {
    const box = $("toastContainer");
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = msg;
    box.appendChild(el);
    setTimeout(() => el.remove(), 3800);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `请求失败 (${res.status})`);
    }
    return data;
  }

  async function uploadFile(file) {
    const res = await fetch("/api/upload", {
      method: "POST",
      headers: {
        "X-Filename": encodeURIComponent(file.name),
      },
      body: file,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || "文件上传失败");
    }
    return data;
  }

  function currentModeMeta() {
    return (state.schema?.modes || []).find((m) => m.id === state.mode) || {
      id: "ref2va",
      label: "参考图生视频",
      is_video: true,
      supports_refs: true,
      supports_audio: true,
      supports_first_last: false,
      supports_canvas: false,
      output_ext: "mp4",
    };
  }

  function t(key) {
    return window.TELA_I18N ? window.TELA_I18N.t(key) : key;
  }

  function applyTheme(theme) {
    const th = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", th);
    $("themeToggleBtn").textContent = th === "light" ? t("theme_dark") : t("theme_light");
  }

  function applyUiMode(uiMode) {
    const m = uiMode === "pro" ? "pro" : "simple";
    state.uiMode = m;
    document.documentElement.setAttribute("data-ui-mode", m);
    const btn = $("uiModeToggleBtn");
    if (btn) {
      btn.textContent = m === "pro" ? t("ui_pro") : t("ui_simple");
      btn.classList.toggle("is-pro", m === "pro");
    }
    updateSpecReadout();
  }

  function renderDaemonUI() {
    const d = state.daemon || {};
    const isEn = state.language === "en";
    const pill = $("daemonPill");
    const dot = $("daemonDot");
    const pillTxt = $("daemonPillText");
    if (pill && dot && pillTxt) {
      pill.classList.toggle("is-active", Boolean(d.enabled || d.running || d.loading));
      pill.classList.toggle("is-ready", Boolean(d.ready));
      pill.classList.toggle("is-loading", Boolean(d.loading));
      if (d.loading) {
        dot.className = "dot dot-warn";
        pillTxt.textContent = isEn ? "⚡ Warming..." : "⚡ 预热中...";
      } else if (d.ready) {
        dot.className = "dot dot-ok";
        pillTxt.textContent = isEn ? "⚡ Warm Ready" : "⚡ 常驻就绪";
      } else if (d.enabled) {
        dot.className = "dot dot-warn";
        pillTxt.textContent = isEn ? "⚡ Serve: Standby" : "⚡ 常驻: 待命";
      } else {
        dot.className = "dot";
        pillTxt.textContent = isEn ? "⚡ Serve: Off" : "⚡ 常驻: 关";
      }
    }
    const toggleBtn = $("daemonToggleBtn");
    if (toggleBtn) {
      toggleBtn.textContent = d.enabled
        ? isEn
          ? "Disable Keep-Alive"
          : "关闭常驻模式"
        : isEn
        ? "Enable Keep-Alive"
        : "启用常驻模式";
    }
    const relBtn = $("daemonReleaseBtn");
    if (relBtn) {
      relBtn.disabled = !(d.running || d.loading);
    }
    const stTxt = $("daemonStatusText");
    if (stTxt) {
      const ckptName = d.checkpoint ? String(d.checkpoint).split(/[/\\]/).pop() : "";
      if (d.loading) {
        stTxt.textContent = isEn
          ? `Preloading weights into VRAM (${ckptName || "model"})...`
          : `正在加载模型至显存 (${ckptName || "主模型"})，完成后连续生成无需再次读盘。`;
      } else if (d.ready) {
        stTxt.textContent = isEn
          ? `Resident in VRAM (${ckptName}, ${d.ready_s || 0}s). Consecutive renders reuse loaded weights.`
          : `已常驻显存：${ckptName}（加载耗时 ${d.ready_s || 0}s），连续生成自动复用，可点击「释放显存」随时卸载。`;
      } else if (d.error) {
        stTxt.textContent = isEn ? `Daemon notice: ${d.error}` : `常驻提示：${d.error}（已自动回退到单次运行）`;
      } else if (d.enabled) {
        stTxt.textContent = isEn
          ? "Keep-Alive enabled: first render loads weights and keeps them resident in VRAM."
          : "常驻模式已开启：首次生成后模型将留在显存中，连续生成秒开无读盘等待。";
      } else {
        stTxt.textContent = isEn
          ? "Off: every render frees 100% VRAM immediately after completion. Enable for faster batch/iterative workflows."
          : "当前未常驻，每次生成结束后立即释放全部显存；启用后模型留在显存中，连续生图/生视频省去重复读盘时间。";
      }
    }
    const openAiRow = $("daemonOpenAiRow");
    const openAiUrlEl = $("daemonOpenAiUrl");
    if (openAiRow && openAiUrlEl) {
      const showApi = Boolean(d.ready && d.port > 0);
      openAiRow.hidden = !showApi;
      if (showApi) {
        openAiUrlEl.textContent = `http://127.0.0.1:${d.port}/v1`;
      }
    }
  }

  function applyLanguage(lang) {
    const l = lang === "en" ? "en" : "zh";
    state.language = l;
    if (window.TELA_I18N) {
      window.TELA_I18N.setLang(l);
      const dict = window.TELA_I18N.DICT[l];
      if ($("docTitle")) $("docTitle").textContent = dict.page_title;
      if ($("brandName")) $("brandName").textContent = dict.app_title;
      if ($("langToggleBtn")) $("langToggleBtn").textContent = dict.lang_btn;

      document.querySelectorAll("[data-i18n]").forEach((el) => {
        const k = el.getAttribute("data-i18n");
        if (k && dict[k]) el.textContent = dict[k];
      });

      const setTxt = (id, key) => {
        if ($(id) && dict[key]) $(id).textContent = dict[key];
      };
      setTxt("promptTemplatesBtn", "templates_btn");
      setTxt("fillSampleBtn", "fill_sample");
      setTxt("clearPromptBtn", "clear_btn");
      setTxt("clearRefsBtn", "clear_media");
      setTxt("toggleNegBtn", "toggle_neg");
      setTxt("enqueueBtn", "enqueue_btn");
      setTxt("stopBtn", "stop_btn");
      setTxt("actOpenLocation", "act_open_loc");
      setTxt("actNativeExtend", "act_native_extend");
      setTxt("actRedubVideo", "act_redub_video");
      setTxt("actContinueLastFrame", "act_continue_last");
      setTxt("actReuseParams", "act_reuse");
      setTxt("actUseAsRef", "act_use_ref");
      setTxt("actCopyPrompt", "act_copy_prompt");
      setTxt("actDownload", "act_download");
      setTxt("refreshOutputsBtn", "refresh_btn");
      setTxt("attachAudioBtn", "attach_audio");
      setTxt("addVoiceRefBtn", "add_voice_ref");
      setTxt("recordVoiceRefBtn", "record_voice");
      setTxt("toolsMenuBtn", "tools_menu");

      if ($("promptInput")) $("promptInput").placeholder = dict.prompt_placeholder;
      if ($("promptNegInput")) $("promptNegInput").placeholder = dict.neg_placeholder;
      if ($("historySearchInput")) $("historySearchInput").placeholder = dict.search_placeholder;
      const dzSpan = document.querySelector("#refDropzone .dropzone-inner span:last-child");
      if (dzSpan) dzSpan.innerHTML = dict.dropzone_text;
      if ($("generateBtn")) {
        $("generateBtn").innerHTML = `${escHtml(dict.start_generate)} <span class="kbd-hint">Ctrl+Enter</span>`;
      }
      const filterMap = { all: "filter_all", video: "filter_video", image: "filter_image", favorites: "filter_fav" };
      document.querySelectorAll("#historyFilterGroup .seg-btn").forEach((b) => {
        const fk = filterMap[b.dataset.filter];
        if (fk && dict[fk]) b.textContent = dict[fk];
      });
      const audioMap = { generate: "audio_auto", none: "audio_none", custom: "audio_custom" };
      document.querySelectorAll("#audioModeGroup .seg-btn").forEach((b) => {
        const ak = audioMap[b.dataset.audio];
        if (ak && dict[ak]) b.textContent = dict[ak];
      });
    }
    applyTheme(document.documentElement.getAttribute("data-theme") || "dark");
    applyUiMode(state.uiMode || "simple");
    renderDaemonUI();
    if ($("soundToggleBtn")) {
      $("soundToggleBtn").textContent = state.soundOnComplete ? t("dock_sound_on") : t("dock_sound_off");
      $("soundToggleBtn").classList.toggle("off", !state.soundOnComplete);
    }
    if (state.schema) {
      renderModeTabs();
      renderTierAndSegments();
      syncModeUI();
      renderStatusBar();
      renderHardwareUI();
      populateStyleLoraSelect();
      renderDownloadsUI();
    }
  }

  function snapshotCurrentModeDraft() {
    if (!state.mode) return;
    state.refsByMode[state.mode] = [...(state.refs || [])];
    state.modeDrafts[state.mode] = {
      prompt: $("promptInput") ? $("promptInput").value : "",
      promptNeg: $("promptNegInput") ? $("promptNegInput").value : "",
      qualityTier: state.qualityTier,
      customSteps: state.customSteps,
      aspectRatio: state.aspectRatio,
      resolution: state.resolution,
      customWidth: state.customWidth,
      customHeight: state.customHeight,
      durationSeconds: state.durationSeconds,
      audioMode: state.audioMode,
      styleLora: state.styleLora || "",
      styleLoraStrength: state.styleLoraStrength || "0.75",
      styleLoraMode: state.styleLoraMode ?? "branch",
      showOptionalRefs: Boolean(state.showOptionalRefs),
    };
  }

  function getModeHardwareDefaults(modeId) {
    const id = modeId || state.mode || "ref2va";
    const prof = state.hardware?.active_profile || {};
    const mDef = prof.mode_defaults?.[id];
    const ap = prof.apply_params || {};
    const fallback = {
      ref2va: {
        resolution: ap.resolution || "720p",
        duration_seconds: ap.duration_seconds || 5,
        quality_tier: ap.quality_tier || "balanced",
        aspect_ratio: "16:9",
        audio_mode: "generate",
        max_res: prof.safe_limits?.max_res || "720p",
        max_seconds: prof.safe_limits?.max_seconds || 10,
      },
      t2va: {
        resolution: ap.resolution || "720p",
        duration_seconds: ap.duration_seconds || 5,
        quality_tier: ap.quality_tier || "balanced",
        aspect_ratio: "16:9",
        audio_mode: "generate",
        max_res: prof.safe_limits?.max_res || "1080p",
        max_seconds: prof.safe_limits?.max_seconds || 10,
      },
      fl2va: {
        resolution: ap.resolution || "720p",
        duration_seconds: Math.min(5, Number(ap.duration_seconds || 3)),
        quality_tier: ap.quality_tier || "balanced",
        aspect_ratio: "16:9",
        audio_mode: "none",
        max_res: prof.safe_limits?.max_res || "720p",
        max_seconds: prof.safe_limits?.max_seconds || 8,
      },
      image: {
        resolution: "2k",
        quality_tier: "balanced",
        aspect_ratio: "3:4",
        max_res: "4k",
      },
      edit: {
        resolution: "match_source",
        quality_tier: "balanced",
        aspect_ratio: "16:9",
        max_edge: 1600,
        max_mp: 2.0,
        max_res: "2k",
      },
    };
    return { ...(fallback[id] || fallback.ref2va), ...(mDef || {}) };
  }

  function sanitizeModeSettings(modeId) {
    if (!state.schema) return;
    const def = getModeHardwareDefaults(modeId);
    const isImageMode = modeId === "image" || modeId === "edit";
    if (isImageMode) {
      if (state.resolution === "1.5k") state.resolution = "2k";
      const validImgRes = [
        ...Object.keys(state.schema.image_resolution_presets || { "1k": 1, "2k": 1, "3k": 1, "4k": 1 }),
        "custom",
      ];
      if (modeId === "edit") validImgRes.unshift("match_source");
      if (!validImgRes.includes(state.resolution)) {
        state.resolution = def.resolution || (modeId === "edit" ? "match_source" : "1k");
      }
      const validImgTiers = (state.schema.image_quality_tiers || []).map((t) => t.id);
      if (validImgTiers.length && !validImgTiers.includes(state.qualityTier)) {
        state.qualityTier = def.quality_tier || "balanced";
      }
    } else {
      const validVidRes = [
        ...Object.keys(state.schema.resolution_presets || { "480p": 1, "720p": 1, "1080p": 1 }),
        "custom",
      ];
      if (!validVidRes.includes(state.resolution)) {
        state.resolution = def.resolution || "720p";
      }
      const validVidTiers = (state.schema.quality_tiers || []).map((t) => t.id);
      if (validVidTiers.length && !validVidTiers.includes(state.qualityTier)) {
        state.qualityTier = def.quality_tier || "balanced";
      }
    }
  }

  function applyDefaultsToCurrentMode(modeId, clearUserCustom = false) {
    const def = getModeHardwareDefaults(modeId);
    state.resolution = def.resolution || (modeId === "edit" ? "match_source" : modeId === "image" ? "1k" : "720p");
    state.aspectRatio = def.aspect_ratio || (modeId === "image" ? "3:4" : "16:9");
    state.qualityTier = def.quality_tier || "balanced";
    if (modeId === "ref2va" || modeId === "t2va" || modeId === "fl2va") {
      state.durationSeconds = Number(def.duration_seconds || 5);
      state.audioMode = def.audio_mode || (modeId === "fl2va" ? "none" : "generate");
      if ($("advFrames")) $("advFrames").value = "";
    }
    if (clearUserCustom && modeId === "edit" && state.canvas?.url) {
      autoMatchCanvasResolution(state.canvas.url, true);
    }
    sanitizeModeSettings(modeId);
  }

  function restoreModeDraft(targetMode) {
    const savedRefs = state.refsByMode?.[targetMode];
    state.refs = Array.isArray(savedRefs) ? [...savedRefs] : [];
    const md = state.modeDrafts?.[targetMode];
    if (md) {
      if ($("promptInput")) $("promptInput").value = md.prompt || "";
      if ($("promptNegInput")) {
        $("promptNegInput").value = md.promptNeg || "";
        $("promptNegInput").hidden = !(md.promptNeg && md.promptNeg.length > 0);
      }
      if (md.qualityTier) state.qualityTier = md.qualityTier;
      state.customSteps = clampSteps(md.customSteps, targetMode === "image" || targetMode === "edit" ? 28 : 20);
      if (md.aspectRatio) state.aspectRatio = md.aspectRatio;
      if (md.resolution) state.resolution = md.resolution;
      if (md.customWidth) state.customWidth = snap32(md.customWidth, 1280);
      if (md.customHeight) state.customHeight = snap32(md.customHeight, 704);
      if (md.durationSeconds) state.durationSeconds = md.durationSeconds;
      if (md.audioMode) state.audioMode = md.audioMode;
      state.styleLora = md.styleLora || "";
      state.styleLoraStrength = md.styleLoraStrength || "0.75";
      state.styleLoraMode = md.styleLoraMode ?? "branch";
      state.showOptionalRefs = Boolean(md.showOptionalRefs);
      sanitizeModeSettings(targetMode);
    } else {
      if ($("promptInput")) $("promptInput").value = "";
      if ($("promptNegInput")) {
        $("promptNegInput").value = "";
        $("promptNegInput").hidden = true;
      }
      state.styleLora = "";
      state.styleLoraStrength = "0.75";
      state.styleLoraMode = "branch";
      state.showOptionalRefs = false;
      state.customSteps = targetMode === "image" || targetMode === "edit" ? 28 : 20;
      applyDefaultsToCurrentMode(targetMode, false);
    }
  }

  function switchMode(nextMode, skipSnapshot = false) {
    if (!nextMode) return;
    if (!skipSnapshot && state.mode && state.mode !== nextMode) {
      snapshotCurrentModeDraft();
    }
    const changed = state.mode !== nextMode;
    state.mode = nextMode;
    if (changed) {
      restoreModeDraft(nextMode);
    }
    saveDraft();
    renderModeTabs();
    renderTierAndSegments();
    populateCheckpointSelect();
    syncModeUI();
  }

  function saveDraft() {
    try {
      snapshotCurrentModeDraft();
      localStorage.setItem(
        "tela_studio_draft_v2",
        JSON.stringify({
          mode: state.mode,
          modeDrafts: state.modeDrafts,
        })
      );
    } catch (_) {}
  }

  function loadDraft() {
    try {
      const rawV2 = localStorage.getItem("tela_studio_draft_v2");
      if (rawV2) {
        const d2 = JSON.parse(rawV2);
        if (d2 && typeof d2.modeDrafts === "object") {
          state.hadDraft = true;
          state.modeDrafts = d2.modeDrafts || {};
          if (d2.mode) state.mode = d2.mode;
          restoreModeDraft(state.mode);
          return;
        }
      }
      const raw = localStorage.getItem("tela_studio_draft");
      if (!raw) return;
      state.hadDraft = true;
      const d = JSON.parse(raw);
      if (d.mode) state.mode = d.mode;
      if (typeof d.prompt === "string") $("promptInput").value = d.prompt;
      if (typeof d.promptNeg === "string" && d.promptNeg) {
        $("promptNegInput").value = d.promptNeg;
        $("promptNegInput").hidden = false;
      }
      if (d.qualityTier) state.qualityTier = d.qualityTier;
      if (d.aspectRatio) state.aspectRatio = d.aspectRatio;
      if (d.resolution) state.resolution = d.resolution;
      if (d.customWidth) state.customWidth = snap32(d.customWidth, 1280);
      if (d.customHeight) state.customHeight = snap32(d.customHeight, 704);
      if (d.durationSeconds) state.durationSeconds = d.durationSeconds;
      if (d.audioMode) state.audioMode = d.audioMode;
    } catch (_) {}
  }

  function clampSteps(val, fallback = 28) {
    const n = parseInt(val, 10);
    if (Number.isNaN(n)) return fallback;
    return Math.max(1, Math.min(100, n));
  }

  function snap32(val, fallback) {
    const n = parseInt(val, 10);
    if (Number.isNaN(n)) return fallback;
    return Math.max(256, Math.min(4096, Math.round(n / 32) * 32));
  }

  function getResolvedDimensions() {
    const allRes = {
      ...(state.schema?.resolution_presets || {}),
      ...(state.schema?.image_resolution_presets || {}),
    };
    if (state.resolution === "custom" || state.resolution === "match_source") {
      if (state.resolution === "match_source" && state.mode === "edit" && !state.canvas) {
        const fb = allRes["1k"] || allRes["720p"];
        return fb?.ratios?.[state.aspectRatio] || { width: 1280, height: 704 };
      }
      return {
        width: snap32(state.customWidth, 1280),
        height: snap32(state.customHeight, 704),
      };
    }
    const fallbackKey = state.mode === "image" || state.mode === "edit" ? "1k" : "720p";
    const resObj = allRes[state.resolution] || allRes[fallbackKey] || allRes["720p"];
    return resObj?.ratios?.[state.aspectRatio] || { width: 1280, height: 704 };
  }

  function renderModeTabs() {
    const wrap = $("modeTabs");
    wrap.innerHTML = "";
    const dict = window.TELA_I18N?.DICT?.[state.language];
    for (const m of state.schema.modes) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `mode-tab ${m.id === state.mode ? "active" : ""}`;
      btn.textContent = dict?.mode_names?.[m.id] || m.label;
      btn.title = m.short_desc;
      btn.addEventListener("click", () => switchMode(m.id));
      wrap.appendChild(btn);
    }
  }

  function syncModeUI() {
    const meta = currentModeMeta();
    const isEn = state.language === "en";
    document.documentElement.setAttribute("data-is-video", meta.is_video ? "true" : "false");
    const isImageOptional = meta.id === "image";
    const showMediaCard =
      meta.is_video ||
      meta.supports_canvas ||
      (isImageOptional && state.showOptionalRefs);

    $("mediaCard").hidden = !showMediaCard;
    $("optionalRefToggleBar").hidden = !isImageOptional;
    $("toggleOptionalRefBtn").textContent = state.showOptionalRefs
      ? isEn
        ? "- Hide References"
        : "- 收起参考图"
      : isEn
      ? "+ Add Reference Images (Optional)"
      : "+ 添加参考图（可选）";

    $("refZoneWrap").hidden = !(meta.id === "ref2va" || meta.id === "extend" || (isImageOptional && state.showOptionalRefs));
    if ($("voiceRefBar")) $("voiceRefBar").hidden = !meta.is_video;
    if ($("refFileInput")) {
      $("refFileInput").accept = meta.is_video
        ? "image/*,video/*,audio/*,.wav,.mp3,.flac,.ogg,.m4a,.aac"
        : "image/*";
    }
    $("fl2vaZoneWrap").hidden = !meta.supports_first_last;
    $("editZoneWrap").hidden = !meta.supports_canvas;
    if ($("extendZoneWrap")) $("extendZoneWrap").hidden = !meta.supports_extend;
    if ($("dubZoneWrap")) $("dubZoneWrap").hidden = !meta.supports_dub;
    if ($("editDenoiseRow")) {
      $("editDenoiseRow").hidden = !(meta.supports_canvas && Boolean(state.mask));
    }
    if ($("editSubModeHint")) {
      $("editSubModeHint").textContent = state.mask
        ? isEn
          ? "🖌️ Masked Inpaint active: only highlighted mask area regenerates (edge feather 12px)."
          : "🖌️ 当前：局部蒙版重绘（仅重绘涂抹区域，边缘自动 12px 羽化融合）"
        : isEn
        ? "✨ Smart Instruction Edit: source image auto-linked as <Picture 1> — just describe what to change!"
        : "✨ 当前：智能指令修图（已自动绑定原图 <Picture 1>，直接写改哪里即可，无需蒙版）";
    }
    $("audioAttachRow").hidden = !(meta.supports_audio && (state.audioMode === "custom" || Boolean(state.audioFile)));
    $("videoOptionsRow").hidden = !meta.is_video || Boolean(meta.supports_dub);
    if ($("resFieldBlock")) $("resFieldBlock").hidden = Boolean(meta.supports_dub);

    if (meta.supports_first_last) {
      $("mediaCardTitle").textContent = isEn ? "First & Last Frames" : "首尾帧画面";
      $("mediaCardHint").textContent = isEn
        ? "Upload First Frame (Required), Last Frame & optional voice"
        : "上传起始帧（必填）、结束帧与可选参考声音";
    } else if (meta.supports_extend) {
      $("mediaCardTitle").textContent = isEn ? "Source Video & Optional Refs" : "待续拍源视频与参考素材";
      $("mediaCardHint").textContent = isEn
        ? "Upload video clip to continue motion, audio, or <Picture>/<Audio> refs"
        : "上传上一段视频（必填），可搭配参考人像与参考声音继续往下拍";
    } else if (meta.supports_dub) {
      $("mediaCardTitle").textContent = isEn ? "Source Video & Voice Reference" : "无损换配音视频与参考音色";
      $("mediaCardHint").textContent = isEn
        ? "Upload video to redub losslessly with prompt & optional <Audio 1> voice clone"
        : "上传视频（原画无损直通），填写声音/拟音描述或录制参考音色";
    } else if (meta.id === "t2va") {
      $("mediaCardTitle").textContent = isEn ? "Reference Voice (Optional)" : "参考声音（可选 · 音色克隆）";
      $("mediaCardHint").textContent = isEn
        ? "Upload .wav/.mp3 for voice cloning (<Audio 1>) or forced audio"
        : "上传参考人声 (.wav/.mp3) 克隆音色，或上传锁定原声";
    } else if (meta.supports_canvas) {
      $("mediaCardTitle").textContent = isEn ? "Image & Inpaint Mask" : "待编辑图片与蒙版";
      $("mediaCardHint").textContent = isEn
        ? "Upload source image and describe what to change; brush mask is optional for local inpaint"
        : "上传原图后直接输入修改描述即可；如需仅改局部可点击「画笔涂抹」";
    } else {
      $("mediaCardTitle").textContent = t("media_title");
      $("mediaCardHint").textContent = isEn
        ? "Drop images, videos or voice audio and click tag to insert"
        : "拖入图片、视频或参考声音，点击缩略图或「插入」即可引用";
    }

    // Renumber visible steps smoothly
    let stepNum = 1;
    if (showMediaCard) {
      stepNum += 1;
    }
    $("promptStepBadge").textContent = String(stepNum);
    $("settingsStepBadge").textContent = String(stepNum + 1);

    const def = getModeHardwareDefaults(meta.id);
    const profName =
      (isEn ? state.hardware?.active_profile?.name_en : state.hardware?.active_profile?.name_zh) ||
      (isEn ? "Auto Hardware" : "本机硬件");
    if ($("settingsCardTitle")) {
      const titles = isEn
        ? {
            ref2va: "Video Settings (Ref)",
            t2va: "Text-to-Video Settings",
            fl2va: "Transition Settings",
            extend: "Continuation Settings",
            dub: "Lossless Dubbing Settings",
            image: "Image Generation Settings",
            edit: "Image Edit Settings",
          }
        : {
            ref2va: "参考生视频设置",
            t2va: "文生视频设置",
            fl2va: "首尾帧转场设置",
            extend: "视频续拍设置",
            dub: "视频重配音设置",
            image: "文生图出图设置",
            edit: "图像编辑输出设置",
          };
      $("settingsCardTitle").textContent = titles[meta.id] || t("settings_title");
    }
    if ($("ratioFieldLabel")) {
      $("ratioFieldLabel").textContent = isEn
        ? meta.id === "image"
          ? "Composition Ratio"
          : "Aspect Ratio"
        : meta.id === "image"
        ? "构图比例"
        : "画面比例";
    }
    if ($("resFieldLabel")) {
      $("resFieldLabel").textContent = isEn
        ? meta.id === "edit"
          ? "Output Size"
          : meta.is_video
          ? "Video Resolution"
          : "Image Resolution"
        : meta.id === "edit"
        ? "输出尺寸"
        : meta.is_video
        ? "视频清晰度"
        : "图像清晰度";
    }
    if ($("modeSettingsBannerText")) {
      const resTag = String(def.resolution || "").toUpperCase();
      if (meta.id === "edit") {
        $("modeSettingsBannerText").textContent = isEn
          ? `${profName}: Follow source ratio (cap ${def.max_edge || 1600}px / ${def.max_mp || 2.0}MP) · Native PDD`
          : `推荐 (${profName})：跟随原图比例（上限 ${def.max_edge || 1600}px / ${def.max_mp || 2.0}MP）· 原生 PDD`;
      } else if (meta.id === "image") {
        $("modeSettingsBannerText").textContent = isEn
          ? `${profName}: ${resTag} · ${def.aspect_ratio || "3:4"} · Native 6-step PDD`
          : `推荐 (${profName})：${resTag} · ${def.aspect_ratio || "3:4"} · 原生 PDD 6步出图`;
      } else if (meta.id === "fl2va") {
        $("modeSettingsBannerText").textContent = isEn
          ? `${profName}: ${resTag} · ${def.duration_seconds || 3}s smooth transition · Mute default`
          : `推荐 (${profName})：${resTag} · ${def.duration_seconds || 3}秒平滑转场 · 默认无声`;
      } else if (meta.id === "extend") {
        $("modeSettingsBannerText").textContent = isEn
          ? `${profName}: ${resTag} · ${def.duration_seconds || 3}s native extend (--extend) · Seamless A/V`
          : `推荐 (${profName})：${resTag} · 续拍 ${def.duration_seconds || 3}秒 (--extend) · 声画原生衔接`;
      } else if (meta.id === "dub") {
        $("modeSettingsBannerText").textContent = isEn
          ? `Lossless video copy (-c:v copy) + AI Audio / Voice Clone (--dub)`
          : `原生无损重配音 (--dub)：原画面 0 重编码直通，按提示词重配对白与环境音`;
      } else if (meta.id === "t2va") {
        $("modeSettingsBannerText").textContent = isEn
          ? `${profName}: ${resTag} · ${def.duration_seconds || 5}s text-to-video · Auto audio`
          : `推荐 (${profName})：${resTag} · ${def.duration_seconds || 5}秒 · 无参考图额外开销`;
      } else {
        $("modeSettingsBannerText").textContent = isEn
          ? `${profName}: ${resTag} · ${def.duration_seconds || 5}s ref video · Auto audio`
          : `推荐 (${profName})：${resTag} · ${def.duration_seconds || 5}秒 · 自动配音`;
      }
    }

    updatePromptCount();
    updateSpecReadout();
    renderRefs();
    renderStatusBar();
    if ($("advancedDetails")?.open) {
      refreshCmdPreview();
    }
  }

  function syncStyleLoraControls() {
    if ($("styleLoraSelect")) $("styleLoraSelect").value = state.styleLora || "";
    if ($("styleLoraStrengthSlider")) $("styleLoraStrengthSlider").value = String(state.styleLoraStrength || "0.75");
    if ($("styleLoraStrengthVal")) $("styleLoraStrengthVal").textContent = String(state.styleLoraStrength || "0.75");
    if ($("styleLoraModeSelect")) $("styleLoraModeSelect").value = state.styleLoraMode ?? "branch";
    if ($("styleLoraControls")) $("styleLoraControls").hidden = !state.styleLora;
  }

  function populateStyleLoraSelect() {
    const sel = $("styleLoraSelect");
    const loras = state.models?.loras || [];
    const sorted = [...loras].sort((a, b) => {
      const rank = (x) => (x.tela_compatible === false ? 2 : x.lora_kind === "turbo" ? 1 : 0);
      return rank(a) - rank(b);
    });
    if (sel) {
      const isEn = state.language === "en";
      sel.innerHTML = `<option value="">${isEn ? "None (Default)" : "不使用风格 LoRA（默认）"}</option>`;
      for (const l of sorted) {
        const o = document.createElement("option");
        o.value = l.name;
        if (l.tela_compatible === false) {
          o.disabled = true;
          o.textContent = `${l.name} (✗ 非H3架构/仅ComfyUI)`;
        } else {
          const tag = l.lora_kind === "turbo" ? "[加速] " : "[风格] ";
          o.textContent = `${tag}${l.name}`;
        }
        sel.appendChild(o);
      }
    }
    syncStyleLoraControls();
  }

  function renderTierAndSegments() {
    const dict = window.TELA_I18N?.DICT?.[state.language];
    const meta = currentModeMeta();
    const isEn = state.language === "en";
    const isImgMode = meta.id === "image" || meta.id === "edit";

    if ($("tierFieldLabel")) {
      $("tierFieldLabel").textContent = isImgMode
        ? isEn
          ? "Sampling Strategy"
          : "出图策略"
        : isEn
        ? "Quality & Speed"
        : "画质与速度";
    }

    const tierGrid = $("tierGrid");
    tierGrid.innerHTML = "";
    const tierList = isImgMode
      ? state.schema.image_quality_tiers || state.schema.quality_tiers
      : state.schema.quality_tiers;
    for (const tier of tierList) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `tier-card ${tier.id === state.qualityTier ? "active" : ""}`;
      const tTitle =
        (isImgMode ? dict?.image_tier_names?.[tier.id] : dict?.tier_names?.[tier.id]) || tier.label;
      const tDesc =
        (isImgMode ? dict?.image_tier_descs?.[tier.id] : dict?.tier_descs?.[tier.id]) || tier.desc;
      btn.innerHTML = `
        <div class="tier-title"><span>${tier.icon}</span><span>${escHtml(tTitle)}</span></div>
        <div class="tier-desc">${escHtml(tDesc)}</div>
      `;
      btn.addEventListener("click", () => {
        state.qualityTier = tier.id;
        if ($("advSteps")) $("advSteps").value = "";
        if ($("advKnots")) $("advKnots").value = "";
        if (tier.id === "custom") {
          state.customSteps = clampSteps(state.customSteps, isImgMode ? 28 : 20);
        }
        saveDraft();
        renderTierAndSegments();
        updateSpecReadout();
        if ($("advancedDetails")?.open) refreshCmdPreview();
      });
      tierGrid.appendChild(btn);
    }

    const customStepsRow = $("customStepsRow");
    if (customStepsRow) {
      const showCustomSteps = state.qualityTier === "custom";
      customStepsRow.hidden = !showCustomSteps;
      if (showCustomSteps) {
        const curSteps = clampSteps(state.customSteps, isImgMode ? 28 : 20);
        state.customSteps = curSteps;
        if ($("customStepsLabel")) {
          $("customStepsLabel").textContent = isEn ? "Custom Sampling Steps (1-100)" : "自定义采样步数 (1~100 步)";
        }
        if ($("customStepsUnit")) {
          $("customStepsUnit").textContent = isEn ? "steps" : "步";
        }
        if ($("customStepsSlider")) $("customStepsSlider").value = String(Math.min(60, curSteps));
        if ($("customStepsInput")) $("customStepsInput").value = String(curSteps);
        const quickBox = $("customStepsQuickGroup");
        if (quickBox) {
          quickBox.innerHTML = "";
          const presets = isImgMode ? [8, 16, 24, 30, 50] : [8, 12, 20, 30, 50];
          for (const sv of presets) {
            const qb = document.createElement("button");
            qb.type = "button";
            qb.className = `seg-btn ${curSteps === sv ? "active" : ""}`;
            qb.textContent = isEn ? `${sv}` : `${sv}步`;
            qb.addEventListener("click", () => {
              state.customSteps = sv;
              if ($("advSteps")) $("advSteps").value = "";
              saveDraft();
              renderTierAndSegments();
              updateSpecReadout();
              if ($("advancedDetails")?.open) refreshCmdPreview();
            });
            quickBox.appendChild(qb);
          }
        }
        if ($("customStepsTip")) {
          $("customStepsTip").textContent = isEn
            ? "Note: Official MiniMax-H3 PDD weights are distilled for 6 steps; 16-50 steps work best with non-PDD / custom fine-tuned checkpoints or LoRAs."
            : "说明：官方 PDD 蒸馏权重原生 6 步最快最稳；更高步数 (16~50步) 适合精细光影微调或非 PDD 微调权重。";
        }
      }
    }

    if ($("ratioFieldBlock")) {
      $("ratioFieldBlock").hidden = (meta.id === "edit" && state.resolution === "match_source") || Boolean(meta.supports_dub);
    }
    const ratioGroup = $("ratioGroup");
    ratioGroup.innerHTML = "";
    for (const r of state.schema.aspect_ratios) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `seg-btn ${r === state.aspectRatio ? "active" : ""}`;
      btn.textContent = r;
      btn.addEventListener("click", () => {
        state.aspectRatio = r;
        saveDraft();
        renderTierAndSegments();
        updateSpecReadout();
        if ($("advancedDetails")?.open) refreshCmdPreview();
      });
      ratioGroup.appendChild(btn);
    }

    const resGroup = $("resGroup");
    resGroup.innerHTML = "";
    if (meta.id === "edit") {
      const matchBtn = document.createElement("button");
      matchBtn.type = "button";
      matchBtn.className = `seg-btn ${state.resolution === "match_source" ? "active" : ""}`;
      matchBtn.textContent = isEn ? "Follow Source" : "跟随原图";
      matchBtn.addEventListener("click", () => {
        state.resolution = "match_source";
        if (state.canvas?.url) {
          autoMatchCanvasResolution(state.canvas.url, true);
        } else {
          saveDraft();
          renderTierAndSegments();
          updateSpecReadout();
        }
      });
      resGroup.appendChild(matchBtn);
    }
    const resPresetObj = isImgMode
      ? state.schema.image_resolution_presets || state.schema.resolution_presets
      : state.schema.resolution_presets;
    const imgLabels = {
      "1k": meta.id === "edit" ? "1K" : isEn ? "1K Std" : "1K 标准",
      "2k": meta.id === "edit" ? "2K" : isEn ? "2K HD" : "2K 高清",
      "3k": meta.id === "edit" ? "3K" : isEn ? "3K Ultra" : "3K 超清",
      "4k": meta.id === "edit" ? "4K" : isEn ? "4K Native" : "4K 原生",
    };
    for (const key of Object.keys(resPresetObj)) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `seg-btn ${key === state.resolution ? "active" : ""}`;
      btn.textContent = isImgMode && imgLabels[key] ? imgLabels[key] : key.toUpperCase();
      btn.addEventListener("click", () => {
        state.resolution = key;
        saveDraft();
        renderTierAndSegments();
        updateSpecReadout();
        if ($("advancedDetails")?.open) refreshCmdPreview();
      });
      resGroup.appendChild(btn);
    }
    const customResBtn = document.createElement("button");
    customResBtn.type = "button";
    customResBtn.className = `seg-btn ${state.resolution === "custom" ? "active" : ""}`;
    customResBtn.textContent = isEn ? "Custom" : "自定义";
    customResBtn.addEventListener("click", () => {
      state.resolution = "custom";
      saveDraft();
      renderTierAndSegments();
      updateSpecReadout();
      if ($("advancedDetails")?.open) refreshCmdPreview();
    });
    resGroup.appendChild(customResBtn);

    if ($("customResRow")) {
      $("customResRow").hidden = state.resolution !== "custom";
      $("customWidthInput").value = String(state.customWidth);
      $("customHeightInput").value = String(state.customHeight);
    }

    const durGroup = $("durationGroup");
    durGroup.innerHTML = "";
    const durList =
      meta.id === "fl2va"
        ? state.schema.fl2va_duration_presets || state.schema.duration_presets
        : state.schema.duration_presets;
    for (const d of durList) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `seg-btn ${Number(d.seconds) === Number(state.durationSeconds) ? "active" : ""}`;
      btn.textContent = d.label;
      btn.addEventListener("click", () => {
        state.durationSeconds = d.seconds;
        if ($("advFrames")) $("advFrames").value = "";
        saveDraft();
        renderTierAndSegments();
        updateSpecReadout();
      });
      durGroup.appendChild(btn);
    }

    if ($("durationSlider")) {
      $("durationSlider").value = String(Math.min(30, Math.max(1, Number(state.durationSeconds) || 5)));
    }
    if ($("durationInput")) {
      $("durationInput").value = String(state.durationSeconds || 5);
    }

    document.querySelectorAll("#audioModeGroup .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.audio === state.audioMode);
    });
    document.querySelectorAll("#batchCountGroup .seg-btn").forEach((b) => {
      b.classList.toggle("active", Number(b.dataset.batch) === Number(state.batchCount));
    });
    if ($("lastSeedBadge")) {
      $("lastSeedBadge").hidden = !state.lastSeed;
      $("lastSeedBadge").textContent = state.lastSeed ? `(${state.lastSeed})` : "";
    }
  }

  function updateSpecReadout() {
    if (!state.schema) return;
    const meta = currentModeMeta();
    const dims = getResolvedDimensions();
    const mp = ((dims.width * dims.height) / 1000000).toFixed(2);
    const getEffectiveStepsText = () => {
      const advS = $("advSteps")?.value?.trim();
      if (advS) return `${clampSteps(advS, 20)}步`;
      if (state.qualityTier === "custom") return `${clampSteps(state.customSteps, meta.is_video ? 20 : 28)}步`;
      if (!meta.is_video) {
        const it = (state.schema.image_quality_tiers || []).find((x) => x.id === state.qualityTier);
        if (it?.params?.native_pdd) return "6步(PDD)";
        if (it?.params?.steps) return `${it.params.steps}步`;
      }
      return "";
    };
    const stepsSuffix = getEffectiveStepsText();
    if (meta.supports_dub) {
      $("specReadout").textContent = state.language === "en" ? "Match Source Video · Lossless Dub" : "跟随源视频 · 无损换配音";
      updateHardwareGuard();
      return;
    }
    if (meta.is_video) {
      const explicitFrames = Number($("advFrames")?.value || 0);
      let frames;
      let secTxt;
      if (explicitFrames > 0) {
        frames = Math.round(explicitFrames);
        secTxt = `${Math.max(0.1, (frames - 1) / 24).toFixed(1)}秒`;
      } else {
        const secs = Math.max(0.25, Number(state.durationSeconds) || 5);
        const k = Math.max(1, Math.round((Math.round(secs * 24) - 1) / 4));
        frames = k * 4 + 1;
        secTxt = `${((frames - 1) / 24).toFixed(1)}秒`;
      }
      if (state.uiMode === "simple") {
        $("specReadout").textContent = `${dims.width}×${dims.height} · ${secTxt}`;
      } else {
        const sPart = state.qualityTier === "custom" || $("advSteps")?.value?.trim() ? ` · ${stepsSuffix}` : "";
        $("specReadout").textContent = `${dims.width}×${dims.height} (${mp}MP) · ${frames}帧 · ${secTxt}${sPart}`;
      }
    } else {
      if (state.uiMode === "simple") {
        $("specReadout").textContent = `${dims.width}×${dims.height} · 单张图像`;
      } else {
        const sPart = stepsSuffix ? ` · ${stepsSuffix}` : "";
        $("specReadout").textContent = `${dims.width}×${dims.height} (${mp}MP) · 单张图像${sPart}`;
      }
    }
    updateHardwareGuard();
  }

  function updatePromptCount() {
    $("promptCharCount").textContent = `${$("promptInput").value.length} 字`;
  }

  function insertTextAtCursor(textarea, text) {
    const start = textarea.selectionStart ?? textarea.value.length;
    const end = textarea.selectionEnd ?? textarea.value.length;
    const before = textarea.value.slice(0, start);
    const after = textarea.value.slice(end);
    textarea.value = before + text + after;
    const pos = start + text.length;
    textarea.focus();
    textarea.setSelectionRange(pos, pos);
    updatePromptCount();
    saveDraft();
  }

  function renderRefs() {
    if ($("clearRefsBtn")) {
      const hasAny =
        state.refs.length > 0 ||
        Boolean(state.firstFrame) ||
        Boolean(state.lastFrame) ||
        Boolean(state.extendVideo) ||
        Boolean(state.dubVideo) ||
        Boolean(state.canvas) ||
        Boolean(state.mask);
      $("clearRefsBtn").hidden = !hasAny;
    }
    const list = $("refList");
    list.innerHTML = "";
    list.hidden = state.refs.length === 0;
    let picIdx = 0;
    let vidIdx = 0;
    let audIdx = 0;
    state.refs.forEach((ref, idx) => {
      const tagLabel =
        ref.kind === "audio"
          ? `<Audio ${++audIdx}>`
          : ref.kind === "video"
          ? `<Video ${++vidIdx}>`
          : `<Picture ${++picIdx}>`;
      const row = document.createElement("div");
      row.className = "ref-item";

      let thumb;
      if (ref.kind === "audio") {
        thumb = document.createElement("button");
        thumb.type = "button";
        thumb.className = "ref-thumb-audio";
        thumb.textContent = "🎙️";
      } else {
        thumb = document.createElement(ref.kind === "video" ? "video" : "img");
        thumb.className = "ref-thumb";
        thumb.src = ref.url;
        if (ref.kind === "video") thumb.muted = true;
      }
      thumb.title = `点击插入 ${tagLabel} 到提示词`;
      thumb.addEventListener("click", () => insertTextAtCursor($("promptInput"), tagLabel));

      const info = document.createElement("div");
      info.className = "ref-info";
      const tagRow = document.createElement("div");
      tagRow.className = "ref-tag-row";
      const badge = document.createElement("span");
      badge.className =
        ref.kind === "audio"
          ? "ref-badge ref-badge-audio"
          : ref.kind === "video"
          ? "ref-badge ref-badge-video"
          : "ref-badge";
      badge.textContent = tagLabel;
      const nameSpan = document.createElement("span");
      nameSpan.className = "ref-name";
      nameSpan.title = ref.filename;
      nameSpan.textContent = ref.filename;
      tagRow.append(badge, nameSpan);
      info.appendChild(tagRow);

      if (ref.kind === "audio" && ref.url) {
        const audioEl = document.createElement("audio");
        audioEl.controls = true;
        audioEl.preload = "metadata";
        audioEl.className = "mini-audio-player";
        audioEl.src = ref.url;
        info.appendChild(audioEl);
      }

      const controls = document.createElement("div");
      controls.className = "ref-controls";

      const insertBtn = document.createElement("button");
      insertBtn.type = "button";
      insertBtn.className = "btn btn-ghost btn-xs";
      insertBtn.textContent = "插入";
      insertBtn.addEventListener("click", () => insertTextAtCursor($("promptInput"), tagLabel));

      let modeControl;
      if (ref.kind === "audio") {
        modeControl = document.createElement("span");
        modeControl.className = "ref-badge";
        modeControl.style.fontFamily = "inherit";
        modeControl.textContent = state.language === "en" ? "Voice Ref" : "音色参考";
      } else {
        const modeSel = document.createElement("select");
        modeSel.className = "ref-mode-select";
        const opts =
          ref.kind === "video"
            ? [
                ["default", "视频参考"],
                ["prompt", "仅语义"],
              ]
            : [
                ["match", "匹配画幅"],
                ["max", "高清原图"],
                ["prompt", "仅语义"],
              ];
        for (const [val, label] of opts) {
          const o = document.createElement("option");
          o.value = val;
          o.textContent = label;
          if (ref.mode === val) o.selected = true;
          modeSel.appendChild(o);
        }
        modeSel.addEventListener("change", () => {
          ref.mode = modeSel.value;
          saveDraft();
          if ($("advancedDetails")?.open) refreshCmdPreview();
        });
        modeControl = modeSel;
      }

      const upBtn = document.createElement("button");
      upBtn.type = "button";
      upBtn.className = "btn btn-ghost btn-xs";
      upBtn.textContent = "↑";
      upBtn.disabled = idx === 0;
      upBtn.addEventListener("click", () => {
        [state.refs[idx - 1], state.refs[idx]] = [state.refs[idx], state.refs[idx - 1]];
        renderRefs();
        saveDraft();
        if ($("advancedDetails")?.open) refreshCmdPreview();
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-ghost btn-xs";
      delBtn.textContent = "×";
      delBtn.addEventListener("click", () => {
        state.refs.splice(idx, 1);
        renderRefs();
        saveDraft();
        if ($("advancedDetails")?.open) refreshCmdPreview();
      });

      controls.append(insertBtn, modeControl, upBtn, delBtn);
      row.append(thumb, info, controls);
      list.appendChild(row);
    });
  }

  function addUploadedRef(up) {
    const isVideoMode = currentModeMeta().is_video;
    if (up.kind === "audio" && !isVideoMode) {
      toast("参考声音仅用于视频模式，已跳过音频文件", "error");
      return false;
    }
    const kind = up.kind === "audio" ? "audio" : up.kind === "video" ? "video" : "image";
    const mode = kind === "audio" ? "voice" : kind === "video" ? "default" : "match";
    state.refs.push({
      path: up.path,
      url: up.url,
      filename: up.original_name,
      kind,
      mode,
    });
    if (kind === "audio" && state.audioMode !== "generate") {
      state.audioMode = "generate";
      renderTierAndSegments();
      toast("已添加参考声音并自动切换为「自动配音」（点击「插入」可将 <Audio N> 加入提示词）", "ok");
    }
    renderRefs();
    saveDraft();
    if ($("advancedDetails")?.open) refreshCmdPreview();
    return true;
  }

  async function handleRefFiles(files) {
    for (const file of files) {
      try {
        const up = await uploadFile(file);
        addUploadedRef(up);
      } catch (err) {
        toast(err.message, "error");
      }
    }
  }

  function updateClearMediaBtn() {
    if ($("clearRefsBtn")) {
      const hasAny =
        state.refs.length > 0 ||
        Boolean(state.firstFrame) ||
        Boolean(state.lastFrame) ||
        Boolean(state.extendVideo) ||
        Boolean(state.dubVideo) ||
        Boolean(state.canvas) ||
        Boolean(state.mask);
      $("clearRefsBtn").hidden = !hasAny;
    }
  }

  function autoMatchCanvasResolution(imgUrl, quiet = false) {
    if (!imgUrl) return;
    const img = new Image();
    img.onload = () => {
      if (state.mode !== "edit") return;
      const nw = img.naturalWidth || 0;
      const nh = img.naturalHeight || 0;
      if (!nw || !nh) return;
      const edDef = getModeHardwareDefaults("edit");
      const maxEdge = Number(edDef.max_edge || 1600);
      const maxMp = Number(edDef.max_mp || 2.0);
      const maxArea = Math.round(maxMp * 1000000);
      let scale = 1.0;
      if (nw * nh > maxArea || Math.max(nw, nh) > maxEdge) {
        scale = Math.min(maxEdge / Math.max(nw, nh), Math.sqrt(maxArea / (nw * nh)));
      }
      const w = snap32(nw * scale, 1280);
      const h = snap32(nh * scale, 704);
      state.resolution = "match_source";
      state.customWidth = w;
      state.customHeight = h;
      if ($("customWidthInput")) $("customWidthInput").value = String(w);
      if ($("customHeightInput")) $("customHeightInput").value = String(h);
      renderTierAndSegments();
      updateSpecReadout();
      saveDraft();
      if ($("advancedDetails")?.open) refreshCmdPreview();
      if (!quiet) toast(`已按本机上限自动匹配原图 ${w}×${h}`, "info");
    };
    img.src = imgUrl;
  }

  function autoMatchFirstFrameRatio(imgUrl) {
    if (!imgUrl) return;
    const img = new Image();
    img.onload = () => {
      if (state.mode !== "fl2va") return;
      const nw = img.naturalWidth || 0;
      const nh = img.naturalHeight || 0;
      if (!nw || !nh) return;
      const target = nw / nh;
      const candidates = [
        ["16:9", 16 / 9],
        ["9:16", 9 / 16],
        ["1:1", 1],
        ["4:3", 4 / 3],
        ["3:4", 3 / 4],
      ];
      let best = candidates[0][0];
      let bestDiff = Infinity;
      for (const [label, r] of candidates) {
        const d = Math.abs(Math.log(target / r));
        if (d < bestDiff) {
          bestDiff = d;
          best = label;
        }
      }
      if (state.aspectRatio !== best) {
        state.aspectRatio = best;
        renderTierAndSegments();
        updateSpecReadout();
        saveDraft();
        if ($("advancedDetails")?.open) refreshCmdPreview();
        toast(`已按首帧自动匹配画幅比例 ${best}`, "info");
      }
    };
    img.src = imgUrl;
  }

  function renderSlot(slotKey, previewId, placeholderText) {
    const body = $(previewId);
    const data = state[slotKey];
    body.innerHTML = "";
    if (!data) {
      const span = document.createElement("span");
      span.className = "slot-placeholder";
      span.textContent = placeholderText;
      body.appendChild(span);
      updateClearMediaBtn();
      return;
    }
    const el = document.createElement(data.kind === "video" ? "video" : "img");
    el.src = data.url;
    if (data.kind === "video") el.muted = true;
    const clearBtn = document.createElement("button");
    clearBtn.type = "button";
    clearBtn.className = "slot-clear";
    clearBtn.textContent = "×";
    clearBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      state[slotKey] = null;
      renderSlot(slotKey, previewId, placeholderText);
      if (slotKey === "canvas") {
        state.mask = null;
        renderSlot("mask", "maskPreview", "+ 可选：黑白遮罩图");
      }
      if (slotKey === "canvas" || slotKey === "mask") {
        syncModeUI();
      }
    });
    body.append(el, clearBtn);
    updateClearMediaBtn();
  }

  function bindSlot(slotId, inputId, stateKey, previewId, placeholderText) {
    const slot = $(slotId);
    const input = $(inputId);
    const handleUploadedSlot = (up) => {
      state[stateKey] = up;
      renderSlot(stateKey, previewId, placeholderText);
      if (stateKey === "canvas") {
        state.mask = null;
        renderSlot("mask", "maskPreview", "+ 可选：黑白遮罩图");
        autoMatchCanvasResolution(up.url);
        syncModeUI();
      } else if (stateKey === "mask") {
        syncModeUI();
      } else if (stateKey === "firstFrame" && state.mode === "fl2va") {
        autoMatchFirstFrameRatio(up.url);
      }
      if ($("advancedDetails")?.open) refreshCmdPreview();
    };
    slot.addEventListener("click", () => input.click());
    slot.addEventListener("dragover", (e) => e.preventDefault());
    slot.addEventListener("drop", async (e) => {
      e.preventDefault();
      const file = e.dataTransfer?.files?.[0];
      if (!file) return;
      try {
        handleUploadedSlot(await uploadFile(file));
      } catch (err) {
        toast(err.message, "error");
      }
    });
    input.addEventListener("change", async () => {
      const file = input.files?.[0];
      if (!file) return;
      try {
        handleUploadedSlot(await uploadFile(file));
      } catch (err) {
        toast(err.message, "error");
      }
      input.value = "";
    });
  }

  function populateSelect(el, items, defaultLabel, valueKey = "name", labelFn = null) {
    const current = el.value;
    el.innerHTML = `<option value="">${defaultLabel}</option>`;
    for (const item of items || []) {
      const val = typeof item === "string" ? item : item[valueKey];
      const lbl = labelFn ? labelFn(item) : typeof item === "string" ? item : item.name;
      const opt = document.createElement("option");
      opt.value = val;
      opt.textContent = lbl;
      el.appendChild(opt);
    }
    if (current) el.value = current;
  }

  function populateCheckpointSelect() {
    if (!state.models) return;
    const meta = currentModeMeta();
    const list = meta.is_video
      ? state.models.video_checkpoints?.length
        ? state.models.video_checkpoints
        : state.models.diffusion_models
      : state.models.image_checkpoints?.length
      ? state.models.image_checkpoints
      : state.models.diffusion_models;
    const defaults = state.models.default_checkpoints || {};
    const autoName = defaults[meta.id] || (meta.is_video ? defaults.video : defaults.image);
    const defaultLabel = autoName
      ? `自动（${autoName}）`
      : meta.is_video
      ? "未检测到可用的 Pruned 视频模型"
      : "默认自动解析";
    populateSelect(
      $("advCheckpoint"),
      list,
      defaultLabel,
      "name",
      (c) => {
        const sizeTxt = c.size_mb ? `${c.size_mb} MB` : "";
        const compatTxt =
          c.tela_compatible === false
            ? "✗ 非Pruned/仅ComfyUI"
            : c.tela_compatible === true && c.compat_note
            ? "✓ Pruned"
            : "";
        const extra = [sizeTxt, compatTxt].filter(Boolean).join(" · ");
        return extra ? `${c.name} (${extra})` : c.name;
      }
    );
  }

  function populateAdvancedOptions() {
    const s = state.schema;
    const m = state.models;

    populateSelect(
      $("advPreset"),
      m.engine_presets,
      "自动（按当前画质档位）",
      "id",
      (p) => (p.available === false ? `${p.name}（缺少对应模型/LoRA）` : p.name)
    );
    populateCheckpointSelect();
    populateSelect($("advTextEncoder"), m.text_encoders, "自动匹配", "name");

    // LoRA keeps "none" option & marks incompatible non-H3 LoRAs disabled
    const loraEl = $("advLora");
    const prevLora = loraEl.value;
    loraEl.innerHTML = `
      <option value="">默认 / 不指定</option>
      <option value="none">强制禁用 (none)</option>
    `;
    for (const l of m.loras || []) {
      const o = document.createElement("option");
      o.value = l.name;
      if (l.tela_compatible === false) {
        o.disabled = true;
        o.textContent = `${l.name} (✗ 非H3架构/仅ComfyUI)`;
      } else {
        o.textContent = l.compat_note ? `${l.name} (${l.compat_note})` : l.name;
      }
      loraEl.appendChild(o);
    }
    if (prevLora) loraEl.value = prevLora;
    populateStyleLoraSelect();

    populateSelect($("advDial"), m.dials, "不使用", "name");
    populateSelect($("advRefmod"), m.refmods, "不使用", "name");
    populateSelect($("advControlnet"), m.controlnet, "不使用", "name");

    const vramEl = $("advVramBudget");
    vramEl.innerHTML = "";
    for (const v of s.vram_budgets) {
      const o = document.createElement("option");
      o.value = v;
      o.textContent = v === "auto" ? "auto（自动适配）" : v;
      vramEl.appendChild(o);
    }
    vramEl.value = state.config?.vram_budget || "auto";

    const ramEl = $("advRamBudget");
    if (ramEl) {
      ramEl.innerHTML = "";
      for (const r of s.ram_budgets || ["auto", "10gb", "16gb", "24gb", "32gb", "48gb"]) {
        const o = document.createElement("option");
        o.value = r;
        o.textContent = r === "auto" ? "auto（自动适配）" : r;
        ramEl.appendChild(o);
      }
      ramEl.value = state.config?.ram_budget || "auto";
    }
    if ($("advPreloadCodecs")) {
      $("advPreloadCodecs").value = state.config?.preload_codecs || "auto";
    }

    const fillQuant = (el, list) => {
      el.innerHTML = "";
      for (const q of list) {
        const o = document.createElement("option");
        o.value = q;
        o.textContent = q;
        el.appendChild(o);
      }
    };
    fillQuant($("advQuantDit"), s.quant_options.dit);
    fillQuant($("advQuantText"), s.quant_options.text);
    fillQuant($("advQuantVae"), s.quant_options.vae_video_dec);
    fillQuant($("advQuantAttn"), s.quant_options.attn);

    populateSelect($("advSampler"), s.samplers, "跟随档位");
    if ($("advGuidance")) {
      populateSelect(
        $("advGuidance"),
        (s.guidance_options || []).filter((g) => g.id),
        "默认（跟随模型）",
        "id",
        (g) => g.label
      );
    }

    const upEl = $("advUpscaler");
    upEl.innerHTML = "";
    for (const u of s.upscaler_options) {
      const o = document.createElement("option");
      o.value = u.spec;
      o.textContent = u.label;
      upEl.appendChild(o);
    }
    for (const u of m.upscalers || []) {
      const o = document.createElement("option");
      o.value = u.name;
      o.textContent = u.name;
      upEl.appendChild(o);
    }

    renderCustomPresets();
  }

  function renderCustomPresets() {
    const box = $("customPresetList");
    const list = state.models?.custom_presets || [];
    if (!list.length) {
      box.innerHTML = '<span class="muted-text">暂无自定义预设</span>';
      return;
    }
    box.innerHTML = "";
    for (const p of list) {
      const chip = document.createElement("span");
      chip.className = "preset-chip";
      const applyBtn = document.createElement("button");
      applyBtn.type = "button";
      applyBtn.textContent = p.name;
      applyBtn.title = "点击应用该预设参数";
      applyBtn.addEventListener("click", () => applyParamsToUI(p.params || {}));

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.textContent = "×";
      delBtn.title = "删除预设";
      delBtn.addEventListener("click", async () => {
        try {
          const res = await api(`/api/presets/custom/${encodeURIComponent(p.id)}`, { method: "DELETE" });
          state.models.custom_presets = res.custom_presets;
          renderCustomPresets();
        } catch (err) {
          toast(err.message, "error");
        }
      });
      chip.append(applyBtn, delBtn);
      box.appendChild(chip);
    }
  }

  function collectParams() {
    const dims = getResolvedDimensions();
    const effectiveSeed =
      state.reuseLastSeed && state.lastSeed
        ? String(state.lastSeed)
        : $("advSeed").value;
    const includeRefs =
      state.mode === "ref2va" ||
      state.mode === "fl2va" ||
      state.mode === "extend" ||
      state.mode === "dub" ||
      state.mode === "t2va" ||
      (state.mode === "image" && state.showOptionalRefs);
    const activeRefs = includeRefs
      ? state.refs.filter((r) => {
          if (state.mode === "t2va" || state.mode === "dub") return r.kind === "audio";
          if (state.mode === "image") return r.kind !== "audio";
          return true;
        })
      : [];
    const params = {
      mode: state.mode,
      prompt: $("promptInput").value,
      prompt_neg: $("promptNegInput").value,
      quality_tier: state.qualityTier,
      aspect_ratio: state.aspectRatio,
      resolution: state.resolution,
      width: state.resolution === "custom" || (state.resolution === "match_source" && state.canvas) ? dims.width : "",
      height: state.resolution === "custom" || (state.resolution === "match_source" && state.canvas) ? dims.height : "",
      duration_seconds: state.durationSeconds,
      audio_mode: state.audioMode,
      audio_file: state.audioFile?.path || "",
      audio_start: $("audioStartInput")?.value || "",
      audio_end: $("audioEndInput")?.value || "",
      batch_count: state.batchCount,
      refs: activeRefs.map((r) => ({
        path: r.path,
        kind: r.kind,
        mode: r.mode,
      })),
      first_frame: state.firstFrame?.path || "",
      last_frame: state.lastFrame?.path || "",
      extend_video: state.extendVideo?.path || "",
      extend_frames: $("extendFramesSelect")?.value || "",
      extend_no_audio: Boolean($("extendNoAudioCheck")?.checked),
      extend_soft: Boolean($("extendSoftCheck")?.checked),
      dub_video: state.dubVideo?.path || "",
      canvas: state.canvas?.path || "",
      mask: state.mask?.path || "",
      denoise: $("denoiseInput").value,
      preset: $("advPreset").value,
      checkpoint: $("advCheckpoint").value,
      text_encoder: $("advTextEncoder").value,
      vram_budget: $("advVramBudget").value,
      ram_budget: $("advRamBudget")?.value || "auto",
      preload_codecs: $("advPreloadCodecs")?.value || "auto",
      refiner_residency: $("advRefinerResidency")?.value || "",
      window_frames: $("advWindowFrames")?.value || "",
      lora: $("advLora").value,
      lora_strength: $("advLoraStrength").value,
      lora_mode: $("advLoraMode").value,
      style_lora: state.styleLora || "",
      style_lora_strength: state.styleLoraStrength || "0.75",
      style_lora_mode: state.styleLoraMode ?? "branch",
      quant: {
        dit: $("advQuantDit").value,
        text: $("advQuantText").value,
        vae_video_dec: $("advQuantVae").value,
        attn: $("advQuantAttn").value,
      },
      sampler: $("advSampler").value,
      steps:
        $("advSteps").value.trim() ||
        (state.qualityTier === "custom"
          ? String(clampSteps(state.customSteps, currentModeMeta().is_video ? 20 : 28))
          : ""),
      frames: $("advFrames").value,
      knots: $("advKnots").value,
      cfg: $("advCfg").value,
      shift: $("advShift").value,
      seed: effectiveSeed,
      spark: $("advSpark").value,
      spark_reblock_reuse: $("advSparkReblock").value,
      guidance: $("advGuidance")?.value || "",
      slg: $("advSlg")?.value?.trim() || "",
      facefix: Boolean($("advFacefix")?.checked),
      diff_diffusion: $("advDiffDiffusion")?.value || "",
      metadata: $("advMetadata")?.value || "",
      upscaler: $("advUpscaler").value,
      crf: $("advCrf").value,
      dial: $("advDial").value,
      dial_strength: $("advDialStrength").value,
      refmod: $("advRefmod")?.value || "",
      controlnet: $("advControlnet").value,
      control_media: state.controlMedia?.path || "",
      extra_args: $("advExtraArgs").value,
    };
    return params;
  }

  function applyParamsToUI(p) {
    if (p.mode) state.mode = p.mode;
    populateCheckpointSelect();
    if (typeof p.prompt === "string") $("promptInput").value = p.prompt;
    if (typeof p.prompt_neg === "string") {
      $("promptNegInput").value = p.prompt_neg;
      $("promptNegInput").hidden = !p.prompt_neg;
    }
    if (p.quality_tier) state.qualityTier = p.quality_tier;
    if (p.aspect_ratio) state.aspectRatio = p.aspect_ratio;
    if (p.resolution) state.resolution = p.resolution;
    if (p.resolution === "custom" && p.width && p.height) {
      state.customWidth = snap32(p.width, 1280);
      state.customHeight = snap32(p.height, 704);
    }
    if (p.duration_seconds) state.durationSeconds = p.duration_seconds;
    if (p.audio_mode) state.audioMode = p.audio_mode;
    if ($("audioStartInput")) $("audioStartInput").value = p.audio_start ?? "";
    if ($("audioEndInput")) $("audioEndInput").value = p.audio_end ?? "";
    if (p.denoise) {
      $("denoiseInput").value = p.denoise;
      $("denoiseValLabel").textContent = p.denoise;
    }

    const setVal = (id, val) => {
      if (val !== undefined && val !== null) $(id).value = val;
    };
    setVal("advPreset", p.preset ?? "");
    setVal("advCheckpoint", p.checkpoint ?? "");
    setVal("advTextEncoder", p.text_encoder ?? "");
    setVal("advVramBudget", p.vram_budget ?? "auto");
    setVal("advRamBudget", p.ram_budget ?? "auto");
    setVal("advPreloadCodecs", p.preload_codecs ?? "auto");
    if ($("advRefinerResidency")) $("advRefinerResidency").value = p.refiner_residency ?? "";
    setVal("advWindowFrames", p.window_frames ?? "");
    setVal("advLora", p.lora ?? "");
    setVal("advLoraStrength", p.lora_strength ?? "1.0");
    setVal("advLoraMode", p.lora_mode ?? "");
    state.styleLora = p.style_lora || "";
    state.styleLoraStrength = p.style_lora_strength || "0.75";
    state.styleLoraMode = p.style_lora_mode ?? "branch";
    syncStyleLoraControls();
    setVal("advSampler", p.sampler ?? "");
    if (p.quality_tier === "custom" && p.steps) {
      state.customSteps = clampSteps(p.steps, currentModeMeta().is_video ? 20 : 28);
      setVal("advSteps", "");
    } else {
      setVal("advSteps", p.steps ?? "");
    }
    setVal("advFrames", p.frames ?? "");
    setVal("advKnots", p.knots ?? "");
    setVal("advCfg", p.cfg ?? "");
    setVal("advShift", p.shift ?? "");
    setVal("advSeed", p.seed ?? "-1");
    setVal("advSpark", p.spark ?? "on");
    setVal("advSparkReblock", p.spark_reblock_reuse ?? "");
    if ($("advGuidance")) $("advGuidance").value = p.guidance ?? "";
    if ($("advSlg")) $("advSlg").value = p.slg ?? "";
    if ($("advFacefix")) $("advFacefix").checked = Boolean(p.facefix);
    if ($("advDiffDiffusion")) $("advDiffDiffusion").value = p.diff_diffusion ?? "";
    if ($("advMetadata")) $("advMetadata").value = p.metadata ?? "";
    if ($("extendFramesSelect")) $("extendFramesSelect").value = p.extend_frames ?? "";
    if ($("extendNoAudioCheck")) $("extendNoAudioCheck").checked = Boolean(p.extend_no_audio);
    if ($("extendSoftCheck")) $("extendSoftCheck").checked = Boolean(p.extend_soft);
    setVal("advUpscaler", p.upscaler ?? "");
    setVal("advCrf", p.crf ?? "16");
    setVal("advDial", p.dial ?? "");
    setVal("advDialStrength", p.dial_strength ?? "1.0");
    setVal("advRefmod", p.refmod ?? "");
    setVal("advControlnet", p.controlnet ?? "");
    setVal("advExtraArgs", p.extra_args ?? "");

    if (p.quant) {
      setVal("advQuantDit", p.quant.dit ?? "auto");
      setVal("advQuantText", p.quant.text ?? "auto");
      setVal("advQuantVae", p.quant.vae_video_dec ?? "auto");
      setVal("advQuantAttn", p.quant.attn ?? "auto");
    }

    renderModeTabs();
    renderTierAndSegments();
    syncModeUI();
    saveDraft();
    toast("已载入该作品的参数设置", "ok");
  }

  function syncProfileControlsToUI(ap, silent) {
    if (!ap) return;
    if (!silent) {
      for (const m of state.schema?.modes || []) {
        const mdDef = getModeHardwareDefaults(m.id);
        const existing = state.modeDrafts?.[m.id];
        if (existing) {
          existing.resolution = mdDef.resolution;
          existing.aspectRatio = mdDef.aspect_ratio || existing.aspectRatio;
          existing.qualityTier = mdDef.quality_tier || existing.qualityTier;
          if (m.is_video) {
            existing.durationSeconds = Number(mdDef.duration_seconds || 5);
            existing.audioMode = mdDef.audio_mode || existing.audioMode;
          }
        }
      }
      applyDefaultsToCurrentMode(state.mode, true);
    }
    if ($("advVramBudget") && ap.vram_budget) $("advVramBudget").value = ap.vram_budget;
    if ($("advRamBudget") && ap.ram_budget) $("advRamBudget").value = ap.ram_budget;
    if ($("advPreloadCodecs") && ap.preload_codecs) $("advPreloadCodecs").value = ap.preload_codecs;
    if ($("advRefinerResidency")) $("advRefinerResidency").value = ap.refiner_residency || "";
    if ($("advQuantVae") && ap.vae_video_dec) $("advQuantVae").value = ap.vae_video_dec;
    if ($("advWindowFrames")) {
      $("advWindowFrames").value = ap.window_frames && Number(ap.window_frames) > 0 ? String(ap.window_frames) : "";
    }
  }

  function updateHardwareGuard() {
    const bar = $("hwSpecWarning");
    const txtEl = $("hwSpecWarningText");
    if (!bar || !txtEl || !state.hardware?.active_profile || !state.schema) {
      if (bar) bar.hidden = true;
      return;
    }
    const meta = currentModeMeta();
    const prof = state.hardware.active_profile;
    const modeDef = getModeHardwareDefaults(meta.id);
    const reasons = [];

    if (meta.supports_dub) {
      $("specReadout").textContent = state.language === "en" ? "Match Source Video · Lossless Dub" : "跟随源视频 · 无损换配音";
      updateHardwareGuard();
      return;
    }
    if (meta.is_video) {
      const rank = { "480p": 1, "720p": 2, "1080p": 3 };
      const maxRes = modeDef.max_res || prof.safe_limits?.max_res || "1080p";
      const maxSecs = Number(modeDef.max_seconds || prof.safe_limits?.max_seconds || 15);
      const curRank =
        state.resolution === "custom"
          ? Math.max(state.customWidth, state.customHeight) > 1400
            ? 3
            : 2
          : rank[state.resolution] || 2;
      if (curRank > (rank[maxRes] || 3)) {
        reasons.push(
          state.language === "en"
            ? `Video resolution exceeds ${meta.id} limit (${maxRes.toUpperCase()})`
            : `当前视频清晰度高于本模式建议上限（${maxRes.toUpperCase()}）`
        );
      }
      if (Number(state.durationSeconds || 5) > maxSecs) {
        reasons.push(
          state.language === "en"
            ? `Duration ${state.durationSeconds}s exceeds recommended ${maxSecs}s`
            : `时长 ${state.durationSeconds}秒 超出本模式稳跑上限（${maxSecs}秒）`
        );
      }
    } else {
      const imgRank = { "1k": 1, "2k": 2, "3k": 3, "4k": 4 };
      const maxImgRes = modeDef.max_res || "4k";
      const curKey = state.resolution === "1.5k" ? "2k" : state.resolution;
      let curImgRank = imgRank[curKey] || 1;
      if (state.resolution === "custom" || state.resolution === "match_source") {
        const edge = Math.max(Number(state.customWidth || 0), Number(state.customHeight || 0));
        curImgRank = edge >= 3400 ? 4 : edge >= 2700 ? 3 : edge >= 1900 ? 2 : 1;
      }
      if (curImgRank > (imgRank[maxImgRes] || 4)) {
        reasons.push(
          state.language === "en"
            ? `Image size exceeds safe tier (${maxImgRes.toUpperCase()})`
            : `当前出图尺寸高于该配置建议上限（${maxImgRes.toUpperCase()}）`
        );
      }
    }
    bar.hidden = reasons.length === 0;
    if (reasons.length) {
      const pName = state.language === "en" ? prof.name_en : prof.name_zh;
      txtEl.textContent =
        state.language === "en"
          ? `Notice (${pName}): ${reasons.join("; ")}. May spill to disk and slow down.`
          : `提示（${pName}）：${reasons.join("，")}，可能大幅增加耗时或显存/内存压力。`;
    }
  }

  function renderHardwareUI() {
    const hw = state.hardware;
    if (!hw) return;
    const gpu = hw.gpu || {};
    const mem = hw.memory || {};
    const prof = hw.active_profile || {};
    const detectedEl = $("hwDetectedText");
    if (detectedEl) {
      const gpuName = gpu.available ? gpu.name.replace("NVIDIA GeForce ", "") : "No NVIDIA GPU";
      const vramTxt = gpu.vram_total_mb ? `${Math.round(gpu.vram_total_mb / 1024)}G显存` : "无独显";
      const ramTxt = mem.ram_total_gb ? `${Math.round(mem.ram_total_gb)}G内存` : "-内存";
      const enVram = gpu.vram_total_mb ? `${Math.round(gpu.vram_total_mb / 1024)}GB VRAM` : "No GPU";
      const enRam = mem.ram_total_gb ? `${Math.round(mem.ram_total_gb)}GB RAM` : "- RAM";
      const recBadge = prof.recommended_tier === "int4" ? "INT4" : prof.recommended_tier === "int8" ? "INT8" : "INT8/INT4";
      detectedEl.textContent =
        state.language === "en"
          ? `${gpuName} · ${enVram} / ${enRam} · Suggest ${recBadge}`
          : `${gpuName} · ${vramTxt} / ${ramTxt} · 建议 ${recBadge}`;
    }

    const sel = $("hwQuickSelect");
    if (sel) {
      sel.innerHTML = "";
      const autoOpt = document.createElement("option");
      autoOpt.value = "auto";
      autoOpt.textContent =
        state.language === "en"
          ? `Auto (${(hw.profiles || []).find((p) => p.id === hw.detected_profile_id)?.name_en || hw.detected_profile_id})`
          : `自动匹配 (${(hw.profiles || []).find((p) => p.id === hw.detected_profile_id)?.name_zh || hw.detected_profile_id})`;
      sel.appendChild(autoOpt);
      for (const p of hw.profiles || []) {
        const o = document.createElement("option");
        o.value = p.id;
        o.textContent = state.language === "en" ? p.name_en : p.name_zh;
        sel.appendChild(o);
      }
      sel.value = state.config?.hardware_profile && hw.mode === "manual" ? state.config.hardware_profile : "auto";
    }
    updateHardwareGuard();
  }

  function renderHardwareModal() {
    const hw = state.hardware;
    if (!hw) return;
    const gpu = hw.gpu || {};
    const mem = hw.memory || {};
    const disk = hw.disk || {};
    const prof = hw.active_profile || {};
    const isEn = state.language === "en";
    const summaryItems = [
      [isEn ? "GPU" : "显卡与架构", gpu.available ? `${gpu.name}${gpu.arch_label ? ` (${gpu.arch_label})` : ""}` : "未检测到"],
      [isEn ? "VRAM" : "显存容量", gpu.vram_total_mb ? `${gpu.vram_free_mb} / ${gpu.vram_total_mb} MB` : "-"],
      [isEn ? "System RAM" : "物理内存", mem.ram_total_gb ? `${mem.ram_avail_gb} / ${mem.ram_total_gb} GB` : "-"],
      [isEn ? "Spill Disk Free" : "缓存盘剩余空间", disk.free_gb ? `${disk.free_gb} GB` : "-"],
      [isEn ? "Active Profile" : "当前生效档位", (isEn ? prof.name_en : prof.name_zh) || hw.active_profile_id],
      [isEn ? "Model Quant" : "推荐权重精度", prof.recommended_tier === "int4" ? "INT4 轻量版 (11.8G)" : prof.recommended_tier === "int8" ? "INT8 Pruned 高画质" : "INT8 Pruned / INT4 皆可"],
    ];
    $("hwSummaryGrid").innerHTML = summaryItems
      .map(([k, v]) => `<div class="doc-item"><div class="doc-item-k">${escHtml(k)}</div><div class="doc-item-v">${escHtml(v)}</div></div>`)
      .join("");

    const warns = isEn ? hw.warnings_en || [] : hw.warnings_zh || [];
    const wBox = $("hwWarningsBox");
    wBox.hidden = warns.length === 0;
    wBox.innerHTML = warns.length ? `<ul>${warns.map((w) => `<li>${escHtml(w)}</li>`).join("")}</ul>` : "";

    const grid = $("hwProfilesGrid");
    grid.innerHTML = "";
    for (const p of hw.profiles || []) {
      const card = document.createElement("button");
      card.type = "button";
      const isDetected = p.id === hw.detected_profile_id;
      const isActive = p.id === hw.active_profile_id;
      card.className = `hw-profile-card ${isDetected ? "detected" : ""} ${isActive ? "active" : ""}`;
      const ap = p.apply_params || {};
      const lim = p.safe_limits || {};
      const badges = [
        isDetected ? `<span class="hw-badge hw-badge-detected">${isEn ? "Detected" : "本机匹配"}</span>` : "",
        isActive ? `<span class="hw-badge hw-badge-active">${isEn ? "Active" : "当前生效"}</span>` : "",
      ]
        .filter(Boolean)
        .join("");
      const md = p.mode_defaults || {};
      const imgDefRes = String(md.image?.resolution || "1k").toUpperCase();
      const flDur = md.fl2va?.duration_seconds || 3;
      const metaSub = md.ref2va
        ? `视频 ${String(md.ref2va.resolution || "").toUpperCase()}≤${md.ref2va.max_seconds || 5}s · 首尾帧 ${flDur}s · 文生图 ${imgDefRes} · 修图≤${md.edit?.max_edge || 1600}px`
        : `VRAM=${ap.vram_budget} · RAM=${ap.ram_budget} · ${String(lim.max_res || "720p").toUpperCase()} ≤${lim.max_seconds || 5}s`;
      card.innerHTML = `
        <div class="hw-profile-head">
          <span class="hw-profile-title">${escHtml(isEn ? p.name_en : p.name_zh)}</span>
          <span class="hw-badges">${badges}</span>
        </div>
        <div class="hw-profile-meta">${escHtml(metaSub)}</div>
        <div class="hw-profile-desc">${escHtml(isEn ? p.summary_en : p.summary_zh)}</div>
      `;
      card.addEventListener("click", () => applyHardwareProfile(p.id, false));
      grid.appendChild(card);
    }
  }

  async function applyHardwareProfile(profileId, silent = false) {
    try {
      const res = await api("/api/hardware/apply", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profile_id: profileId }),
      });
      state.config = res.config;
      state.hardware = res.hardware;
      const ap = res.applied_params || res.hardware?.active_profile?.apply_params;
      syncProfileControlsToUI(ap, silent);
      saveDraft();
      renderTierAndSegments();
      syncModeUI();
      updateSpecReadout();
      renderHardwareUI();
      if (!$("hardwareModal").hidden) renderHardwareModal();
      refreshDownloads();
      if (!silent) {
        const pName =
          state.language === "en"
            ? state.hardware?.active_profile?.name_en
            : state.hardware?.active_profile?.name_zh;
        toast(state.language === "en" ? `Applied profile: ${pName}` : `已切换硬件适配：${pName}`, "ok");
      }
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function renderStatusBar() {
    const engine = state.engine || {};
    const gpu = engine.gpu || {};
    const mem = state.hardware?.memory || {};
    const r = state.models?.readiness || {};

    $("engineVersionBadge").textContent = `tela ${engine.version || "?"}`;

    if (gpu.available) {
      const freeGb = (gpu.vram_free_mb / 1024).toFixed(1);
      const totalGb = (gpu.vram_total_mb / 1024).toFixed(1);
      $("gpuPillText").textContent = `${gpu.name.replace("NVIDIA GeForce ", "")} · ${freeGb}/${totalGb}G`;
      $("gpuDot").className = "dot dot-ok";
    } else {
      $("gpuPillText").textContent = "引擎 / GPU";
      $("gpuDot").className = "dot dot-warn";
    }

    const compatCkptCount = (state.models?.diffusion_models || []).filter(
      (c) => c.tela_compatible !== false
    ).length;
    if (r.ready_for_video) {
      $("modelPillText").textContent = `模型就绪 (${compatCkptCount})`;
      $("modelDot").className = "dot dot-ok";
    } else if (r.ready_for_image && r.has_ffmpeg && r.has_video_checkpoint && !r.has_video_vae_dec) {
      $("modelPillText").textContent = "缺视频解码 VAE";
      $("modelDot").className = "dot dot-warn";
    } else if (r.ready_for_image && r.has_ffmpeg) {
      $("modelPillText").textContent = "生图就绪";
      $("modelDot").className = "dot dot-warn";
    } else if (r.ready_for_image) {
      $("modelPillText").textContent = "缺 FFmpeg";
      $("modelDot").className = "dot dot-warn";
    } else {
      $("modelPillText").textContent = `需放置模型 (${compatCkptCount})`;
      $("modelDot").className = "dot dot-warn";
    }
    renderDaemonUI();

    const meta = currentModeMeta();
    let hints = [...(r.missing_hints || [])];
    const engineInstalled = Boolean(engine.installed);
    if (!meta.is_video && r.ready_for_image) {
      hints = [];
    }
    if (!engineInstalled) {
      hints.unshift(
        state.language === "en"
          ? "Official tela.exe engine is not installed yet — click 'Download Engine' below for 1-click setup."
          : "尚未安装官方 tela.exe 引擎：请点击下方「一键初始化引擎」自动下载安装。"
      );
    }
    if ($("bannerInitEngineBtn")) $("bannerInitEngineBtn").hidden = engineInstalled;
    if ($("bannerTryImageBtn")) {
      $("bannerTryImageBtn").hidden = !(engineInstalled && meta.is_video && !r.ready_for_video && r.ready_for_image);
    }
    $("readinessBanner").hidden = hints.length === 0;
    $("readinessList").innerHTML = hints.map((h) => `<li>${escHtml(h)}</li>`).join("");
  }

  function renderJobs() {
    const { active, queue, history } = state.jobs;
    const stopBtn = $("stopBtn");
    stopBtn.hidden = !active;
    if (active) {
      stopBtn.onclick = () => cancelJob(active.id);
    }

    const progressPanel = $("progressPanel");
    if (active) {
      progressPanel.hidden = false;
      $("progressBarFill").style.width = `${active.percent || 5}%`;
      const stepTxt = active.steps ? ` · 第 ${active.step}/${active.steps} 步` : "";
      $("progressStatusText").textContent = `正在执行：${active.mode_label}${stepTxt}`;
      $("progressNumbers").textContent = `${active.percent || 0}% · ${active.elapsed_sec || 0}s`;
      $("stageMeta").textContent = `${active.width}×${active.height} · 运行中`;

      const order = ["loading", "encoding", "sampling", "decoding", "muxing"];
      const curIdx = order.indexOf(active.stage);
      document.querySelectorAll("#progressStages .stage-step").forEach((el) => {
        const idx = order.indexOf(el.dataset.stage);
        el.classList.toggle("active", idx === curIdx);
        el.classList.toggle("done", idx >= 0 && idx < curIdx);
      });

      const telBox = $("progressTelemetry");
      if (telBox) {
        const chips = [active.speed_str, active.tops_str, active.eta_str].filter(Boolean);
        telBox.hidden = chips.length === 0;
        telBox.innerHTML = chips.map((c) => `<span class="telemetry-chip">${escHtml(c)}</span>`).join("");
      }

      const logEl = $("engineLog");
      logEl.textContent = (active.logs || []).join("\n");
      logEl.scrollTop = logEl.scrollHeight;
    } else {
      progressPanel.hidden = true;
    }

    const queueCard = $("queueCard");
    const items = [...queue, ...history.filter((h) => h.status === "failed").slice(0, 2)];
    queueCard.hidden = items.length === 0;
    if ($("clearQueueBtn")) $("clearQueueBtn").hidden = queue.length === 0;
    $("queueSummary").textContent = queue.length ? `排队中 ${queue.length} 项` : "最近异常诊断";
    const qList = $("queueList");
    qList.innerHTML = "";
    for (const j of items) {
      const row = document.createElement("div");
      row.className = "queue-item";
      const info = document.createElement("div");
      info.style.flex = "1";
      const titleEl = document.createElement("strong");
      titleEl.textContent = j.mode_label;
      const sepText = document.createTextNode(` · ${j.prompt || "无提示词"}`);
      info.append(titleEl, sepText);
      if (j.status === "failed") {
        const errDiv = document.createElement("div");
        errDiv.className = "muted-text";
        errDiv.style.color = "var(--danger)";
        errDiv.textContent = `失败：${j.error}`;
        info.appendChild(errDiv);
        if (j.diagnosis) {
          const diag = j.diagnosis;
          const isEn = state.language === "en";
          const dBox = document.createElement("div");
          dBox.className = "diag-box";
          dBox.innerHTML = `<div class="diag-title">${escHtml(isEn ? diag.title_en : diag.title_zh)}</div><div class="diag-advice">${escHtml(isEn ? diag.advice_en : diag.advice_zh)}</div>`;
          if (diag.action) {
            const fixBtn = document.createElement("button");
            fixBtn.type = "button";
            fixBtn.className = "btn btn-secondary btn-xs";
            fixBtn.style.alignSelf = "flex-start";
            fixBtn.textContent =
              diag.action === "downgrade_profile"
                ? isEn
                  ? "Downgrade Profile"
                  : "一键降档硬件适配"
                : diag.action === "open_models"
                ? isEn
                  ? "Open Models Setup"
                  : "打开模型配置下载"
                : isEn
                ? "Open Engine Doctor"
                : "打开引擎体检安装";
            fixBtn.addEventListener("click", () => {
              if (diag.action === "downgrade_profile" && diag.target_profile_id) {
                applyHardwareProfile(diag.target_profile_id, false);
              } else if (diag.action === "open_models") {
                openModal("modelsModal");
              } else if (diag.action === "open_engine") {
                openModal("engineModal");
              }
            });
            dBox.appendChild(fixBtn);
          }
          info.appendChild(dBox);
        }
      }
      const actGroup = document.createElement("div");
      actGroup.className = "inline-pair";
      if (j.status === "queued") {
        const upBtn = document.createElement("button");
        upBtn.type = "button";
        upBtn.className = "btn btn-ghost btn-xs";
        upBtn.textContent = "↑";
        upBtn.title = "上移";
        upBtn.addEventListener("click", async () => {
          const res = await api(`/api/jobs/${encodeURIComponent(j.id)}/move`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ direction: "up" }),
          });
          state.jobs = res.jobs;
          renderJobs();
        });
        const dnBtn = document.createElement("button");
        dnBtn.type = "button";
        dnBtn.className = "btn btn-ghost btn-xs";
        dnBtn.textContent = "↓";
        dnBtn.title = "下移";
        dnBtn.addEventListener("click", async () => {
          const res = await api(`/api/jobs/${encodeURIComponent(j.id)}/move`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ direction: "down" }),
          });
          state.jobs = res.jobs;
          renderJobs();
        });
        actGroup.append(upBtn, dnBtn);
      }
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-ghost btn-xs";
      btn.textContent = j.status === "queued" ? "取消" : "查看";
      btn.addEventListener("click", () => {
        if (j.status === "queued") cancelJob(j.id);
        else toast(j.error || "任务异常", "error");
      });
      actGroup.appendChild(btn);
      row.append(info, actGroup);
      qList.appendChild(row);
    }
  }

  function openLightbox(url) {
    if (!url || !$("lightboxModal")) return;
    $("lightboxImg").src = url;
    $("lightboxModal").hidden = false;
  }

  function showOutputInPreview(item) {
    state.activeOutput = item;
    const empty = $("previewEmpty");
    const vid = $("previewVideo");
    const img = $("previewImage");
    const actions = $("previewActions");
    const metaDetails = $("previewMetaDetails");

    if (!item) {
      empty.hidden = false;
      vid.hidden = true;
      img.hidden = true;
      actions.hidden = true;
      if (metaDetails) metaDetails.hidden = true;
      if ($("actNativeExtend")) $("actNativeExtend").hidden = true;
      if ($("actRedubVideo")) $("actRedubVideo").hidden = true;
      if ($("actContinueLastFrame")) $("actContinueLastFrame").hidden = true;
      return;
    }

    empty.hidden = true;
    actions.hidden = false;
    if ($("actNativeExtend")) $("actNativeExtend").hidden = item.type !== "video";
    if ($("actRedubVideo")) $("actRedubVideo").hidden = item.type !== "video";
    if ($("actContinueLastFrame")) {
      $("actContinueLastFrame").hidden = item.type !== "video";
    }
    $("actDownload").href = item.url;
    $("actDownload").download = item.name;
    $("stageMeta").textContent = item.meta?.width
      ? `${item.meta.width}×${item.meta.height} · ${item.size_mb} MB`
      : `${item.size_mb} MB`;

    if (metaDetails && $("previewMetaBar")) {
      const m = item.meta || {};
      const lines = [];
      if (m.mode_label) lines.push(`<div><strong>模式：</strong>${escHtml(m.mode_label)}</div>`);
      if (m.resolved_checkpoint) lines.push(`<div><strong>模型：</strong><span class="mono">${escHtml(m.resolved_checkpoint)}</span></div>`);
      if (m.seed) lines.push(`<div><strong>种子：</strong><span class="mono">${escHtml(m.seed)}</span></div>`);
      if (m.width) lines.push(`<div><strong>规格：</strong><span class="mono">${escHtml(m.width)}×${escHtml(m.height)} · ${escHtml(m.frames || 1)}帧</span></div>`);
      if (m.elapsed_sec) lines.push(`<div><strong>耗时：</strong><span class="mono">${escHtml(m.elapsed_sec)}s</span></div>`);
      if (m.prompt) lines.push(`<div><strong>提示词：</strong>${escHtml(m.prompt)}</div>`);
      metaDetails.hidden = lines.length === 0;
      $("previewMetaBar").innerHTML = lines.join("");
    }

    if (item.type === "video") {
      img.hidden = true;
      vid.hidden = false;
      vid.src = item.url;
      vid.play().catch(() => {});
    } else {
      vid.hidden = true;
      vid.pause();
      img.hidden = false;
      img.src = item.url;
    }
  }

  function renderOutputs() {
    const grid = $("historyGrid");
    const q = (state.historySearch || "").trim().toLowerCase();
    const filtered = (state.outputs || []).filter((item) => {
      if (state.historyFilter === "video" && item.type !== "video") return false;
      if (state.historyFilter === "image" && item.type !== "image") return false;
      if (state.historyFilter === "favorites" && !item.is_favorite) return false;
      if (q) {
        const hay = `${item.name} ${item.meta?.prompt || ""} ${item.meta?.mode_label || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (!filtered.length) {
      grid.innerHTML = `<div class="muted-text">${
        state.outputs.length ? "当前筛选条件下没有匹配作品" : "暂无历史生成记录"
      }</div>`;
      return;
    }
    grid.innerHTML = "";
    for (const item of filtered) {
      const card = document.createElement("div");
      card.className = "history-item";

      const thumb = document.createElement("div");
      thumb.className = "history-thumb";
      if (state.batchSelectMode) {
        const chk = document.createElement("input");
        chk.type = "checkbox";
        chk.className = "history-check";
        chk.checked = state.selectedOutputs.has(item.name);
        chk.addEventListener("click", (e) => e.stopPropagation());
        chk.addEventListener("change", () => {
          if (chk.checked) state.selectedOutputs.add(item.name);
          else state.selectedOutputs.delete(item.name);
          updateBatchDeleteBtn();
        });
        card.appendChild(chk);
      }
      if (item.type === "video" && item.thumb_url) {
        const img = document.createElement("img");
        img.src = item.thumb_url;
        img.loading = "lazy";
        img.alt = item.name;
        img.onerror = () => {
          const vid = document.createElement("video");
          vid.src = item.url;
          vid.muted = true;
          vid.preload = "metadata";
          thumb.innerHTML = "";
          thumb.appendChild(vid);
        };
        thumb.appendChild(img);
      } else {
        const media = document.createElement(item.type === "video" ? "video" : "img");
        media.src = item.url;
        if (item.type === "image") media.loading = "lazy";
        if (item.type === "video") {
          media.muted = true;
          media.preload = "metadata";
        }
        thumb.appendChild(media);
      }
      thumb.addEventListener("click", () => showOutputInPreview(item));

      const meta = document.createElement("div");
      meta.className = "history-meta";
      const name = document.createElement("div");
      name.className = "history-name";
      name.textContent = item.meta?.mode_label ? `${item.meta.mode_label} · ${item.size_mb}M` : item.name;
      name.title = item.name;

      const acts = document.createElement("div");
      acts.className = "history-actions";
      const reuseBtn = document.createElement("button");
      reuseBtn.type = "button";
      reuseBtn.className = "btn btn-ghost btn-xs";
      reuseBtn.textContent = "复用";
      reuseBtn.addEventListener("click", () => {
        if (item.meta?.params) applyParamsToUI(item.meta.params);
        else toast("该文件无参数记录", "error");
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-ghost btn-xs";
      delBtn.textContent = "删除";
      delBtn.addEventListener("click", async () => {
        try {
          const res = await api(`/api/outputs/${encodeURIComponent(item.name)}`, { method: "DELETE" });
          state.outputs = res.outputs;
          if (state.activeOutput?.name === item.name) {
            showOutputInPreview(state.outputs[0] || null);
          }
          renderOutputs();
        } catch (err) {
          toast(err.message, "error");
        }
      });

      const favBtn = document.createElement("button");
      favBtn.type = "button";
      favBtn.className = `btn btn-ghost btn-xs fav-btn ${item.is_favorite ? "active" : ""}`;
      favBtn.textContent = item.is_favorite ? "★" : "☆";
      favBtn.title = item.is_favorite ? "取消收藏" : "收藏作品";
      favBtn.addEventListener("click", async () => {
        try {
          const res = await api(`/api/outputs/${encodeURIComponent(item.name)}/favorite`, { method: "POST" });
          state.outputs = res.outputs;
          renderOutputs();
        } catch (err) {
          toast(err.message, "error");
        }
      });

      acts.append(reuseBtn, delBtn, favBtn);
      meta.append(name, acts);
      card.append(thumb, meta);
      grid.appendChild(card);
    }
  }

  function renderPromptTemplatesMenu() {
    const menu = $("promptTemplatesMenu");
    if (!menu) return;
    menu.innerHTML = "";

    const saveRow = document.createElement("button");
    saveRow.type = "button";
    saveRow.className = "popover-item";
    saveRow.innerHTML = `<div><div class="popover-item-title">+ 将当前提示词存为模板</div><div class="popover-item-desc">保存到本地，随时一键填入</div></div>`;
    saveRow.addEventListener("click", async () => {
      const txt = $("promptInput").value.trim();
      if (!txt) return toast("请先在输入框填写提示词", "error");
      const name = prompt("给这条提示词模板起个名字：", `${currentModeMeta().label} 模板`);
      if (!name || !name.trim()) return;
      try {
        const res = await api("/api/prompt-templates", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: name.trim(), mode: state.mode, prompt: txt }),
        });
        state.promptTemplates = res.prompt_templates || [];
        renderPromptTemplatesMenu();
        toast("提示词模板已保存", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    });
    menu.appendChild(saveRow);

    const div = document.createElement("div");
    div.className = "popover-divider";
    menu.appendChild(div);

    const list = state.promptTemplates || [];
    for (const tpl of list) {
      const row = document.createElement("div");
      row.className = "popover-item";

      const left = document.createElement("div");
      left.style.flex = "1";
      const title = document.createElement("div");
      title.className = "popover-item-title";
      title.textContent = tpl.name;
      const desc = document.createElement("div");
      desc.className = "popover-item-desc";
      desc.textContent = tpl.desc || tpl.prompt.slice(0, 36);
      left.append(title, desc);
      row.appendChild(left);

      row.addEventListener("click", () => {
        if (tpl.mode && tpl.mode !== state.mode) {
          switchMode(tpl.mode);
        }
        $("promptInput").value = tpl.prompt || "";
        updatePromptCount();
        saveDraft();
        menu.hidden = true;
        toast(`已应用模板「${tpl.name}」`, "ok");
      });

      if (tpl.source === "custom") {
        const del = document.createElement("button");
        del.type = "button";
        del.className = "btn btn-ghost btn-xs";
        del.textContent = "×";
        del.addEventListener("click", async (e) => {
          e.stopPropagation();
          try {
            const res = await api(`/api/prompt-templates/${encodeURIComponent(tpl.id)}`, { method: "DELETE" });
            state.promptTemplates = res.prompt_templates || [];
            renderPromptTemplatesMenu();
          } catch (err) {
            toast(err.message, "error");
          }
        });
        row.appendChild(del);
      }
      menu.appendChild(row);
    }
  }

  async function submitJob(immediate) {
    try {
      const params = collectParams();
      const res = await api("/api/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(params),
      });
      state.jobs = res.jobs;
      if (res.last_seed) state.lastSeed = res.last_seed;
      renderTierAndSegments();
      renderJobs();
      const cnt = (res.jobs_created || []).length || 1;
      toast(
        immediate
          ? cnt > 1
            ? `已提交 ${cnt} 个批量生成任务`
            : "已提交生成任务"
          : `已加入渲染队列（${cnt} 个任务）`,
        "ok"
      );
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function cancelJob(jobId) {
    try {
      await api(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, { method: "POST" });
      toast("已发送停止信号");
      await pollJobs();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  let prevActiveId = null;
  let lastHistoryId = null;
  async function pollJobs() {
    try {
      const snap = await api("/api/jobs");
      const nowActiveId = snap.active?.id || null;
      const latestHist = snap.history?.[0] || null;
      const newHistArrived = Boolean(latestHist && latestHist.id !== lastHistoryId);
      const finishedPrev = (prevActiveId && prevActiveId !== nowActiveId) || newHistArrived;
      prevActiveId = nowActiveId;
      if (latestHist) lastHistoryId = latestHist.id;
      state.jobs = snap;
      if (snap.daemon) {
        state.daemon = snap.daemon;
        renderDaemonUI();
      }
      renderJobs();

      if (finishedPrev && latestHist) {
        const outRes = await api("/api/outputs");
        state.outputs = outRes.outputs || [];
        renderOutputs();
        if (latestHist.status === "completed") {
          const matchedOut = state.outputs.find((o) => o.name === latestHist.output_name) || state.outputs[0];
          if (matchedOut) showOutputInPreview(matchedOut);
          if (state.soundOnComplete && window.TELA_TOOLS?.playDoneChime) {
            window.TELA_TOOLS.playDoneChime();
          }
          toast("生成完成！", "ok");
        } else if (latestHist.status === "failed") {
          toast(`生成失败：${latestHist.error}`, "error");
        }
      }
    } catch (_) {}
  }

  async function pollGpu() {
    try {
      const gpu = await api("/api/gpu");
      if (state.engine) {
        state.engine.gpu = gpu;
      }
      if (state.hardware) {
        state.hardware.gpu = gpu;
        if (gpu.memory) state.hardware.memory = gpu.memory;
        renderHardwareUI();
      }
      renderStatusBar();
    } catch (_) {}
  }

  function renderModelsModal() {
    const m = state.models || {};
    const r = m.readiness || {};
    const vaeOk = Boolean(r.has_vae && r.has_video_vae_dec);
    const vaeTxt =
      r.has_vae && !r.has_video_vae_dec
        ? `${m.vae?.length || 0} 个 (缺 INT8 解码)`
        : `${m.vae?.length || 0} 个`;
    const tiles = [
      ["主模型 (diffusion_models)", r.has_checkpoint, `${m.diffusion_models?.length || 0} 个`],
      ["文本编码器 (text_encoders)", r.has_text_encoder, `${m.text_encoders?.length || 0} 个`],
      ["VAE (vae)", vaeOk, vaeTxt],
      ["FFmpeg 视频封装", r.has_ffmpeg, r.has_ffmpeg ? "已就绪" : "未检测到"],
    ];
    $("modelChecklist").innerHTML = tiles
      .map(
        ([label, ok, val]) => `
        <div class="check-tile ${ok ? "ok" : "missing"}">
          <div class="muted-text">${label}</div>
          <div style="font-weight:700;margin-top:3px;color:${ok ? "var(--ok)" : "var(--warn)"}">${
          ok ? "✓ " : "! "
        }${val}</div>
        </div>`
      )
      .join("");

    $("cfgModelsDir").value = state.config?.models_dir || "models";
    $("cfgComfyDir").value = state.config?.comfyui_models_dir || "";
    $("cfgOutputsDir").value = state.config?.outputs_dir || "outputs";
    $("cfgPortableCache").checked = state.config?.portable_cache !== false;
    if ($("cfgHfMirror")) $("cfgHfMirror").value = state.config?.hf_mirror || "hf-mirror";
    refreshDownloads();

    const rootsHtml = (m.roots || []).length
      ? `<div style="margin-bottom:8px;padding-bottom:6px;border-bottom:1px solid var(--border)"><strong>已挂载模型目录 (${m.roots.length})</strong><div class="muted-text">支持共用 ComfyUI 目录（只读复用，零额外磁盘占用）</div><ul style="margin:4px 0 0 18px;padding:0">${m.roots
          .map((r) => `<li class="mono">${escHtml(r)}</li>`)
          .join("")}</ul></div>`
      : "";

    const groups = [
      ["主模型", m.diffusion_models],
      ["文本编码器", m.text_encoders],
      ["VAE", m.vae],
      ["LoRA", m.loras],
      ["Dial / ControlNet / Upscaler", [...(m.dials || []), ...(m.controlnet || []), ...(m.upscalers || [])]],
    ];
    $("scannedModelsBox").innerHTML =
      rootsHtml +
      groups
        .map(([name, list]) => {
          const items = (list || [])
            .map((x) => {
              const badge =
                x.tela_compatible === false
                  ? ' <span style="color:var(--warn)">[非Pruned/仅ComfyUI]</span>'
                  : x.tela_compatible === true && x.compat_note
                  ? ' <span style="color:var(--ok)">[tela 兼容]</span>'
                  : "";
              return `<li>${escHtml(x.name)} <span class="muted-text">(${escHtml(x.size_mb || 0)} MB)</span>${badge}</li>`;
            })
            .join("");
          return `<div><strong>${escHtml(name)} (${list?.length || 0})</strong>${
            items ? `<ul style="margin:4px 0 8px 18px;padding:0">${items}</ul>` : '<div class="muted-text" style="margin-bottom:6px">空</div>'
          }</div>`;
        })
        .join("");
  }

  function renderDownloadsUI() {
    const tasks = state.downloads?.tasks || [];
    const taskMap = Object.fromEntries(tasks.map((tk) => [tk.id, tk]));

    // 0. Recommended Bundle bar inside Models modal
    const bp = state.downloads?.bundle_preview;
    if ($("bundleInfoText") && bp) {
      if (bp.missing_count === 0) {
        $("bundleInfoText").textContent =
          state.language === "en"
            ? "All models recommended for your hardware are ready."
            : "当前硬件档位所需推荐模型已全部就绪！";
        if ($("downloadBundleBtn")) $("downloadBundleBtn").disabled = true;
      } else {
        $("bundleInfoText").textContent =
          state.language === "en"
            ? `Missing ${bp.missing_count} recommended file(s) (~${bp.required_gb} GB · Free ${bp.free_gb} GB)`
            : `本机配置还缺 ${bp.missing_count} 个推荐组件（约需 ${bp.required_gb} GB · 磁盘剩余 ${bp.free_gb} GB）`;
        if ($("downloadBundleBtn")) $("downloadBundleBtn").disabled = false;
      }
    }
    const anyModelDl = tasks.some((tk) => tk.id.startsWith("model_") && tk.status === "downloading");
    if ($("cancelBundleBtn")) $("cancelBundleBtn").hidden = !anyModelDl;

    // 1. Model catalog inside Models modal
    const catBox = $("modelCatalogBox");
    if (catBox) {
      catBox.innerHTML = "";
      const rawCatalog = [...(state.downloads?.catalog || [])];
      rawCatalog.sort((a, b) => Number(Boolean(b.recommended_for_hw)) - Number(Boolean(a.recommended_for_hw)));
      for (const item of rawCatalog) {
        const row = document.createElement("div");
        row.className = "catalog-row";
        const tk = taskMap[`model_${item.id}`];
        const title = state.language === "en" ? item.title_en : item.title_zh;
        const info = document.createElement("div");
        info.className = "catalog-row-info";
        const subParts = [`${item.name} · ${item.size_gb} GB`];
        if (tk && tk.status === "downloading") {
          subParts.push(`下载中 ${tk.percent}% (${tk.downloaded_mb}/${tk.total_mb} MB · ${tk.speed_mb_s} MB/s)`);
        } else if (tk && tk.status === "failed") {
          subParts.push(`失败：${tk.error}`);
        } else if (item.partial_mb > 0 && !item.installed) {
          subParts.push(`可续传：已缓存 ${item.partial_mb} MB`);
        }
        const recHtml = item.recommended_for_hw ? `<span class="catalog-rec-badge">${escHtml(t("hw_rec_badge"))}</span>` : "";
        info.innerHTML = `<div class="catalog-row-title">${escHtml(title)}${recHtml}</div><div class="catalog-row-sub mono">${escHtml(subParts.join(" · "))}</div>`;

        const act = document.createElement("div");
        if (item.installed) {
          const badge = document.createElement("span");
          badge.className = "ref-badge";
          badge.style.color = "var(--ok)";
          badge.textContent = state.language === "en" ? "Installed" : "已就绪";
          act.appendChild(badge);
        } else if (tk && (tk.status === "downloading" || tk.status === "installing")) {
          const cancelBtn = document.createElement("button");
          cancelBtn.type = "button";
          cancelBtn.className = "btn btn-ghost btn-xs";
          cancelBtn.textContent = state.language === "en" ? "Pause" : "暂停";
          cancelBtn.addEventListener("click", async () => {
            await api(`/api/downloads/${encodeURIComponent(tk.id)}/cancel`, { method: "POST" });
            refreshDownloads();
          });
          act.appendChild(cancelBtn);
        } else {
          const dlBtn = document.createElement("button");
          dlBtn.type = "button";
          dlBtn.className = "btn btn-secondary btn-xs";
          dlBtn.textContent = item.partial_mb > 0 ? "继续下载" : state.language === "en" ? "Download" : "一键下载";
          dlBtn.addEventListener("click", async () => {
            try {
              const mirror = $("cfgHfMirror")?.value || "hf-mirror";
              await api("/api/downloads/model", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ model_id: item.id, mirror }),
              });
              toast(`已开始下载 ${item.name}`, "ok");
              refreshDownloads();
            } catch (err) {
              toast(err.message, "error");
            }
          });
          act.appendChild(dlBtn);
        }
        row.append(info, act);
        catBox.appendChild(row);
      }
    }

    // 2. Engine / FFmpeg tasks inside Engine modal
    const engBox = $("engineDlTasks");
    if (engBox) {
      const relevant = tasks.filter((tk) => tk.id === "engine_latest" || tk.id === "tool_ffmpeg");
      engBox.innerHTML = "";
      for (const tk of relevant) {
        const row = document.createElement("div");
        row.className = "catalog-row";
        const info = document.createElement("div");
        info.className = "catalog-row-info";
        const detail =
          tk.status === "downloading"
            ? `${tk.percent}% · ${tk.downloaded_mb}/${tk.total_mb} MB · ${tk.speed_mb_s} MB/s`
            : tk.status === "installing"
            ? "正在解压并安装..."
            : tk.status === "completed"
            ? "已完成并生效"
            : tk.status === "failed"
            ? `失败：${tk.error}`
            : tk.status;
        info.innerHTML = `<div class="catalog-row-title">${escHtml(tk.label)}</div><div class="catalog-row-sub mono">${escHtml(detail)}</div>`;
        row.appendChild(info);
        if (tk.status === "downloading") {
          const cancelBtn = document.createElement("button");
          cancelBtn.type = "button";
          cancelBtn.className = "btn btn-ghost btn-xs";
          cancelBtn.textContent = "取消";
          cancelBtn.addEventListener("click", async () => {
            await api(`/api/downloads/${encodeURIComponent(tk.id)}/cancel`, { method: "POST" });
            refreshDownloads();
          });
          row.appendChild(cancelBtn);
        }
        engBox.appendChild(row);
      }
    }
  }

  let prevActiveDlCount = 0;
  async function refreshDownloads() {
    try {
      const mirror = $("cfgHfMirror")?.value || state.config?.hf_mirror || "hf-mirror";
      const res = await api(`/api/downloads?mirror=${encodeURIComponent(mirror)}`);
      state.downloads = res;
      if ($("dlCudaTag") && res.recommended_cuda && !$("dlCudaTag").dataset.touched) {
        $("dlCudaTag").value = res.recommended_cuda;
      }
      renderDownloadsUI();

      const activeNow = (res.tasks || []).filter((t) => t.status === "downloading" || t.status === "installing").length;
      if (prevActiveDlCount > 0 && activeNow === 0) {
        const doc = await api("/api/doctor", { method: "POST" });
        state.engine = doc.engine;
        if (doc.hardware) state.hardware = doc.hardware;
        state.models = doc.models;
        state.backups = doc.backups || [];
        renderStatusBar();
        renderHardwareUI();
        populateAdvancedOptions();
        if (!$("modelsModal").hidden) renderModelsModal();
        if (!$("engineModal").hidden) renderEngineModal();
        toast("下载任务已处理完成并刷新环境状态", "ok");
      }
      prevActiveDlCount = activeNow;
    } catch (_) {}
  }

  function renderEngineModal() {
    if ($("cfgGithubProxy")) $("cfgGithubProxy").value = state.config?.github_proxy || "";
    if ($("cfgGithubRepo")) $("cfgGithubRepo").value = state.config?.github_repo || "wucan669530-svg/Chengcan-Tela-Studio";
    if ($("cacheStatsText") && state.cacheStats) {
      $("cacheStatsText").textContent = `临时上传与提示词缓存：${state.cacheStats.file_count} 个文件 · ${state.cacheStats.total_mb} MB`;
    }
    if ($("dlCudaTag") && state.downloads?.recommended_cuda && !$("dlCudaTag").dataset.touched) {
      $("dlCudaTag").value = state.downloads.recommended_cuda;
    }
    renderDaemonUI();
    refreshDownloads();
    const e = state.engine || {};
    const doc = e.doctor || {};
    const gpu = doc.gpu || e.gpu || {};
    const build = doc.build || {};
    const media = doc.media || {};
    const items = [
      ["引擎版本", `${e.version || "未知"} (${e.abi || "-"})`],
      ["CUDA 工具链", `${build.cuda_toolkit || "-"} · L2 Hint: ${build.l2_hints ? "开" : "关"}`],
      ["GPU 显卡", `${gpu.name || "未检测到"}${gpu.kernel_image_ok === true ? " ✓" : ""}`],
      ["可用显存", gpu.vram_total_mb ? `${gpu.vram_free_mb} / ${gpu.vram_total_mb} MB` : "-"],
      ["系统内存", doc.host?.ram_total_mb ? `${doc.host.ram_avail_mb} / ${doc.host.ram_total_mb} MB` : "-"],
      [
        "WDDM 锁页安全区",
        doc.host?.pin_free_bytes
          ? `${(doc.host.pin_free_bytes / (1024 * 1024 * 1024)).toFixed(1)} GB (${doc.host.allow_pin ? "已启用" : "禁用"})`
          : "-",
      ],
      [
        "FFmpeg",
        media.ffmpeg || state.models?.readiness?.has_ffmpeg
          ? "已就绪"
          : "未检测到（可点击上方一键安装便携版）",
      ],
    ];
    $("doctorSummaryGrid").innerHTML = items
      .map(([k, v]) => `<div class="doc-item"><div class="doc-item-k">${escHtml(k)}</div><div class="doc-item-v">${escHtml(v)}</div></div>`)
      .join("");

    const bList = $("backupList");
    if (!state.backups.length) {
      bList.innerHTML = '<span class="muted-text">暂无历史备份</span>';
    } else {
      bList.innerHTML = "";
      for (const b of state.backups) {
        const row = document.createElement("div");
        row.className = "backup-row";
        row.innerHTML = `<span class="mono">${b.name}</span>`;
        const rbBtn = document.createElement("button");
        rbBtn.type = "button";
        rbBtn.className = "btn btn-ghost btn-xs";
        rbBtn.textContent = "回滚到此版本";
        rbBtn.addEventListener("click", async () => {
          try {
            $("upgradeStatus").textContent = "正在回滚...";
            const res = await api("/api/engine/rollback", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ backup_name: b.name }),
            });
            state.engine = { ...res.engine, gpu: state.engine.gpu };
            state.backups = res.backups || [];
            renderStatusBar();
            renderEngineModal();
            $("upgradeStatus").textContent = `已成功回滚至 ${res.new_version}`;
            toast(`已回滚至 ${res.new_version}`, "ok");
          } catch (err) {
            $("upgradeStatus").textContent = err.message;
            toast(err.message, "error");
          }
        });
        row.appendChild(rbBtn);
        bList.appendChild(row);
      }
    }
  }

  function updateBatchDeleteBtn() {
    const btn = $("batchDeleteBtn");
    if (!btn) return;
    const cnt = state.selectedOutputs.size;
    btn.hidden = !state.batchSelectMode || cnt === 0;
    btn.textContent = cnt > 0 ? `删除所选 (${cnt})` : "删除所选";
  }

  function renderSponsorModal() {
    const body = $("sponsorModalBody");
    if (!body) return;
    const isEn = state.language === "en";
    const sp = state.schema?.sponsor || {};
    const ver = state.schema?.app_version || "2.0.0";
    const assets = state.sponsorAssets || {};
    const isRealUrl = (u) => Boolean(u && /^https?:\/\//i.test(u) && !u.includes("YOUR_"));

    const links = [];
    if (isRealUrl(sp.github_url)) {
      links.push(`<a class="btn btn-secondary btn-sm" href="${escHtml(sp.github_url)}" target="_blank" rel="noopener">⭐ GitHub Star</a>`);
    }
    if (isRealUrl(sp.afdian_url)) {
      links.push(`<a class="btn btn-primary btn-sm" href="${escHtml(sp.afdian_url)}" target="_blank" rel="noopener">⚡ ${isEn ? "Support on Afdian" : "爱发电赞助"}</a>`);
    }
    if (isRealUrl(sp.github_sponsors_url)) {
      links.push(`<a class="btn btn-secondary btn-sm" href="${escHtml(sp.github_sponsors_url)}" target="_blank" rel="noopener">💖 GitHub Sponsors</a>`);
    }
    if (isRealUrl(sp.kofi_url)) {
      links.push(`<a class="btn btn-secondary btn-sm" href="${escHtml(sp.kofi_url)}" target="_blank" rel="noopener">☕ Ko-fi</a>`);
    }

    const qrCards = [];
    if (assets.wechat) {
      qrCards.push(
        `<div class="sponsor-qr-card"><img class="sponsor-qr-img" src="${escHtml(assets.wechat)}" alt="WeChat Pay"><strong>${isEn ? "WeChat Pay" : "微信支付 / 赞赏"}</strong></div>`
      );
    }
    if (assets.alipay) {
      qrCards.push(
        `<div class="sponsor-qr-card"><img class="sponsor-qr-img" src="${escHtml(assets.alipay)}" alt="Alipay"><strong>${isEn ? "Alipay" : "支付宝 / 赞赏"}</strong></div>`
      );
    }

    const note = (isEn ? sp.note_en : sp.note_zh) || "";
    const setupTip =
      !qrCards.length && !links.length
        ? `<div class="upgrade-box"><div class="upgrade-title">${isEn ? "Tipping Setup (For Repo Owner)" : "作者赞赏码配置说明"}</div><div class="muted-text" style="line-height:1.6">${
            isEn
              ? "Place <code>assets/sponsor_wechat.png</code> or <code>assets/sponsor_alipay.png</code> and fill <code>sponsor</code> URLs in <code>app/config_schema.json</code> to display QR codes and sponsorship links here automatically."
              : "将您的微信/支付宝收款码放入 <code>assets/sponsor_wechat.png</code>、<code>assets/sponsor_alipay.png</code>，或在 <code>app/config_schema.json</code> 的 <code>sponsor</code> 字段填入爱发电 / GitHub 主页链接，重新打包或重启后即可在此自动展示。"
          }</div></div>`
        : "";

    body.innerHTML = `
      <div class="sponsor-intro">
        <div><strong>${escHtml(isEn ? state.schema?.app_name_en : state.schema?.app_name)}</strong> <span class="mono muted-text">v${escHtml(ver)}</span></div>
        <div style="margin-top:6px" class="muted-text">${escHtml(note)}</div>
      </div>
      ${links.length ? `<div class="sponsor-links">${links.join("")}</div>` : ""}
      ${qrCards.length ? `<div class="sponsor-qr-grid">${qrCards.join("")}</div>` : ""}
      ${setupTip}
    `;
  }

  function openModal(id) {
    if (id === "modelsModal") renderModelsModal();
    if (id === "engineModal") renderEngineModal();
    if (id === "hardwareModal") renderHardwareModal();
    if (id === "sponsorModal") renderSponsorModal();
    if (id === "charactersModal") window.TELA_TOOLS?.renderCharactersModal();
    if (id === "storyboardModal") window.TELA_TOOLS?.renderStoryboardModal();
    if (id === "compareModal") window.TELA_TOOLS?.renderCompareModal();
    if (id === "maskEditorModal") {
      if (window.TELA_TOOLS?.openMaskEditor?.() === false) return;
    }
    $(id).hidden = false;
  }

  function closeModal(id) {
    $(id).hidden = true;
  }

  async function refreshCmdPreview() {
    const box = $("cliPreviewBox");
    if (!box || !state.schema) return;
    try {
      const res = await api("/api/build-command", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(collectParams()),
      });
      box.textContent = res.display_command || "";
    } catch (err) {
      box.textContent = `预览失败：${err.message}`;
    }
  }
  function syncTopbarHeight() {
    const tb = document.querySelector(".topbar");
    if (tb) {
      document.documentElement.style.setProperty("--topbar-h", `${Math.ceil(tb.getBoundingClientRect().height)}px`);
    }
  }

  function wireEvents() {
    $("advancedDetails")?.addEventListener("toggle", () => {
      if ($("advancedDetails").open) {
        refreshCmdPreview();
        requestAnimationFrame(() => $("advancedDetails")?.scrollIntoView({ behavior: "smooth", block: "start" }));
      }
    });
    $("refreshCmdPreviewBtn")?.addEventListener("click", refreshCmdPreview);
    $("themeToggleBtn").addEventListener("click", async () => {
      const next = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
      applyTheme(next);
      try {
        await api("/api/config", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ theme: next }),
        });
      } catch (_) {}
    });

    // Bilingual toggle
    $("langToggleBtn")?.addEventListener("click", async () => {
      const next = state.language === "en" ? "zh" : "en";
      applyLanguage(next);
      try {
        await api("/api/config", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ language: next }),
        });
      } catch (_) {}
    });

    // Simple / Pro UI view toggle
    $("uiModeToggleBtn")?.addEventListener("click", async () => {
      const next = state.uiMode === "pro" ? "simple" : "pro";
      applyUiMode(next);
      try {
        await api("/api/config", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ui_mode: next }),
        });
      } catch (_) {}
    });

    // Topbar "更多 ▾" unified tools popover
    const closeToolsPopover = () => {
      if ($("toolsMenuPopover")) $("toolsMenuPopover").hidden = true;
    };
    $("toolsMenuBtn")?.addEventListener("click", (e) => {
      e.stopPropagation();
      const pop = $("toolsMenuPopover");
      if (pop) pop.hidden = !pop.hidden;
    });
    $("toolsMenuPopover")?.addEventListener("click", (e) => {
      if (e.target.closest(".tools-menu-item")) {
        closeToolsPopover();
      }
    });
    document.addEventListener("click", (e) => {
      const pop = $("toolsMenuPopover");
      if (pop && !pop.hidden && !e.target.closest(".popover-anchor")) {
        pop.hidden = true;
      }
    });

    // Keep-Alive Engine Daemon (tela serve) controls
    const setDaemonEnabled = async (enable) => {
      try {
        if (enable) {
          try {
            const ckpt = $("advCheckpoint")?.value || "";
            const res = await api("/api/daemon/start", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ checkpoint: ckpt }),
            });
            if (res.daemon) state.daemon = res.daemon;
            toast("常驻模式已开启并开始预热显存", "ok");
          } catch (_) {
            const res = await api("/api/daemon/toggle", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ enabled: true }),
            });
            if (res.daemon) state.daemon = res.daemon;
            if (res.config) state.config = res.config;
            toast("常驻模式已开启（生成后模型保留显存）", "ok");
          }
        } else {
          const res = await api("/api/daemon/toggle", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ enabled: false }),
          });
          if (res.daemon) state.daemon = res.daemon;
          if (res.config) state.config = res.config;
          toast("已关闭常驻模式并释放显存", "ok");
        }
        renderDaemonUI();
      } catch (err) {
        toast(err.message, "error");
      }
    };
    $("daemonPill")?.addEventListener("click", () => setDaemonEnabled(!state.daemon?.enabled));
    $("daemonToggleBtn")?.addEventListener("click", () => setDaemonEnabled(!state.daemon?.enabled));
    $("copyOpenAiUrlBtn")?.addEventListener("click", async () => {
      const urlTxt = $("daemonOpenAiUrl")?.textContent?.trim();
      if (!urlTxt) return;
      try {
        await navigator.clipboard.writeText(urlTxt);
        toast(`已复制 OpenAI 兼容接口地址：${urlTxt}`, "ok");
      } catch (_) {
        toast("复制失败，请手动复制地址", "error");
      }
    });
    $("daemonReleaseBtn")?.addEventListener("click", async () => {
      try {
        const res = await api("/api/daemon/stop", { method: "POST" });
        if (res.daemon) state.daemon = res.daemon;
        renderDaemonUI();
        toast("已卸载常驻引擎并释放全部显存", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    $("bannerInitEngineBtn")?.addEventListener("click", () => openModal("engineModal"));
    $("cfgHfMirror")?.addEventListener("change", async () => {
      try {
        const res = await api("/api/config", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ hf_mirror: $("cfgHfMirror").value }),
        });
        state.config = res.config;
        refreshDownloads();
      } catch (_) {}
    });
    $("dlCudaTag")?.addEventListener("change", () => {
      $("dlCudaTag").dataset.touched = "1";
    });
    $("downloadEngineBtn")?.addEventListener("click", async () => {
      try {
        await api("/api/downloads/engine", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            cuda_tag: $("dlCudaTag")?.value || "",
            github_proxy: $("cfgGithubProxy")?.value || "",
          }),
        });
        toast("已开始在线拉取官方 tela 引擎", "ok");
        refreshDownloads();
      } catch (err) {
        toast(err.message, "error");
      }
    });
    $("downloadFfmpegBtn")?.addEventListener("click", async () => {
      try {
        await api("/api/downloads/ffmpeg", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ github_proxy: $("cfgGithubProxy")?.value || "" }),
        });
        toast("已开始下载并配置便携 FFmpeg", "ok");
        refreshDownloads();
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Open outputs folder
    $("openOutputsBtn").addEventListener("click", () =>
      api("/api/open-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target: "outputs" }),
      }).catch((e) => toast(e.message, "error"))
    );

    $("gpuPill").addEventListener("click", () => openModal("engineModal"));
    $("modelPill").addEventListener("click", () => openModal("modelsModal"));
    $("openHwModalBtn")?.addEventListener("click", () => openModal("hardwareModal"));
    $("openHwDockBtn")?.addEventListener("click", () => openModal("hardwareModal"));
    $("openCharsModalBtn")?.addEventListener("click", () => openModal("charactersModal"));
    $("openStoryboardModalBtn")?.addEventListener("click", () => openModal("storyboardModal"));
    $("openSponsorModalBtn")?.addEventListener("click", () => openModal("sponsorModal"));
    $("openCompareBtn")?.addEventListener("click", () => openModal("compareModal"));
    $("openMaskPainterBtn")?.addEventListener("click", (e) => {
      e.stopPropagation();
      if (!state.canvas) {
        toast("请先上传一张「原图」，再使用画笔涂抹蒙版", "error");
        return;
      }
      openModal("maskEditorModal");
    });
    $("soundToggleBtn")?.addEventListener("click", async () => {
      state.soundOnComplete = !state.soundOnComplete;
      $("soundToggleBtn").textContent = state.soundOnComplete ? t("dock_sound_on") : t("dock_sound_off");
      $("soundToggleBtn").classList.toggle("off", !state.soundOnComplete);
      try {
        await api("/api/config", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ sound_on_complete: state.soundOnComplete }),
        });
      } catch (_) {}
    });
    $("clearQueueBtn")?.addEventListener("click", async () => {
      try {
        const res = await api("/api/jobs/clear-queue", { method: "POST" });
        state.jobs = res.jobs;
        renderJobs();
        toast("已清空等待队列", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    });
    $("toggleBatchSelectBtn")?.addEventListener("click", () => {
      state.batchSelectMode = !state.batchSelectMode;
      if (!state.batchSelectMode) state.selectedOutputs.clear();
      $("toggleBatchSelectBtn").textContent = state.batchSelectMode ? "取消多选" : t("batch_select_btn");
      updateBatchDeleteBtn();
      renderOutputs();
    });
    $("batchDeleteBtn")?.addEventListener("click", async () => {
      const names = Array.from(state.selectedOutputs);
      if (!names.length) return;
      try {
        const res = await api("/api/outputs/batch-delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ filenames: names }),
        });
        state.selectedOutputs.clear();
        state.batchSelectMode = false;
        $("toggleBatchSelectBtn").textContent = t("batch_select_btn");
        state.outputs = res.outputs || [];
        updateBatchDeleteBtn();
        renderOutputs();
        toast(`已清理 ${res.deleted || names.length} 个作品`, "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    });
    document.querySelectorAll("[data-browse]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const inputEl = $(btn.dataset.browse);
        if (!inputEl) return;
        try {
          const res = await api("/api/browse-folder", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ initial_dir: inputEl.value.trim(), title: "选择目录" }),
          });
          if (res.path) inputEl.value = res.path;
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
    $("downloadBundleBtn")?.addEventListener("click", async () => {
      try {
        const mirror = $("cfgHfMirror")?.value || "hf-mirror";
        const res = await api("/api/downloads/bundle", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mirror }),
        });
        toast(res.missing_count ? `已开始一键下载 ${res.missing_count} 个本机推荐模型` : res.message || "模型已就绪", "ok");
        refreshDownloads();
      } catch (err) {
        toast(err.message, "error");
      }
    });
    $("cancelBundleBtn")?.addEventListener("click", async () => {
      await api("/api/downloads/bundle/cancel", { method: "POST" });
      refreshDownloads();
    });
    $("cleanCacheBtn")?.addEventListener("click", async () => {
      try {
        const res = await api("/api/maintenance/clean-cache", { method: "POST" });
        state.cacheStats = res.cache_stats || { file_count: 0, total_mb: 0 };
        renderEngineModal();
        toast(`已清理 ${res.deleted_files || 0} 个临时文件（释放 ${res.freed_mb || 0} MB）`, "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    });
    $("createShortcutBtn")?.addEventListener("click", async () => {
      try {
        const res = await api("/api/maintenance/desktop-shortcut", { method: "POST" });
        toast(`已创建桌面快捷方式：${res.shortcut_path}`, "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    });
    $("checkUpdateBtn")?.addEventListener("click", async () => {
      const repo = $("cfgGithubRepo")?.value.trim() || "";
      try {
        if (repo) {
          await api("/api/config", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ github_repo: repo }),
          });
        }
        const res = await api(`/api/app/check-update?repo=${encodeURIComponent(repo)}`);
        $("updateStatusText").innerHTML = res.has_update && res.release_url
          ? `${escHtml(res.message)} <a href="${escHtml(res.release_url)}" target="_blank" rel="noopener">前往下载</a>`
          : escHtml(res.message);
      } catch (err) {
        toast(err.message, "error");
      }
    });
    $("hwQuickSelect")?.addEventListener("change", (e) => applyHardwareProfile(e.target.value, false));
    $("hwApplySafeBtn")?.addEventListener("click", () => applyHardwareProfile(state.config?.hardware_profile || "auto", false));
    $("applyModeHwDefaultBtn")?.addEventListener("click", () => {
      applyDefaultsToCurrentMode(state.mode, true);
      saveDraft();
      renderTierAndSegments();
      syncModeUI();
      toast(
        state.language === "en"
          ? "Applied recommended settings for this mode"
          : `已恢复「${currentModeMeta().label}」本机推荐设置`,
        "ok"
      );
    });
    $("hwResetAutoBtn")?.addEventListener("click", () => applyHardwareProfile("auto", false));
    $("hwGoModelsBtn")?.addEventListener("click", () => {
      closeModal("hardwareModal");
      openModal("modelsModal");
    });
    $("bannerOpenModelsBtn").addEventListener("click", () =>
      api("/api/open-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target: "models" }),
      })
    );
    $("bannerRescanBtn")?.addEventListener("click", async () => {
      try {
        const res = await api("/api/doctor", { method: "POST" });
        state.engine = res.engine;
        state.models = res.models;
        state.backups = res.backups || [];
        renderStatusBar();
        populateAdvancedOptions();
        toast(
          res.models?.readiness?.ready_for_video
            ? "模型扫描完成：视频与图像模式均已就绪！"
            : "模型扫描完成",
          "ok"
        );
      } catch (err) {
        toast(err.message, "error");
      }
    });
    $("bannerConfigBtn").addEventListener("click", () => openModal("modelsModal"));
    $("bannerTryImageBtn")?.addEventListener("click", () => switchMode("image"));

    // Clear all loaded media for current form
    $("clearRefsBtn")?.addEventListener("click", () => {
      state.refs = [];
      state.firstFrame = null;
      state.lastFrame = null;
      state.extendVideo = null;
      state.dubVideo = null;
      state.canvas = null;
      state.mask = null;
      renderSlot("firstFrame", "firstFramePreview", "+ 点击或拖入首帧图片");
      renderSlot("lastFrame", "lastFramePreview", "+ 点击或拖入尾帧图片");
      renderSlot("extendVideo", "extendVideoPreview", "+ 点击或拖入要续拍的源视频 (.mp4)");
      renderSlot("dubVideo", "dubVideoPreview", "+ 点击或拖入待配音视频 (.mp4)");
      renderSlot("canvas", "canvasPreview", "+ 点击或拖入需要编辑的原图");
      renderSlot("mask", "maskPreview", "+ 可选：黑白遮罩图");
      renderRefs();
      syncModeUI();
      saveDraft();
    });

    // Global clipboard image paste (Ctrl+V)
    document.addEventListener("paste", async (e) => {
      const items = Array.from(e.clipboardData?.items || []);
      const imgItem = items.find((it) => it.type && it.type.startsWith("image/"));
      if (!imgItem) return;
      const file = imgItem.getAsFile();
      if (!file) return;
      e.preventDefault();
      try {
        const namedFile = new File([file], `clipboard_${Date.now()}.png`, { type: file.type || "image/png" });
        const up = await uploadFile(namedFile);
        if (state.mode === "fl2va") {
          if (!state.firstFrame) {
            state.firstFrame = up;
            renderSlot("firstFrame", "firstFramePreview", "+ 点击或拖入首帧图片");
            autoMatchFirstFrameRatio(up.url);
          } else {
            state.lastFrame = up;
            renderSlot("lastFrame", "lastFramePreview", "+ 点击或拖入尾帧图片");
          }
        } else if (state.mode === "edit") {
          state.canvas = up;
          state.mask = null;
          renderSlot("canvas", "canvasPreview", "+ 点击或拖入需要编辑的原图");
          renderSlot("mask", "maskPreview", "+ 可选：黑白遮罩图");
          autoMatchCanvasResolution(up.url);
          syncModeUI();
        } else {
          if (state.mode === "t2va") {
            switchMode("ref2va");
          } else if (state.mode === "image") {
            state.showOptionalRefs = true;
          }
          state.refs.push({
            path: up.path,
            url: up.url,
            filename: up.original_name,
            kind: "image",
            mode: "match",
          });
          syncModeUI();
          saveDraft();
        }
        renderRefs();
        toast("已从剪贴板粘贴图片", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Escape closes modals & prompt template popover
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        document.querySelectorAll(".modal-backdrop").forEach((m) => {
          m.hidden = true;
        });
        if ($("promptTemplatesMenu")) $("promptTemplatesMenu").hidden = true;
      }
    });

    // Prompt template popover
    $("promptTemplatesBtn")?.addEventListener("click", (e) => {
      e.stopPropagation();
      const menu = $("promptTemplatesMenu");
      if (menu.hidden) {
        renderPromptTemplatesMenu();
        menu.hidden = false;
      } else {
        menu.hidden = true;
      }
    });
    document.addEventListener("click", (e) => {
      const menu = $("promptTemplatesMenu");
      if (menu && !menu.hidden && !menu.contains(e.target) && e.target !== $("promptTemplatesBtn")) {
        menu.hidden = true;
      }
    });
    $("clearPromptBtn")?.addEventListener("click", () => {
      $("promptInput").value = "";
      updatePromptCount();
      saveDraft();
    });

    // Custom resolution inputs (32-pixel aligned)
    const syncCustomRes = () => {
      state.customWidth = snap32($("customWidthInput").value, 1280);
      state.customHeight = snap32($("customHeightInput").value, 704);
      saveDraft();
      updateSpecReadout();
    };
    $("customWidthInput")?.addEventListener("change", () => {
      syncCustomRes();
      $("customWidthInput").value = String(state.customWidth);
    });
    $("customHeightInput")?.addEventListener("change", () => {
      syncCustomRes();
      $("customHeightInput").value = String(state.customHeight);
    });

    // Batch count & reuse last seed
    document.querySelectorAll("#batchCountGroup .seg-btn").forEach((b) => {
      b.addEventListener("click", () => {
        state.batchCount = Number(b.dataset.batch) || 1;
        renderTierAndSegments();
      });
    });
    $("reuseLastSeedCheck")?.addEventListener("change", (e) => {
      state.reuseLastSeed = Boolean(e.target.checked);
    });

    // Lightbox & prompt copy & last-frame video continuation
    $("previewImage")?.addEventListener("click", () => {
      if (state.activeOutput?.url) openLightbox(state.activeOutput.url);
    });
    $("actCopyPrompt")?.addEventListener("click", async () => {
      const txt = state.activeOutput?.meta?.prompt || "";
      if (!txt) return toast("该作品无提示词记录", "error");
      try {
        await navigator.clipboard.writeText(txt);
        toast("已复制该作品提示词", "ok");
      } catch (_) {
        toast("复制失败，请手动复制", "error");
      }
    });
    $("actNativeExtend")?.addEventListener("click", () => {
      if (!state.activeOutput || state.activeOutput.type !== "video") return;
      const item = state.activeOutput;
      switchMode("extend");
      state.extendVideo = {
        path: item.path || `outputs/${item.name}`,
        url: item.url,
        filename: item.name,
        kind: "video",
      };
      renderSlot("extendVideo", "extendVideoPreview", "+ 点击或拖入要续拍的源视频 (.mp4)");
      syncModeUI();
      saveDraft();
      window.scrollTo({ top: 0, behavior: "smooth" });
      toast("已将成片填入「视频续拍」，写下一镜动作即可直接生成！", "ok");
    });
    $("actRedubVideo")?.addEventListener("click", () => {
      if (!state.activeOutput || state.activeOutput.type !== "video") return;
      const item = state.activeOutput;
      switchMode("dub");
      state.dubVideo = {
        path: item.path || `outputs/${item.name}`,
        url: item.url,
        filename: item.name,
        kind: "video",
      };
      renderSlot("dubVideo", "dubVideoPreview", "+ 点击或拖入待配音视频 (.mp4)");
      syncModeUI();
      saveDraft();
      window.scrollTo({ top: 0, behavior: "smooth" });
      toast("已载入原片到「视频配音」（画面无损直通），请填写配音描述或录制参考音色！", "ok");
    });
    $("actContinueLastFrame")?.addEventListener("click", async () => {
      if (!state.activeOutput || state.activeOutput.type !== "video") return;
      try {
        const frame = await api(
          `/api/outputs/${encodeURIComponent(state.activeOutput.name)}/extract-last-frame`,
          { method: "POST" }
        );
        switchMode("fl2va");
        state.firstFrame = frame;
        state.lastFrame = null;
        renderSlot("firstFrame", "firstFramePreview", "+ 点击或拖入首帧图片");
        renderSlot("lastFrame", "lastFramePreview", "+ 点击或拖入尾帧图片");
        saveDraft();
        window.scrollTo({ top: 0, behavior: "smooth" });
        toast("已提取尾帧并填入首帧槽，可直接续拍下一镜！", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Gallery filters & search
    document.querySelectorAll("#historyFilterGroup .seg-btn").forEach((b) => {
      b.addEventListener("click", () => {
        state.historyFilter = b.dataset.filter || "all";
        document.querySelectorAll("#historyFilterGroup .seg-btn").forEach((x) => {
          x.classList.toggle("active", x === b);
        });
        renderOutputs();
      });
    });
    $("historySearchInput")?.addEventListener("input", (e) => {
      state.historySearch = e.target.value || "";
      renderOutputs();
    });

    document.querySelectorAll(".modal-close").forEach((btn) => {
      btn.addEventListener("click", () => closeModal(btn.dataset.close));
    });
    document.querySelectorAll(".modal-backdrop").forEach((bg) => {
      bg.addEventListener("click", (e) => {
        if (e.target === bg) bg.hidden = true;
      });
    });

    // Ref dropzone
    const dz = $("refDropzone");
    const refInput = $("refFileInput");
    dz.addEventListener("click", () => refInput.click());
    dz.addEventListener("dragover", (e) => {
      e.preventDefault();
      dz.classList.add("dragover");
    });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault();
      dz.classList.remove("dragover");
      if (e.dataTransfer?.files?.length) handleRefFiles(e.dataTransfer.files);
    });
    refInput.addEventListener("change", () => {
      if (refInput.files?.length) handleRefFiles(refInput.files);
      refInput.value = "";
    });

    // Slots
    bindSlot("firstFrameSlot", "firstFrameInput", "firstFrame", "firstFramePreview", "+ 点击或拖入首帧图片");
    bindSlot("lastFrameSlot", "lastFrameInput", "lastFrame", "lastFramePreview", "+ 点击或拖入尾帧图片");
    bindSlot("extendVideoSlot", "extendVideoInput", "extendVideo", "extendVideoPreview", "+ 点击或拖入要续拍的源视频 (.mp4)");
    bindSlot("dubVideoSlot", "dubVideoInput", "dubVideo", "dubVideoPreview", "+ 点击或拖入待配音视频 (.mp4)");
    bindSlot("canvasSlot", "canvasInput", "canvas", "canvasPreview", "+ 点击或拖入需要编辑的原图");
    bindSlot("maskSlot", "maskInput", "mask", "maskPreview", "+ 可选：黑白遮罩图");

    $("denoiseInput").addEventListener("input", () => {
      $("denoiseValLabel").textContent = $("denoiseInput").value;
    });

    // Reference voice quick button (all video modes)
    $("addVoiceRefBtn")?.addEventListener("click", () => $("voiceRefInput")?.click());
    $("voiceRefInput")?.addEventListener("change", () => {
      const vIn = $("voiceRefInput");
      if (vIn?.files?.length) handleRefFiles(vIn.files);
      if (vIn) vIn.value = "";
    });

    // Forced soundtrack audio upload & trimming
    $("attachAudioBtn").addEventListener("click", () => $("audioFileInput").click());
    $("audioFileInput").addEventListener("change", async () => {
      const file = $("audioFileInput").files?.[0];
      if (!file) return;
      try {
        const up = await uploadFile(file);
        state.audioFile = up;
        state.audioMode = "custom";
        $("audioChip").hidden = false;
        $("audioChipName").textContent = up.original_name;
        if ($("audioChipPlayer")) {
          $("audioChipPlayer").src = up.url;
          $("audioChipPlayer").hidden = false;
        }
        renderTierAndSegments();
        syncModeUI();
        if (state.refs.some((r) => r.kind === "audio")) {
          toast("提示：你已添加 <Audio> 参考声音，它需配合「自动配音」使用，不能同时启用锁定原声", "info");
        }
        if ($("advancedDetails")?.open) refreshCmdPreview();
      } catch (err) {
        toast(err.message, "error");
      }
      $("audioFileInput").value = "";
    });
    $("clearAudioBtn").addEventListener("click", () => {
      state.audioFile = null;
      $("audioChip").hidden = true;
      if ($("audioChipPlayer")) {
        $("audioChipPlayer").pause();
        $("audioChipPlayer").removeAttribute("src");
        $("audioChipPlayer").hidden = true;
      }
      if ($("audioStartInput")) $("audioStartInput").value = "";
      if ($("audioEndInput")) $("audioEndInput").value = "";
      if (state.audioMode === "custom") {
        state.audioMode = "generate";
        renderTierAndSegments();
      }
      syncModeUI();
      if ($("advancedDetails")?.open) refreshCmdPreview();
    });
    const refreshAudioWindow = () => {
      if ($("advancedDetails")?.open) refreshCmdPreview();
    };
    $("audioStartInput")?.addEventListener("input", refreshAudioWindow);
    $("audioEndInput")?.addEventListener("input", refreshAudioWindow);

    document.querySelectorAll("#audioModeGroup .seg-btn").forEach((b) => {
      b.addEventListener("click", () => {
        if (b.dataset.audio === "custom" && !state.audioFile) {
          $("audioFileInput").click();
          return;
        }
        state.audioMode = b.dataset.audio;
        saveDraft();
        renderTierAndSegments();
        syncModeUI();
      });
    });

    // Custom video duration slider & numeric input
    const syncCustomDuration = (rawVal) => {
      const num = parseFloat(rawVal);
      if (Number.isNaN(num) || num <= 0) return;
      state.durationSeconds = Math.min(60, Math.max(0.5, num));
      if ($("advFrames")) $("advFrames").value = "";
      saveDraft();
      renderTierAndSegments();
      updateSpecReadout();
    };
    $("durationSlider")?.addEventListener("input", (e) => {
      syncCustomDuration(e.target.value);
    });
    $("durationInput")?.addEventListener("input", (e) => {
      syncCustomDuration(e.target.value);
    });
    $("advFrames")?.addEventListener("input", () => {
      updateSpecReadout();
    });
    const syncCustomSteps = (rawVal, normalizeInput = false) => {
      const parsed = parseInt(rawVal, 10);
      if (Number.isNaN(parsed)) return;
      const clamped = clampSteps(parsed, currentModeMeta().is_video ? 20 : 28);
      state.customSteps = clamped;
      if ($("advSteps")) $("advSteps").value = "";
      if ($("customStepsSlider")) $("customStepsSlider").value = String(Math.min(60, clamped));
      if (normalizeInput && $("customStepsInput")) $("customStepsInput").value = String(clamped);
      document.querySelectorAll("#customStepsQuickGroup .seg-btn").forEach((qb) => {
        const val = parseInt(qb.textContent, 10);
        qb.classList.toggle("active", val === clamped);
      });
      saveDraft();
      updateSpecReadout();
      if ($("advancedDetails")?.open) refreshCmdPreview();
    };
    $("customStepsSlider")?.addEventListener("input", (e) => {
      if ($("customStepsInput")) $("customStepsInput").value = String(e.target.value);
      syncCustomSteps(e.target.value, false);
    });
    $("customStepsInput")?.addEventListener("input", (e) => {
      syncCustomSteps(e.target.value, false);
    });
    $("customStepsInput")?.addEventListener("change", (e) => {
      syncCustomSteps(e.target.value, true);
    });
    $("advSteps")?.addEventListener("input", () => {
      updateSpecReadout();
      if ($("advancedDetails")?.open) refreshCmdPreview();
    });

    $("toggleOptionalRefBtn").addEventListener("click", () => {
      state.showOptionalRefs = !state.showOptionalRefs;
      syncModeUI();
    });

    // Style LoRA quick selector & folder shortcut
    $("openLorasFolderBtn")?.addEventListener("click", () =>
      api("/api/open-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target: "loras" }),
      }).catch((e) => toast(e.message, "error"))
    );
    $("styleLoraSelect")?.addEventListener("change", (e) => {
      state.styleLora = e.target.value || "";
      syncStyleLoraControls();
      saveDraft();
      if ($("advancedDetails")?.open) refreshCmdPreview();
    });
    $("styleLoraStrengthSlider")?.addEventListener("input", (e) => {
      state.styleLoraStrength = String(e.target.value);
      if ($("styleLoraStrengthVal")) $("styleLoraStrengthVal").textContent = state.styleLoraStrength;
      saveDraft();
    });
    $("styleLoraModeSelect")?.addEventListener("change", (e) => {
      state.styleLoraMode = e.target.value;
      saveDraft();
      if ($("advancedDetails")?.open) refreshCmdPreview();
    });

    // Prompt controls
    $("promptInput").addEventListener("input", () => {
      updatePromptCount();
      saveDraft();
    });
    $("promptNegInput").addEventListener("input", saveDraft);
    $("fillSampleBtn").addEventListener("click", () => {
      const sample = state.schema.default_prompts?.[state.mode] || "";
      if (sample) {
        $("promptInput").value = sample;
        updatePromptCount();
        saveDraft();
      }
    });
    $("toggleNegBtn").addEventListener("click", () => {
      $("promptNegInput").hidden = !$("promptNegInput").hidden;
    });

    // CTA
    $("generateBtn").addEventListener("click", () => submitJob(true));
    $("enqueueBtn").addEventListener("click", () => submitJob(false));
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        submitJob(true);
      }
    });

    // Advanced buttons
    $("randomSeedBtn").addEventListener("click", () => {
      $("advSeed").value = String(Math.floor(Math.random() * 2147483647));
    });
    $("uploadCtrlBtn").addEventListener("click", () => $("ctrlMediaInput").click());
    $("ctrlMediaInput").addEventListener("change", async () => {
      const file = $("ctrlMediaInput").files?.[0];
      if (!file) return;
      try {
        state.controlMedia = await uploadFile(file);
        $("ctrlMediaLabel").textContent = `已上传：${state.controlMedia.original_name}`;
      } catch (err) {
        toast(err.message, "error");
      }
      $("ctrlMediaInput").value = "";
    });

    $("copyCmdBtn").addEventListener("click", async () => {
      try {
        const res = await api("/api/build-command", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(collectParams()),
        });
        if ($("cliPreviewBox")) $("cliPreviewBox").textContent = res.display_command || "";
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(res.display_command);
        } else {
          const ta = document.createElement("textarea");
          ta.value = res.display_command;
          ta.style.position = "fixed";
          ta.style.opacity = "0";
          document.body.appendChild(ta);
          ta.select();
          document.execCommand("copy");
          ta.remove();
        }
        toast("已复制完整 tela CLI 命令", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    $("saveCustomPresetBtn").addEventListener("click", async () => {
      const name = prompt("给这组参数起个名字：", `${currentModeMeta().label} 预设`);
      if (!name || !name.trim()) return;
      try {
        const res = await api("/api/presets/custom", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: name.trim(), mode: state.mode, params: collectParams() }),
        });
        state.models.custom_presets = res.custom_presets;
        renderCustomPresets();
        toast("预设已保存", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Preview actions
    $("actOpenLocation").addEventListener("click", () => {
      if (!state.activeOutput) return;
      api("/api/open-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target: "outputs", filename: state.activeOutput.name }),
      }).catch((e) => toast(e.message, "error"));
    });
    $("actReuseParams").addEventListener("click", () => {
      if (state.activeOutput?.meta?.params) applyParamsToUI(state.activeOutput.meta.params);
      else toast("该文件无参数记录", "error");
    });
    $("actUseAsRef").addEventListener("click", () => {
      if (!state.activeOutput) return;
      const item = state.activeOutput;
      if (state.mode === "t2va") {
        switchMode("ref2va");
      } else if (state.mode === "image") {
        state.showOptionalRefs = true;
      }
      state.refs.push({
        path: item.path || `outputs/${item.name}`,
        url: item.url,
        filename: item.name,
        kind: item.type === "video" ? "video" : "image",
        mode: item.type === "video" ? "default" : "match",
      });
      syncModeUI();
      saveDraft();
      toast("已添加为参考素材", "ok");
    });
    $("refreshOutputsBtn").addEventListener("click", async () => {
      const res = await api("/api/outputs");
      state.outputs = res.outputs || [];
      renderOutputs();
    });

    // Modals actions
    $("modalOpenModelsBtn").addEventListener("click", () =>
      api("/api/open-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target: "models" }),
      })
    );
    $("modalOpenOutputsBtn").addEventListener("click", () =>
      api("/api/open-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target: "outputs" }),
      })
    );
    $("rescanModelsBtn").addEventListener("click", async () => {
      try {
        const res = await api("/api/doctor", { method: "POST" });
        state.engine = res.engine;
        state.models = res.models;
        state.backups = res.backups || [];
        renderStatusBar();
        populateAdvancedOptions();
        renderModelsModal();
        toast("模型扫描完成", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    });
    $("saveConfigBtn").addEventListener("click", async () => {
      try {
        const res = await api("/api/config", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            models_dir: $("cfgModelsDir").value,
            comfyui_models_dir: $("cfgComfyDir").value,
            outputs_dir: $("cfgOutputsDir").value,
            portable_cache: $("cfgPortableCache").checked,
            hf_mirror: $("cfgHfMirror")?.value || "hf-mirror",
            github_proxy: $("cfgGithubProxy")?.value || "",
            github_repo: $("cfgGithubRepo")?.value || "",
            sound_on_complete: state.soundOnComplete,
          }),
        });
        state.config = res.config;
        state.engine = { ...res.engine, gpu: state.engine.gpu };
        state.models = res.models;
        renderStatusBar();
        populateAdvancedOptions();
        renderModelsModal();
        toast("配置已保存并刷新扫描", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    $("runDoctorBtn").addEventListener("click", async () => {
      try {
        const res = await api("/api/doctor", { method: "POST" });
        state.engine = res.engine;
        state.models = res.models;
        state.backups = res.backups || [];
        renderStatusBar();
        renderEngineModal();
        toast("引擎体检已完成", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    $("uploadUpgradeZipBtn").addEventListener("click", () => $("upgradeZipInput").click());
    $("upgradeZipInput").addEventListener("change", async () => {
      const file = $("upgradeZipInput").files?.[0];
      if (!file) return;
      $("upgradeStatus").textContent = "正在上传并校验升级包，请稍候...";
      try {
        const res = await fetch("/api/engine/upgrade", {
          method: "POST",
          headers: { "X-Filename": encodeURIComponent(file.name) },
          body: file,
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.error || "升级失败");
        state.engine = { ...data.engine, gpu: state.engine.gpu };
        state.models = data.models;
        state.backups = data.backups || [];
        renderStatusBar();
        populateAdvancedOptions();
        renderEngineModal();
        $("upgradeStatus").textContent = `升级成功：${data.old_version} → ${data.new_version}`;
        toast(`引擎已升级至 ${data.new_version}`, "ok");
      } catch (err) {
        $("upgradeStatus").textContent = `升级失败：${err.message}`;
        toast(err.message, "error");
      }
      $("upgradeZipInput").value = "";
    });

    $("pathUpgradeBtn").addEventListener("click", async () => {
      const src = $("upgradePathInput").value.trim();
      if (!src) return toast("请输入本地压缩包或目录路径", "error");
      $("upgradeStatus").textContent = "正在校验并切换引擎...";
      try {
        const data = await api("/api/engine/upgrade", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ source_path: src }),
        });
        state.engine = { ...data.engine, gpu: state.engine.gpu };
        state.models = data.models;
        state.backups = data.backups || [];
        renderStatusBar();
        populateAdvancedOptions();
        renderEngineModal();
        $("upgradeStatus").textContent = `升级成功：${data.old_version} → ${data.new_version}`;
        toast(`引擎已升级至 ${data.new_version}`, "ok");
      } catch (err) {
        $("upgradeStatus").textContent = `升级失败：${err.message}`;
        toast(err.message, "error");
      }
    });
  }

  async function bootstrap() {
    try {
      const data = await api("/api/bootstrap");
      state.schema = data.schema;
      state.config = data.config;
      state.soundOnComplete = data.config?.sound_on_complete !== false;
      state.engine = data.engine;
      state.hardware = data.hardware || null;
      state.models = data.models;
      state.promptTemplates = data.prompt_templates || [];
      state.characters = data.characters || [];
      state.cacheStats = data.cache_stats || { file_count: 0, total_mb: 0 };
      state.downloads = {
        catalog: [],
        tasks: data.downloads || [],
        recommended_cuda: data.recommended_cuda || "cu134",
        bundle_preview: null,
      };
      state.lastSeed = data.last_seed || null;
      state.outputs = data.outputs || [];
      state.backups = data.backups || [];
      state.sponsorAssets = data.sponsor_assets || { wechat: "", alipay: "" };
      state.jobs = data.jobs || { active: null, queue: [], history: [] };
      if (data.daemon) state.daemon = data.daemon;

      applyTheme(state.config.theme);
      loadDraft();
      if (!state.hadDraft) {
        applyDefaultsToCurrentMode(state.mode, false);
        if (state.hardware?.active_profile?.apply_params) {
          syncProfileControlsToUI(state.hardware.active_profile.apply_params, true);
        }
      } else {
        sanitizeModeSettings(state.mode);
      }
      state.uiMode = state.config?.ui_mode === "pro" ? "pro" : "simple";
      applyLanguage(state.config.language || "zh");
      renderDaemonUI();
      if (state.historyInitDone !== true) {
        lastHistoryId = state.jobs.history?.[0]?.id || null;
        state.historyInitDone = true;
      }
      renderModeTabs();
      renderTierAndSegments();
      syncModeUI();
      populateAdvancedOptions();
      if (state.hardware?.active_profile?.apply_params) {
        const ap = state.hardware.active_profile.apply_params;
        if (!state.config.vram_budget || state.config.vram_budget === "auto") {
          syncProfileControlsToUI(ap, true);
        }
      }
      renderStatusBar();
      renderHardwareUI();
      renderJobs();
      renderOutputs();
      if (state.outputs.length) {
        showOutputInPreview(state.outputs[0]);
      }

      wireEvents();
      syncTopbarHeight();
      window.addEventListener("resize", syncTopbarHeight);
      if (window.ResizeObserver) {
        const tb = document.querySelector(".topbar");
        if (tb) new ResizeObserver(syncTopbarHeight).observe(tb);
      }
      window.TELA_STUDIO_BRIDGE = {
        state,
        $,
        escHtml,
        toast,
        api,
        uploadFile,
        addUploadedRef,
        collectParams,
        applyParamsToUI,
        renderOutputs,
        renderRefs,
        renderTierAndSegments,
        renderSlot,
        showOutputInPreview,
        renderModeTabs,
        switchMode,
        populateCheckpointSelect,
        syncModeUI,
        updatePromptCount,
        saveDraft,
        openModal,
        closeModal,
      };
      if (window.TELA_TOOLS?.init) window.TELA_TOOLS.init();
      state.pollTimer = setInterval(() => {
        pollJobs();
        if (!$("modelsModal").hidden || !$("engineModal").hidden || prevActiveDlCount > 0) {
          refreshDownloads();
        }
      }, 900);
      state.gpuTimer = setInterval(pollGpu, 4000);
    } catch (err) {
      toast(`初始化失败：${err.message}`, "error");
    }
  }

  bootstrap();
})();
