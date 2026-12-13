(() => {
  "use strict";

  const B = () => window.TELA_STUDIO_BRIDGE;

  // 1. Web Audio Completion Chime
  function playDoneChime() {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      const ctx = new Ctx();
      const now = ctx.currentTime;
      [523.25, 659.25, 783.99].forEach((freq, i) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(freq, now + i * 0.09);
        gain.gain.setValueAtTime(0.001, now + i * 0.09);
        gain.gain.exponentialRampToValueAtTime(0.07, now + i * 0.09 + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + i * 0.09 + 0.28);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + i * 0.09);
        osc.stop(now + i * 0.09 + 0.3);
      });
    } catch (_) {}
  }

  // 2. Interactive Brush Mask Painter (Edit Mode)
  const maskState = {
    mode: "paint", // paint | erase
    brush: 36,
    drawing: false,
    lastPt: null,
    history: [],
    width: 768,
    height: 512,
  };

  function openMaskEditor() {
    const b = B();
    if (!b) return false;
    if (!b.state.canvas?.url) {
      b.toast("请先上传一张「原图」，再使用画笔涂抹局部蒙版", "error");
      return false;
    }
    const bgCanvas = b.$("maskBgCanvas");
    const drawCanvas = b.$("maskDrawCanvas");
    const srcUrl = b.state.canvas.url;
    const drawCtx = drawCanvas.getContext("2d");

    const loadExistingMask = (w, h) => {
      if (!b.state.mask?.url) return;
      const mImg = new Image();
      mImg.onload = () => {
        const tmp = document.createElement("canvas");
        tmp.width = w;
        tmp.height = h;
        const tctx = tmp.getContext("2d");
        tctx.drawImage(mImg, 0, 0, w, h);
        const mData = tctx.getImageData(0, 0, w, h);
        const px = mData.data;
        for (let i = 0; i < px.length; i += 4) {
          if (px[i] > 127 || px[i + 1] > 127 || px[i + 2] > 127) {
            px[i] = 236;
            px[i + 1] = 72;
            px[i + 2] = 153;
            px[i + 3] = 255;
          } else {
            px[i] = 0;
            px[i + 1] = 0;
            px[i + 2] = 0;
            px[i + 3] = 0;
          }
        }
        drawCtx.putImageData(mData, 0, 0);
        maskState.history = [drawCtx.getImageData(0, 0, w, h)];
      };
      mImg.src = b.state.mask.url;
    };

    const initSize = (w, h) => {
      maskState.width = w;
      maskState.height = h;
      bgCanvas.width = w;
      bgCanvas.height = h;
      drawCanvas.width = w;
      drawCanvas.height = h;
      drawCtx.clearRect(0, 0, w, h);
      maskState.history = [drawCtx.getImageData(0, 0, w, h)];
    };

    if (b.state.canvas?.kind !== "video") {
      const img = new Image();
      img.onload = () => {
        const w = img.naturalWidth || 768;
        const h = img.naturalHeight || 512;
        initSize(w, h);
        const bgCtx = bgCanvas.getContext("2d");
        bgCtx.drawImage(img, 0, 0, maskState.width, maskState.height);
        loadExistingMask(w, h);
      };
      img.src = srcUrl;
    } else {
      initSize(768, 512);
      const bgCtx = bgCanvas.getContext("2d");
      bgCtx.fillStyle = "#182030";
      bgCtx.fillRect(0, 0, 768, 512);
      loadExistingMask(768, 512);
    }
    return true;
  }

  function wireMaskEditor() {
    const b = B();
    if (!b) return;
    const drawCanvas = b.$("maskDrawCanvas");
    if (!drawCanvas) return;
    const ctx = drawCanvas.getContext("2d");

    const getPt = (e) => {
      const rect = drawCanvas.getBoundingClientRect();
      return {
        x: ((e.clientX - rect.left) * drawCanvas.width) / Math.max(1, rect.width),
        y: ((e.clientY - rect.top) * drawCanvas.height) / Math.max(1, rect.height),
      };
    };

    const strokeSegment = (p1, p2) => {
      ctx.save();
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.lineWidth = maskState.brush;
      if (maskState.mode === "erase") {
        ctx.globalCompositeOperation = "destination-out";
        ctx.strokeStyle = "rgba(0,0,0,1)";
      } else {
        ctx.globalCompositeOperation = "source-over";
        ctx.strokeStyle = "#ec4899";
      }
      ctx.beginPath();
      ctx.moveTo(p1.x, p1.y);
      ctx.lineTo(p2.x, p2.y);
      ctx.stroke();
      ctx.restore();
    };

    drawCanvas.addEventListener("pointerdown", (e) => {
      maskState.drawing = true;
      drawCanvas.setPointerCapture(e.pointerId);
      const pt = getPt(e);
      maskState.lastPt = pt;
      strokeSegment(pt, pt);
    });
    drawCanvas.addEventListener("pointermove", (e) => {
      if (!maskState.drawing || !maskState.lastPt) return;
      const pt = getPt(e);
      strokeSegment(maskState.lastPt, pt);
      maskState.lastPt = pt;
    });
    const endStroke = () => {
      if (!maskState.drawing) return;
      maskState.drawing = false;
      maskState.lastPt = null;
      maskState.history.push(ctx.getImageData(0, 0, drawCanvas.width, drawCanvas.height));
      if (maskState.history.length > 20) maskState.history.shift();
    };
    drawCanvas.addEventListener("pointerup", endStroke);
    drawCanvas.addEventListener("pointercancel", endStroke);

    b.$("maskModePaintBtn")?.addEventListener("click", () => {
      maskState.mode = "paint";
      b.$("maskModePaintBtn").className = "btn btn-secondary btn-xs";
      b.$("maskModeEraseBtn").className = "btn btn-ghost btn-xs";
    });
    b.$("maskModeEraseBtn")?.addEventListener("click", () => {
      maskState.mode = "erase";
      b.$("maskModeEraseBtn").className = "btn btn-secondary btn-xs";
      b.$("maskModePaintBtn").className = "btn btn-ghost btn-xs";
    });
    b.$("maskBrushSize")?.addEventListener("input", (e) => {
      maskState.brush = Number(e.target.value) || 36;
    });
    b.$("maskUndoBtn")?.addEventListener("click", () => {
      if (maskState.history.length > 1) {
        maskState.history.pop();
        ctx.putImageData(maskState.history[maskState.history.length - 1], 0, 0);
      }
    });
    b.$("maskClearBtn")?.addEventListener("click", () => {
      ctx.clearRect(0, 0, drawCanvas.width, drawCanvas.height);
      maskState.history.push(ctx.getImageData(0, 0, drawCanvas.width, drawCanvas.height));
    });
    b.$("maskInvertBtn")?.addEventListener("click", () => {
      const img = ctx.getImageData(0, 0, drawCanvas.width, drawCanvas.height);
      const d = img.data;
      for (let i = 0; i < d.length; i += 4) {
        const painted = d[i + 3] > 64;
        d[i] = 236;
        d[i + 1] = 72;
        d[i + 2] = 153;
        d[i + 3] = painted ? 0 : 255;
      }
      ctx.putImageData(img, 0, 0);
      maskState.history.push(ctx.getImageData(0, 0, drawCanvas.width, drawCanvas.height));
    });
    b.$("maskApplyBtn")?.addEventListener("click", async () => {
      const out = document.createElement("canvas");
      out.width = drawCanvas.width;
      out.height = drawCanvas.height;
      const octx = out.getContext("2d");
      const srcData = ctx.getImageData(0, 0, drawCanvas.width, drawCanvas.height);
      const bin = octx.createImageData(out.width, out.height);
      const sd = srcData.data;
      const bd = bin.data;
      for (let i = 0; i < sd.length; i += 4) {
        const active = sd[i + 3] > 32;
        const v = active ? 255 : 0;
        bd[i] = v;
        bd[i + 1] = v;
        bd[i + 2] = v;
        bd[i + 3] = 255;
      }
      octx.putImageData(bin, 0, 0);
      out.toBlob(async (blob) => {
        if (!blob) return;
        try {
          const f = new File([blob], `painted_mask_${Date.now()}.png`, { type: "image/png" });
          b.state.mask = await b.uploadFile(f);
          b.renderSlot("mask", "maskPreview", "+ 可选：黑白遮罩图");
          if (b.syncModeUI) b.syncModeUI();
          b.closeModal("maskEditorModal");
          b.toast("涂抹蒙版已应用！", "ok");
        } catch (err) {
          b.toast(err.message, "error");
        }
      }, "image/png");
    });
  }

  // 3. Character & Voice Library
  let pendingCharImg = null;
  let pendingCharAudio = null;

  function renderCharactersModal() {
    const b = B();
    if (!b) return;
    const grid = b.$("charsGrid");
    if (!grid) return;
    const list = b.state.characters || [];
    if (!list.length) {
      grid.innerHTML = '<div class="muted-text">暂无角色卡片。保存常用主角的参考图与音色后，一键插入提示词或生成专属锁定模块。</div>';
      return;
    }
    grid.innerHTML = "";
    for (const c of list) {
      const card = document.createElement("div");
      card.className = "char-card";
      const avatar = c.ref_image_url
        ? `<img class="char-avatar" src="${b.escHtml(c.ref_image_url)}" alt="">`
        : `<div class="char-avatar"></div>`;
      const audioPreview = c.ref_audio_url
        ? `<div class="muted-text" style="font-size:11px">🎙️ 声音样本：${b.escHtml(c.ref_audio_name || "参考音频")}</div><audio controls preload="metadata" class="mini-audio-player" src="${b.escHtml(c.ref_audio_url)}"></audio>`
        : "";
      card.innerHTML = `
        <div class="char-card-head">
          ${avatar}
          <div style="min-width:0;flex:1">
            <div style="font-weight:700">${b.escHtml(c.name)}</div>
            <div class="muted-text" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${b.escHtml(c.voice_desc || "未设定音色")}</div>
          </div>
        </div>
        <div class="muted-text">${b.escHtml(c.appearance || "无外貌描述")}</div>
        ${audioPreview}
        ${c.refmod_name ? `<div class="mono" style="font-size:11px;color:var(--ok)">✓ RefMod: ${b.escHtml(c.refmod_name)}</div>` : ""}
      `;
      const row = document.createElement("div");
      row.className = "inline-pair";
      row.style.flexWrap = "wrap";

      const useBtn = document.createElement("button");
      useBtn.type = "button";
      useBtn.className = "btn btn-primary btn-xs";
      useBtn.textContent = "应用到创作";
      useBtn.addEventListener("click", () => {
        if (b.state.mode === "t2va" && c.ref_image_path && c.ref_image_url) {
          if (b.switchMode) {
            b.switchMode("ref2va");
          } else {
            b.state.mode = "ref2va";
            b.renderModeTabs();
            b.populateCheckpointSelect();
            b.syncModeUI();
          }
        }
        let picIdx = b.state.refs.filter((r) => r.kind === "image").length + 1;
        if (c.ref_image_path && c.ref_image_url) {
          const existingIdx = b.state.refs.filter((r) => r.kind === "image").findIndex((r) => r.path === c.ref_image_path);
          if (existingIdx >= 0) {
            picIdx = existingIdx + 1;
          } else {
            b.state.refs.push({
              path: c.ref_image_path,
              url: c.ref_image_url,
              filename: `${c.name}.png`,
              kind: "image",
              mode: "match",
            });
          }
        }
        let audIdx = 0;
        if (c.ref_audio_path && c.ref_audio_url) {
          const existingAud = b.state.refs.filter((r) => r.kind === "audio").findIndex((r) => r.path === c.ref_audio_path);
          if (existingAud >= 0) {
            audIdx = existingAud + 1;
          } else {
            b.state.refs.push({
              path: c.ref_audio_path,
              url: c.ref_audio_url,
              filename: c.ref_audio_name || `${c.name}_voice.wav`,
              kind: "audio",
              mode: "voice",
            });
            audIdx = b.state.refs.filter((r) => r.kind === "audio").length;
          }
          if (b.state.audioMode !== "generate") {
            b.state.audioMode = "generate";
          }
        }
        b.renderRefs();
        const subjNum = picIdx;
        const lines = [];
        lines.push(`<Subject${subjNum}>${c.name}是<Picture ${picIdx}>中的角色${c.appearance ? `，${c.appearance}` : ""}。`);
        if (audIdx > 0 || c.voice_desc) {
          const refVoiceTxt = audIdx > 0 ? `<Audio ${audIdx}> 仅提供说话人的音色与声线` : "";
          const descTxt = c.voice_desc || "";
          const joinedVoice = [refVoiceTxt, descTxt].filter(Boolean).join("，");
          lines.push(`<Subject${subjNum}>${c.name}始终使用固定的声音：${joinedVoice}。`);
        }
        const promptEl = b.$("promptInput");
        const cur = promptEl.value.trim();
        promptEl.value = cur ? `${cur}\n${lines.join("\n")}` : lines.join("\n");
        if (c.refmod_name && b.$("advRefmod")) {
          b.$("advRefmod").value = c.refmod_name;
        }
        b.updatePromptCount();
        b.saveDraft();
        b.closeModal("charactersModal");
        b.toast(`已插入角色「${c.name}」与固定音色设定`, "ok");
      });

      const refmodBtn = document.createElement("button");
      refmodBtn.type = "button";
      refmodBtn.className = "btn btn-secondary btn-xs";
      refmodBtn.textContent = "锁定 RefMod";
      refmodBtn.addEventListener("click", async () => {
        try {
          refmodBtn.disabled = true;
          const res = await b.api(`/api/characters/${encodeURIComponent(c.id)}/build-refmod`, { method: "POST" });
          b.state.characters = res.characters || [];
          renderCharactersModal();
          b.toast(`已生成角色锁定模块 ${res.refmod_name}`, "ok");
        } catch (err) {
          b.toast(err.message, "error");
        } finally {
          refmodBtn.disabled = false;
        }
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-ghost btn-xs";
      delBtn.textContent = "删除";
      delBtn.addEventListener("click", async () => {
        const res = await b.api(`/api/characters/${encodeURIComponent(c.id)}`, { method: "DELETE" });
        b.state.characters = res.characters || [];
        renderCharactersModal();
      });

      row.append(useBtn, refmodBtn, delBtn);
      card.appendChild(row);
      grid.appendChild(card);
    }
  }

  function wireCharacters() {
    const b = B();
    if (!b) return;
    b.$("charPickImgBtn")?.addEventListener("click", () => b.$("charImgInput").click());
    b.$("charImgInput")?.addEventListener("change", async () => {
      const f = b.$("charImgInput").files?.[0];
      if (!f) return;
      try {
        pendingCharImg = await b.uploadFile(f);
        b.$("charImgLabel").textContent = pendingCharImg.original_name;
      } catch (err) {
        b.toast(err.message, "error");
      }
      b.$("charImgInput").value = "";
    });
    b.$("charPickVoiceBtn")?.addEventListener("click", () => b.$("charVoiceFileInput")?.click());
    b.$("charVoiceFileInput")?.addEventListener("change", async () => {
      const f = b.$("charVoiceFileInput").files?.[0];
      if (!f) return;
      try {
        pendingCharAudio = await b.uploadFile(f);
        b.$("charVoiceFileLabel").textContent = pendingCharAudio.original_name;
      } catch (err) {
        b.toast(err.message, "error");
      }
      b.$("charVoiceFileInput").value = "";
    });
    const charRecBtn = b.$("charRecordVoiceBtn");
    if (charRecBtn) {
      let charRec = null;
      charRecBtn.addEventListener("click", async () => {
        if (charRec && charRec.isRecording()) {
          charRecBtn.disabled = true;
          try {
            const file = await charRec.stop();
            pendingCharAudio = await b.uploadFile(file);
            if (b.$("charVoiceFileLabel")) {
              b.$("charVoiceFileLabel").textContent = `🎙️ ${pendingCharAudio.original_name}`;
            }
            b.toast("角色声音样本录制完成并已绑定！", "ok");
          } catch (err) {
            b.toast(err.message || "录音保存失败", "error");
          } finally {
            charRecBtn.disabled = false;
            charRecBtn.textContent = "🎙️ 现场录制";
            charRecBtn.classList.remove("btn-danger");
            charRecBtn.classList.add("btn-secondary");
          }
          return;
        }
        try {
          charRec = createWavRecorder({
            maxSeconds: 20,
            onTick: (sec) => {
              charRecBtn.textContent = `⏹ 停止 (${sec.toFixed(1)}s)`;
            },
            onAutoStop: async (file) => {
              try {
                pendingCharAudio = await b.uploadFile(file);
                if (b.$("charVoiceFileLabel")) {
                  b.$("charVoiceFileLabel").textContent = `🎙️ ${pendingCharAudio.original_name}`;
                }
                b.toast("录音已达上限并自动保存！", "ok");
              } catch (err) {
                b.toast(err.message, "error");
              } finally {
                charRecBtn.textContent = "🎙️ 现场录制";
                charRecBtn.classList.remove("btn-danger");
                charRecBtn.classList.add("btn-secondary");
              }
            },
          });
          await charRec.start();
          charRecBtn.classList.remove("btn-secondary");
          charRecBtn.classList.add("btn-danger");
          charRecBtn.textContent = "⏹ 停止 (0.0s)";
        } catch (err) {
          charRec = null;
          b.toast(err.message || "无法访问麦克风，请检查系统录音权限", "error");
        }
      });
    }
    b.$("charSaveBtn")?.addEventListener("click", async () => {
      const name = b.$("charNameInput").value.trim();
      if (!name) return b.toast("请输入角色名字", "error");
      try {
        const res = await b.api("/api/characters", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name,
            ref_image_path: pendingCharImg?.path || "",
            ref_image_url: pendingCharImg?.url || "",
            ref_audio_path: pendingCharAudio?.path || "",
            ref_audio_url: pendingCharAudio?.url || "",
            ref_audio_name: pendingCharAudio?.original_name || "",
            appearance: b.$("charAppearanceInput").value.trim(),
            voice_desc: b.$("charVoiceInput").value.trim(),
          }),
        });
        b.state.characters = res.characters || [];
        pendingCharImg = null;
        pendingCharAudio = null;
        b.$("charNameInput").value = "";
        b.$("charAppearanceInput").value = "";
        b.$("charVoiceInput").value = "";
        b.$("charImgLabel").textContent = "未选择图片";
        if (b.$("charVoiceFileLabel")) b.$("charVoiceFileLabel").textContent = "未选择音频";
        renderCharactersModal();
        b.toast(`已保存角色「${name}」`, "ok");
      } catch (err) {
        b.toast(err.message, "error");
      }
    });
  }

  // 4. Storyboard Studio & FFmpeg Merger
  const sbShots = [
    { mode: "ref2va", prompt: "", duration_seconds: 5 },
    { mode: "ref2va", prompt: "", duration_seconds: 5 },
  ];
  const selectedClips = new Set();

  function renderStoryboardModal() {
    const b = B();
    if (!b) return;
    const listEl = b.$("storyboardShotsList");
    if (listEl) {
      listEl.innerHTML = "";
      sbShots.forEach((shot, idx) => {
        const row = document.createElement("div");
        row.className = "storyboard-row";
        row.innerHTML = `<span class="mono" style="font-weight:700">#${idx + 1}</span>`;
        const ta = document.createElement("textarea");
        ta.rows = 2;
        ta.placeholder = `第 ${idx + 1} 镜描述...`;
        ta.value = shot.prompt;
        ta.addEventListener("input", () => (shot.prompt = ta.value));

        const dur = document.createElement("input");
        dur.type = "number";
        dur.min = "1";
        dur.max = "30";
        dur.step = "0.5";
        dur.value = String(shot.duration_seconds || 5);
        dur.title = "时长(秒)";
        dur.addEventListener("input", () => (shot.duration_seconds = Number(dur.value) || 5));

        const del = document.createElement("button");
        del.type = "button";
        del.className = "btn btn-ghost btn-xs";
        del.textContent = "删除";
        del.disabled = sbShots.length <= 1;
        del.addEventListener("click", () => {
          sbShots.splice(idx, 1);
          renderStoryboardModal();
        });
        row.append(ta, dur, del);
        listEl.appendChild(row);
      });
    }

    const clipsBox = b.$("sbConcatClipsList");
    if (clipsBox) {
      const videos = (b.state.outputs || []).filter((o) => o.type === "video");
      clipsBox.innerHTML = videos.length ? "" : '<div class="muted-text">暂无可拼接的 MP4 成品视频</div>';
      for (const v of videos) {
        const row = document.createElement("label");
        row.className = "catalog-row";
        row.style.cursor = "pointer";
        const chk = document.createElement("input");
        chk.type = "checkbox";
        chk.checked = selectedClips.has(v.name);
        chk.addEventListener("change", () => {
          if (chk.checked) selectedClips.add(v.name);
          else selectedClips.delete(v.name);
        });
        const info = document.createElement("div");
        info.className = "catalog-row-info";
        info.innerHTML = `<div class="catalog-row-title">${b.escHtml(v.name)}</div><div class="catalog-row-sub">${b.escHtml(v.meta?.prompt || "无提示词")}</div>`;
        row.append(chk, info);
        clipsBox.appendChild(row);
      }
    }
  }

  function wireStoryboard() {
    const b = B();
    if (!b) return;
    b.$("sbAddShotBtn")?.addEventListener("click", () => {
      sbShots.push({ mode: "ref2va", prompt: "", duration_seconds: 5 });
      renderStoryboardModal();
    });
    b.$("sbRunAllBtn")?.addEventListener("click", async () => {
      const valid = sbShots.filter((s) => s.prompt.trim());
      if (!valid.length) return b.toast("请至少填写一个分镜提示词", "error");
      try {
        const res = await b.api("/api/storyboard/render", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ shots: valid, shared: b.collectParams() }),
        });
        b.state.jobs = res.jobs;
        b.closeModal("storyboardModal");
        b.toast(`已将 ${res.count} 个分镜依次加入队列！`, "ok");
      } catch (err) {
        b.toast(err.message, "error");
      }
    });
    b.$("sbConcatBtn")?.addEventListener("click", async () => {
      const list = Array.from(selectedClips);
      if (list.length < 2) return b.toast("请至少勾选 2 个视频片段进行拼接", "error");
      try {
        b.toast("正在调用 FFmpeg 拼接视频...", "info");
        const res = await b.api("/api/outputs/concat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ filenames: list }),
        });
        b.state.outputs = res.outputs || [];
        b.renderOutputs();
        if (res.output) b.showOutputInPreview(res.output);
        b.closeModal("storyboardModal");
        b.toast("分镜拼接成功！已展示合并成片", "ok");
      } catch (err) {
        b.toast(err.message, "error");
      }
    });
  }

  // 5. Side-by-Side Comparison Modal
  function renderCompareModal() {
    const b = B();
    if (!b) return;
    const grid = b.$("compareGrid");
    if (!grid) return;
    const outs = b.state.outputs || [];
    if (outs.length < 2) {
      grid.innerHTML = '<div class="muted-text">至少需要 2 个生成作品才能进行并排对比。</div>';
      return;
    }
    const selList = Array.from(b.state.selectedOutputs);
    const pair = [
      outs.find((o) => o.name === selList[0]) || outs[0],
      outs.find((o) => o.name === selList[1]) || outs[1],
    ];
    grid.innerHTML = "";
    pair.forEach((initialItem, paneIdx) => {
      const pane = document.createElement("div");
      pane.className = "compare-pane";
      const sel = document.createElement("select");
      sel.className = "ref-mode-select";
      for (const o of outs) {
        const opt = document.createElement("option");
        opt.value = o.name;
        opt.textContent = `${o.name} (${o.meta?.seed ?? "-"})`;
        if (o.name === initialItem.name) opt.selected = true;
        sel.appendChild(opt);
      }
      const view = document.createElement("div");
      const paintPane = (item) => {
        const mediaHtml =
          item.type === "video"
            ? `<video class="compare-media" src="${b.escHtml(item.url)}" controls playsinline loop muted></video>`
            : `<img class="compare-media" src="${b.escHtml(item.url)}" alt="">`;
        const m = item.meta || {};
        view.innerHTML = `${mediaHtml}<div class="muted-text" style="margin-top:6px">种子: <span class="mono">${b.escHtml(m.seed ?? "-")}</span> · 耗时: <span class="mono">${b.escHtml(m.elapsed_sec ?? "-")}s</span> · 模型: ${b.escHtml(m.resolved_checkpoint || "-")}</div>`;
      };
      sel.addEventListener("change", () => {
        const picked = outs.find((o) => o.name === sel.value);
        if (picked) paintPane(picked);
      });
      paintPane(initialItem);
      pane.append(sel, view);
      grid.appendChild(pane);
    });
  }

  // 6. Browser Microphone Direct 16-bit PCM WAV Recorder
  function _downsampleBuffer(samples, inRate, outRate) {
    if (inRate === outRate) return samples;
    const ratio = inRate / outRate;
    const newLen = Math.max(1, Math.round(samples.length / ratio));
    const result = new Float32Array(newLen);
    for (let i = 0; i < newLen; i++) {
      const idx = i * ratio;
      const lo = Math.floor(idx);
      const hi = Math.min(samples.length - 1, lo + 1);
      const frac = idx - lo;
      result[i] = samples[lo] * (1 - frac) + samples[hi] * frac;
    }
    return result;
  }

  function _encodeWavPcm16(chunks, inSampleRate, outSampleRate = 24000) {
    let totalLen = 0;
    for (const c of chunks) totalLen += c.length;
    const merged = new Float32Array(totalLen);
    let offset = 0;
    for (const c of chunks) {
      merged.set(c, offset);
      offset += c.length;
    }
    const pcmFloat = _downsampleBuffer(merged, inSampleRate, outSampleRate);
    const dataBytes = pcmFloat.length * 2;
    const buffer = new ArrayBuffer(44 + dataBytes);
    const view = new DataView(buffer);
    const writeStr = (pos, str) => {
      for (let i = 0; i < str.length; i++) view.setUint8(pos + i, str.charCodeAt(i));
    };
    writeStr(0, "RIFF");
    view.setUint32(4, 36 + dataBytes, true);
    writeStr(8, "WAVE");
    writeStr(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM
    view.setUint16(22, 1, true); // Mono
    view.setUint32(24, outSampleRate, true);
    view.setUint32(28, outSampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, "data");
    view.setUint32(40, dataBytes, true);

    let p = 44;
    for (let i = 0; i < pcmFloat.length; i++) {
      const s = Math.max(-1, Math.min(1, pcmFloat[i]));
      view.setInt16(p, s < 0 ? s * 0x8000 : s * 0x7fff, true);
      p += 2;
    }
    return new Blob([view], { type: "audio/wav" });
  }

  function createWavRecorder(opts = {}) {
    const maxSeconds = Number(opts.maxSeconds || 30);
    let stream = null;
    let ctx = null;
    let source = null;
    let processor = null;
    let zeroGain = null;
    let chunks = [];
    let recording = false;
    let startedAt = 0;
    let tickTimer = null;
    let sampleRate = 48000;

    const cleanup = () => {
      recording = false;
      if (tickTimer) {
        clearInterval(tickTimer);
        tickTimer = null;
      }
      try { processor?.disconnect(); } catch (_) {}
      try { zeroGain?.disconnect(); } catch (_) {}
      try { source?.disconnect(); } catch (_) {}
      try { stream?.getTracks().forEach((t) => t.stop()); } catch (_) {}
      try { if (ctx && ctx.state !== "closed") ctx.close(); } catch (_) {}
      processor = null;
      zeroGain = null;
      source = null;
      stream = null;
      ctx = null;
    };

    const buildFile = () => {
      if (!chunks.length) {
        throw new Error("未采集到有效音频，请检查麦克风是否静音");
      }
      const blob = _encodeWavPcm16(chunks, sampleRate, 24000);
      if (blob.size < 2400) {
        throw new Error("录音时长太短（建议说 2~8 秒清晰语音）");
      }
      return new File([blob], `mic_voice_${Date.now()}.wav`, { type: "audio/wav" });
    };

    return {
      isRecording: () => recording,
      async start() {
        if (!navigator.mediaDevices?.getUserMedia) {
          throw new Error("当前环境不支持麦克风录音，请使用上传音频文件");
        }
        stream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        });
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        ctx = new AudioCtx();
        sampleRate = ctx.sampleRate || 48000;
        source = ctx.createMediaStreamSource(stream);
        processor = ctx.createScriptProcessor(4096, 1, 1);
        chunks = [];
        recording = true;
        startedAt = performance.now();

        processor.onaudioprocess = (ev) => {
          if (!recording) return;
          const input = ev.inputBuffer.getChannelData(0);
          chunks.push(new Float32Array(input));
          if (opts.onLevel) {
            let sum = 0;
            for (let i = 0; i < input.length; i += 4) sum += Math.abs(input[i]);
            const avg = sum / Math.max(1, Math.floor(input.length / 4));
            opts.onLevel(Math.min(100, Math.round(avg * 420)));
          }
        };
        source.connect(processor);
        zeroGain = ctx.createGain();
        zeroGain.gain.value = 0;
        processor.connect(zeroGain);
        zeroGain.connect(ctx.destination);

        tickTimer = setInterval(() => {
          if (!recording) return;
          const elapsed = (performance.now() - startedAt) / 1000;
          if (opts.onTick) opts.onTick(elapsed);
          if (elapsed >= maxSeconds) {
            const file = (() => {
              try {
                cleanup();
                return buildFile();
              } catch (err) {
                if (opts.onError) opts.onError(err);
                return null;
              }
            })();
            if (file && opts.onAutoStop) opts.onAutoStop(file);
          }
        }, 100);
      },
      async stop() {
        cleanup();
        return buildFile();
      },
    };
  }

  function wireVoiceRecorder() {
    const b = B();
    if (!b) return;
    const btn = b.$("recordVoiceRefBtn");
    const stopBtn = b.$("voiceRecStopBtn");
    const liveBar = b.$("voiceRecLiveBar");
    const timerEl = b.$("voiceRecTimer");
    const meterFill = b.$("voiceRecMeterFill");
    if (!btn) return;

    let activeRec = null;

    const resetUI = () => {
      if (liveBar) liveBar.hidden = true;
      btn.disabled = false;
      btn.textContent = window.TELA_I18N ? window.TELA_I18N.t("record_voice") : "🎙️ 麦克风直录";
      btn.classList.remove("btn-danger");
      btn.classList.add("btn-secondary");
      if (timerEl) timerEl.textContent = "00:00.0";
      if (meterFill) meterFill.style.width = "0%";
    };

    const finishFile = async (file) => {
      try {
        const up = await b.uploadFile(file);
        if (b.addUploadedRef) {
          b.addUploadedRef(up);
        } else {
          b.state.refs.push({
            path: up.path,
            url: up.url,
            filename: up.original_name,
            kind: "audio",
            mode: "voice",
          });
          b.renderRefs();
          b.saveDraft();
        }
        b.toast("录音完成！已添加为 <Audio> 参考声音，点击「插入」即可绑定到提示词", "ok");
      } catch (err) {
        b.toast(err.message || "上传录音失败", "error");
      } finally {
        resetUI();
      }
    };

    const stopAndSave = async () => {
      if (!activeRec || !activeRec.isRecording()) return;
      btn.disabled = true;
      try {
        const file = await activeRec.stop();
        activeRec = null;
        await finishFile(file);
      } catch (err) {
        activeRec = null;
        b.toast(err.message || "录音失败", "error");
        resetUI();
      }
    };

    stopBtn?.addEventListener("click", stopAndSave);
    btn.addEventListener("click", async () => {
      if (activeRec && activeRec.isRecording()) {
        await stopAndSave();
        return;
      }
      try {
        activeRec = createWavRecorder({
          maxSeconds: 30,
          onTick: (sec) => {
            if (timerEl) {
              const s = sec.toFixed(1).padStart(4, "0");
              timerEl.textContent = `00:${s}`;
            }
          },
          onLevel: (pct) => {
            if (meterFill) meterFill.style.width = `${pct}%`;
          },
          onAutoStop: async (file) => {
            activeRec = null;
            await finishFile(file);
          },
          onError: (err) => {
            activeRec = null;
            b.toast(err.message, "error");
            resetUI();
          },
        });
        await activeRec.start();
        if (liveBar) liveBar.hidden = false;
        btn.classList.remove("btn-secondary");
        btn.classList.add("btn-danger");
        btn.textContent = "⏹ 停止录音";
      } catch (err) {
        activeRec = null;
        resetUI();
        b.toast(err.message || "无法打开麦克风，请检查系统录音权限", "error");
      }
    });
  }

  function init() {
    wireMaskEditor();
    wireCharacters();
    wireStoryboard();
    wireVoiceRecorder();
  }

  window.TELA_TOOLS = {
    init,
    playDoneChime,
    openMaskEditor,
    renderCharactersModal,
    renderStoryboardModal,
    renderCompareModal,
  };
})();
